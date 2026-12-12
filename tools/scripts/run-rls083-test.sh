#!/usr/bin/env bash
set -euo pipefail

# Runs only the 083 admin bootstrap and the focused RLS test in a disposable
# file infobase. The restricted test account has an empty password.

WORKSPACE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
XML_DIR="${XML_DIR:-${WORKSPACE}/build/xml}"
YAXUNIT_CFE="${YAXUNIT_CFE:-${WORKSPACE}/build/deps/YAxUnit.cfe}"
TEST_USER="YAxUnit083"

mkdir -p "${WORKSPACE}/build"
RUN_DIR="$(mktemp -d "${WORKSPACE}/build/rls083-run.XXXXXX")"
IB_DIR="${RUN_DIR}/ib"
REPORTS_ROOT="${RUN_DIR}/reports"
BOOTSTRAP_REPORTS="${REPORTS_ROOT}/bootstrap"
RESTRICTED_REPORTS="${REPORTS_ROOT}/restricted"
mkdir -p "${BOOTSTRAP_REPORTS}" "${RESTRICTED_REPORTS}"

cleanup() {
  case "${IB_DIR}" in
    "${WORKSPACE}"/build/rls083-run.*/ib)
      rm -rf -- "${IB_DIR}"
      ;;
    *)
      echo "Ошибка: отказ очистить неожиданный путь ИБ: ${IB_DIR}" >&2
      ;;
  esac
}
trap cleanup EXIT

find_1c_bin() {
  local name="$1"
  local found
  found="$(command -v "${name}" 2>/dev/null || true)"
  if [[ -n "${found}" ]]; then
    echo "${found}"
    return 0
  fi
  found="$(find /opt/1cv8 -type f -name "${name}" 2>/dev/null | sort | tail -n 1 || true)"
  if [[ -n "${found}" ]]; then
    echo "${found}"
    return 0
  fi
  return 1
}

if [[ ! -f "${XML_DIR}/cf/Configuration.xml" || ! -f "${XML_DIR}/cfe/BenchmarkTests/Configuration.xml" ]]; then
  echo "=== Экспорт EDT в отдельное XML-представление ==="
  WORKSPACE="${WORKSPACE}" XML_OUT="${XML_DIR}" "${WORKSPACE}/tools/scripts/export-edt-to-xml.sh"
fi

if ! rg -q 'Проба083ДанныеДоступа' "${XML_DIR}/cf/Configuration.xml" \
  || ! rg -q 'Проба083ОграниченноеЧтение' "${XML_DIR}/cf/Configuration.xml"; then
  echo "Ошибка: сначала зарегистрируйте Catalog.Проба083ДанныеДоступа и Role.Проба083ОграниченноеЧтение" >&2
  echo "в edt/benchmark/src/Configuration/Configuration.mdo, затем повторите экспорт EDT." >&2
  exit 1
fi

for module in Тест_Проба083_ПодготовкаRLS Тест_Проба083_RLS; do
  if ! rg -q "${module}" "${XML_DIR}/cfe/BenchmarkTests/Configuration.xml"; then
    echo "Ошибка: зарегистрируйте ${module} в edt/BenchmarkTests/src/Configuration/Configuration.mdo." >&2
    exit 1
  fi
done

if [[ ! -f "${YAXUNIT_CFE}" ]]; then
  "${WORKSPACE}/tools/scripts/download-yaxunit.sh"
fi

CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8 || find_1c_bin 1cv8c || true)}"
if [[ -z "${CLIENT_BIN}" ]]; then
  echo "Ошибка: не найден клиент 1cv8 или 1cv8c." >&2
  exit 1
fi

echo "=== Admin-bootstrap в одноразовой файловой ИБ ==="
WORKSPACE="${WORKSPACE}" \
XML_DIR="${XML_DIR}" \
IB_DIR="${IB_DIR}" \
REPORTS_DIR="${BOOTSTRAP_REPORTS}" \
YAXUNIT_CFG="${WORKSPACE}/tools/yaxunit-083-bootstrap.json" \
YAXUNIT_CFE="${YAXUNIT_CFE}" \
CLIENT_BIN="${CLIENT_BIN}" \
MIN_YAXUNIT_TESTS=1 \
"${WORKSPACE}/tools/scripts/build-and-test.sh" --mode ibcmd

YAXUNIT_RUN_CFG="${RESTRICTED_REPORTS}/yaxunit-run.json"
sed \
  -e "s|/workspace/build/reports|${RESTRICTED_REPORTS}|g" \
  -e "s|/workspace|${WORKSPACE}|g" \
  "${WORKSPACE}/tools/yaxunit-083.json" > "${YAXUNIT_RUN_CFG}"

echo "=== Focused YAxUnit от пользователя ${TEST_USER} (пароль пустой) ==="
CLIENT_ARGS=(
  ENTERPRISE
  "/F${IB_DIR}\\"
  "/N${TEST_USER}"
  /DisableStartupDialogs
  /DisableStartupMessages
  /Out "${RESTRICTED_REPORTS}/platform.log" -NoTruncate
  "/CRunUnitTests=${YAXUNIT_RUN_CFG}"
)

if command -v xvfb-run >/dev/null 2>&1; then
  xvfb-run -a -s "-screen 0 1024x768x24" "${CLIENT_BIN}" "${CLIENT_ARGS[@]}"
else
  "${CLIENT_BIN}" "${CLIENT_ARGS[@]}"
fi

if [[ ! -f "${RESTRICTED_REPORTS}/exitcode.txt" ]]; then
  echo "Ошибка: focused YAxUnit не создал exitcode.txt; см. ${RESTRICTED_REPORTS}/yaxunit.log" >&2
  exit 1
fi
TEST_CODE="$(tr -dc '0-9' < "${RESTRICTED_REPORTS}/exitcode.txt")"
if [[ "${TEST_CODE}" != "0" ]]; then
  echo "Ошибка: focused YAxUnit завершился с кодом ${TEST_CODE:-неизвестен}" >&2
  exit "${TEST_CODE:-1}"
fi

python3 - "${RESTRICTED_REPORTS}/junit.xml" "${RESTRICTED_REPORTS}/yaxunit.log" <<'PY'
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

report_path, log_path = map(Path, sys.argv[1:])
if not report_path.is_file():
    raise SystemExit(f"Ошибка: нет focused JUnit-отчёта: {report_path}")
root = ET.parse(report_path).getroot()
suites = list(root.iter("testsuite"))
tests = sum(int(s.attrib.get("tests", 0)) for s in suites)
failures = sum(int(s.attrib.get("failures", 0)) for s in suites)
errors = sum(int(s.attrib.get("errors", 0)) for s in suites)
log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
progress = [(int(done), int(total)) for done, total in re.findall(r"\((\d+)/(\d+)\) Завершен тест", log)]
if not progress or max(done for done, _ in progress) < 1:
    raise SystemExit("Ошибка: focused YAxUnit не подтвердил выполнение теста")
if tests < 1 or failures or errors:
    raise SystemExit(f"Ошибка: focused JUnit: tests={tests}, failures={failures}, errors={errors}")
print(f"Focused YAxUnit: {tests} case(s), 0 failures, 0 errors")
PY

echo "Отчёты сохранены: ${REPORTS_ROOT}"
echo "Временная ИБ удалится при завершении скрипта: ${IB_DIR}"
