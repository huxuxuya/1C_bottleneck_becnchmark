#!/usr/bin/env bash
set -euo pipefail

# Быстрый инкрементальный запуск YAxUnit на уже подготовленной локальной файловой ИБ.
# По умолчанию обновляет только расширение BenchmarkTests (без пересоздания ИБ и YAXUnit).
#
# Переменные окружения:
#   IB_DIR      - каталог ИБ (по умолчанию build/runs/ib-local-test)
#   REPORTS_DIR - каталог отчётов (по умолчанию build/runs/reports-fast)
#   UPDATE      - что обновить перед запуском: tests (по умолчанию), cf, all, none
#   MODULE      - имя одного модуля YAxUnit (или список через запятую в MODULES)
#   MODULES     - список модулей через запятую для адресного прогона

WORKSPACE="${WORKSPACE:-$(cd "$(dirname "$0")/../.." && pwd)}"
XML_DIR="${XML_DIR:-${WORKSPACE}/build/exports/xml}"
IB_DIR="${IB_DIR:-${WORKSPACE}/build/runs/ib-local-test}"
REPORTS_DIR="${REPORTS_DIR:-${WORKSPACE}/build/runs/reports-fast}"
YAXUNIT_CFG="${YAXUNIT_CFG:-${WORKSPACE}/tools/config/yaxunit.json}"
UPDATE="${UPDATE:-tests}"
MODULES_FILTER="${MODULES:-${MODULE:-}}"

case "${UPDATE}" in
  tests|cf|all|none) ;;
  *) echo "Ошибка: UPDATE должен быть tests, cf, all или none" >&2; exit 2 ;;
esac

if [[ ! -f "${IB_DIR}/1Cv8.1CD" ]]; then
  echo "Подготовленная ИБ ${IB_DIR} не найдена — выполняю первичную сборку через build-and-test.sh..."
  exec env WORKSPACE="${WORKSPACE}" IB_DIR="${IB_DIR}" REPORTS_DIR="${REPORTS_DIR}" \
    "${WORKSPACE}/tools/scripts/build-and-test.sh" --mode ibcmd
fi

source "${WORKSPACE}/tools/scripts/lib-1c-bin.sh"

IBCMD_BIN="$(find_1c_bin ibcmd || true)"
CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8 || find_1c_bin 1cv8c || true)}"
if [[ -z "${IBCMD_BIN}" || -z "${CLIENT_BIN}" ]]; then
  echo "Ошибка: не найдены ibcmd или 1cv8/1cv8c" >&2
  exit 1
fi
if [[ ! -f "${XML_DIR}/cf/Configuration.xml" || ! -f "${XML_DIR}/cfe/BenchmarkTests/Configuration.xml" ]]; then
  echo "Ошибка: в ${XML_DIR} нет экспорта cf и cfe/BenchmarkTests; выполните make export-xml." >&2
  exit 1
fi
if [[ ! -f "${YAXUNIT_CFG}" ]]; then
  echo "Ошибка: конфигурация YAxUnit не найдена: ${YAXUNIT_CFG}" >&2
  exit 1
fi
WORKSPACE="${WORKSPACE}" XML_DIR="${XML_DIR}" \
  "${WORKSPACE}/tools/scripts/check-edt-export-freshness.sh"
command -v python3 >/dev/null || { echo "Ошибка: python3 не найден" >&2; exit 1; }

DB_ARGS=(--db-path="${IB_DIR}" --data="${IB_DIR}/server-data")

if [[ "${UPDATE}" == "cf" || "${UPDATE}" == "all" ]]; then
  echo "=== Обновление основной конфигурации (cf) ==="
  "${IBCMD_BIN}" infobase config import "${DB_ARGS[@]}" "${XML_DIR}/cf"
  "${IBCMD_BIN}" infobase config apply "${DB_ARGS[@]}" --force
fi

if [[ "${UPDATE}" == "tests" || "${UPDATE}" == "all" ]]; then
  echo "=== Обновление расширения BenchmarkTests ==="
  "${IBCMD_BIN}" infobase config import "${DB_ARGS[@]}" --extension="BenchmarkTests" "${XML_DIR}/cfe/BenchmarkTests"
  "${IBCMD_BIN}" infobase config apply "${DB_ARGS[@]}" --extension="BenchmarkTests" --force
fi

mkdir -p "${REPORTS_DIR}"
for artifact in junit.xml exitcode.txt yaxunit.log platform.log yaxunit-run.json; do
  if [[ -f "${REPORTS_DIR}/${artifact}" ]]; then
    mv -f "${REPORTS_DIR}/${artifact}" "${REPORTS_DIR}/${artifact}.prev"
  fi
done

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
  "/F${IB_DIR}\\"
  /Out "${REPORTS_DIR}/platform.log" -NoTruncate
  /DisableStartupDialogs
  /DisableStartupMessages
  "/CRunUnitTests=${YAXUNIT_RUN_CFG}"
)

echo "=== Запуск YAxUnit (UPDATE=${UPDATE}, MODULES=${MODULES_FILTER:-все}) ==="
python3 "${WORKSPACE}/tools/scripts/watch_1c.py" \
  "${REPORTS_DIR}/yaxunit.log" "${REPORTS_DIR}/platform.log" \
  "${CLIENT_BIN}" "${CLIENT_ARGS[@]}"

TEST_CODE="$(tr -dc '0-9' < "${REPORTS_DIR}/exitcode.txt" 2>/dev/null || true)"
echo "YAxUnit exitcode: ${TEST_CODE:-нет}"
if [[ -z "${TEST_CODE}" || "${TEST_CODE}" != "0" ]]; then
  exit "${TEST_CODE:-1}"
fi

python3 - "${REPORTS_DIR}/junit.xml" <<'PY'
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

report = Path(sys.argv[1])
if not report.is_file():
    raise SystemExit(f"Ошибка: JUnit не создан: {report}")
root = ET.parse(report).getroot()
cases = list(root.iter("testcase"))
failures = sum(len(list(case.iter("failure"))) for case in cases)
errors = sum(len(list(case.iter("error"))) for case in cases)
print(f"JUnit: {len(cases)} testcase, failures={failures}, errors={errors}")
if not cases or failures or errors:
    raise SystemExit(1)
PY
