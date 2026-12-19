#!/usr/bin/env bash
set -euo pipefail

# Единый быстрый инкрементальный раннер YAxUnit (локально и в Docker).
# По умолчанию обновляет только расширение BenchmarkTests на уже подготовленной ИБ.
#
# Переменные окружения:
#   MODE        - local (файловая ИБ, по умолчанию) или postgres (клиент-сервер в Docker)
#   UPDATE      - что обновить перед запуском: tests (по умолчанию), cf, all, none
#   MODULE      - имя одного модуля YAxUnit (или список через запятую в MODULES)
#   MODULES     - список модулей через запятую для адресного прогона
#   IB_DIR      - каталог файловой ИБ (для MODE=local)
#   REPORTS_DIR - каталог отчётов

MODE="${MODE:-local}"
WORKSPACE="${WORKSPACE:-$(cd "$(dirname "$0")/../.." && pwd)}"
XML_DIR="${XML_DIR:-${WORKSPACE}/build/exports/xml}"
IB_DIR="${IB_DIR:-${WORKSPACE}/build/runs/ib-local-test}"
REPORTS_DIR="${REPORTS_DIR:-${WORKSPACE}/build/runs/reports-fast}"
YAXUNIT_CFG="${YAXUNIT_CFG:-${WORKSPACE}/tools/config/yaxunit.json}"
UPDATE="${UPDATE:-tests}"
MODULES_FILTER="${MODULES:-${MODULE:-}}"

PG_HOST="${PG_HOST:-postgres}"
PG_PORT="${PG_PORT:-5432}"
PG_DB="${PG_DB:-benchmark_ib}"
PG_USER="${PG_USER:-postgres}"
PG_PASSWORD="${PG_PASSWORD:-postgres}"
ONEC_SERVER_HOST="${ONEC_SERVER_HOST:-1c-server}"
ONEC_IB_NAME="${ONEC_IB_NAME:-benchmark_ib}"

source "${WORKSPACE}/tools/scripts/lib-1c-bin.sh"

IBCMD_BIN="$(find_1c_bin ibcmd || true)"
CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8 || find_1c_bin 1cv8c || true)}"
if [[ -z "${IBCMD_BIN}" || -z "${CLIENT_BIN}" ]]; then
  echo "Ошибка: не найдены ibcmd или 1cv8/1cv8c" >&2
  exit 1
fi

if [[ "${MODE}" == "local" ]]; then
  if [[ ! -f "${IB_DIR}/1Cv8.1CD" ]]; then
    echo "Подготовленная ИБ ${IB_DIR} не найдена — выполняю первичную сборку через build-and-test.sh..."
    exec env WORKSPACE="${WORKSPACE}" IB_DIR="${IB_DIR}" REPORTS_DIR="${REPORTS_DIR}" \
      "${WORKSPACE}/tools/scripts/build-and-test.sh" --mode ibcmd
  fi
  DB_ARGS=(--db-path="${IB_DIR}" --data="${IB_DIR}/server-data")
  CLIENT_CONN="/F${IB_DIR}\\"
elif [[ "${MODE}" == "postgres" ]]; then
  SERVER_DATA_DIR="${WORKSPACE}/build/ibcmd-server-data/postgres"
  mkdir -p "${SERVER_DATA_DIR}"
  DB_ARGS=(
    --data="${SERVER_DATA_DIR}"
    --dbms=PostgreSQL
    --db-server="${PG_HOST} port=${PG_PORT}"
    --db-name="${PG_DB}"
    --db-user="${PG_USER}"
    --db-pwd="${PG_PASSWORD}"
  )
  CLIENT_CONN="/S${ONEC_SERVER_HOST}\\${ONEC_IB_NAME}"
else
  echo "Неподдерживаемый MODE=${MODE} (ожидается local или postgres)" >&2
  exit 2
fi

if [[ "${UPDATE}" == "cf" || "${UPDATE}" == "all" ]]; then
  echo "=== [${MODE}] Обновление основной конфигурации (cf) ==="
  "${IBCMD_BIN}" infobase config import "${DB_ARGS[@]}" "${XML_DIR}/cf"
  "${IBCMD_BIN}" infobase config apply "${DB_ARGS[@]}" --force
fi

if [[ "${UPDATE}" == "tests" || "${UPDATE}" == "all" ]]; then
  echo "=== [${MODE}] Обновление расширения BenchmarkTests ==="
  "${IBCMD_BIN}" infobase config import "${DB_ARGS[@]}" --extension="BenchmarkTests" "${XML_DIR}/cfe/BenchmarkTests"
  "${IBCMD_BIN}" infobase config apply "${DB_ARGS[@]}" --extension="BenchmarkTests" --force
fi

mkdir -p "${REPORTS_DIR}"
rm -f "${REPORTS_DIR}/junit.xml" "${REPORTS_DIR}/exitcode.txt" "${REPORTS_DIR}/yaxunit.log" "${REPORTS_DIR}/platform.log"

YAXUNIT_RUN_CFG="${REPORTS_DIR}/yaxunit-run.json"
python3 - "${YAXUNIT_CFG}" "${YAXUNIT_RUN_CFG}" "${REPORTS_DIR}" "${WORKSPACE}" "${MODULES_FILTER}" <<'PY'
import json
import sys
from pathlib import Path

src_cfg, dst_cfg, reports_dir, workspace, modules_filter = sys.argv[1:]
text = Path(src_cfg).read_text(encoding="utf-8")
text = text.replace("/workspace/build/runs/reports", reports_dir).replace("/workspace/build/reports", reports_dir).replace("/workspace", workspace)
data = json.loads(text)
if modules_filter.strip():
    data.setdefault("filter", {})["modules"] = [m.strip() for m in modules_filter.split(",") if m.strip()]
Path(dst_cfg).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
PY

CLIENT_ARGS=(
  ENTERPRISE
  "${CLIENT_CONN}"
  /Out "${REPORTS_DIR}/platform.log" -NoTruncate
  /DisableStartupDialogs
  /DisableStartupMessages
  "/CRunUnitTests=${YAXUNIT_RUN_CFG}"
)

echo "=== [${MODE}] Запуск YAxUnit (UPDATE=${UPDATE}, MODULES=${MODULES_FILTER:-все}) ==="
if command -v xvfb-run >/dev/null 2>&1; then
  xvfb-run -a -s "-screen 0 1024x768x24" \
    python3 "${WORKSPACE}/tools/scripts/watch_1c.py" \
    "${REPORTS_DIR}/yaxunit.log" "${REPORTS_DIR}/platform.log" \
    "${CLIENT_BIN}" "${CLIENT_ARGS[@]}"
else
  python3 "${WORKSPACE}/tools/scripts/watch_1c.py" \
    "${REPORTS_DIR}/yaxunit.log" "${REPORTS_DIR}/platform.log" \
    "${CLIENT_BIN}" "${CLIENT_ARGS[@]}"
fi

TEST_CODE="$(tr -dc '0-9' < "${REPORTS_DIR}/exitcode.txt" 2>/dev/null || true)"
echo "YAxUnit exitcode: ${TEST_CODE:-нет}"
if [[ -z "${TEST_CODE}" || "${TEST_CODE}" != "0" ]]; then
  exit "${TEST_CODE:-1}"
fi
