#!/usr/bin/env bash
set -euo pipefail

# Focused 1C runtime integration for Native API storage probes 036-041,043,044,046.
# Uses a disposable file infobase and a disposable temp directory on the test host.

WORKSPACE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
XML_DIR="${XML_DIR:-${WORKSPACE}/build/xml}"
YAXUNIT_CFE="${YAXUNIT_CFE:-${WORKSPACE}/build/deps/YAxUnit.cfe}"
MODULE_NAME="Тест_Проба036046_НативноеХранилище"

if ! command -v xvfb-run >/dev/null 2>&1 && [[ "${ALLOW_VISIBLE_UI:-0}" != "1" ]]; then
  echo "Ошибка: тесты Native API могут вызвать диалог подключения компоненты." >&2
  echo "Запустите в окружении с xvfb-run либо явно задайте ALLOW_VISIBLE_UI=1." >&2
  exit 2
fi

if [[ ! -f "${XML_DIR}/cf/Configuration.xml" \
  || ! -f "${XML_DIR}/cfe/BenchmarkTests/Configuration.xml" \
  || ! -f "${XML_DIR}/cfe/BenchmarkTests/CommonModules/${MODULE_NAME}/Ext/Module.bsl" ]]; then
  echo "Ошибка: нет свежего XML с модулем ${MODULE_NAME}. Сначала экспортируйте EDT в ${XML_DIR}." >&2
  exit 1
fi

if [[ ! -f "${YAXUNIT_CFE}" ]]; then
  "${WORKSPACE}/tools/scripts/download-yaxunit.sh"
fi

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

CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8 || find_1c_bin 1cv8c || true)}"
if [[ -z "${CLIENT_BIN}" ]]; then
  echo "Ошибка: не найден клиент 1cv8 или 1cv8c." >&2
  exit 1
fi

RUN_DIR="$(mktemp -d "${WORKSPACE}/build/native-storage-run.XXXXXX")"
IB_DIR="${RUN_DIR}/ib"
REPORTS_DIR="${RUN_DIR}/reports"
mkdir -p "${REPORTS_DIR}"

cleanup() {
  case "${IB_DIR}" in
    "${WORKSPACE}"/build/native-storage-run.*/ib)
      rm -rf -- "${IB_DIR}"
      ;;
    *)
      echo "Ошибка: отказ очистить неожиданный путь ИБ: ${IB_DIR}" >&2
      ;;
  esac
}
trap cleanup EXIT

echo "=== Focused Native API runtime: storage-пробы 036-046; одноразовая файловая ИБ ==="
WORKSPACE="${WORKSPACE}" \
XML_DIR="${XML_DIR}" \
IB_DIR="${IB_DIR}" \
REPORTS_DIR="${REPORTS_DIR}" \
YAXUNIT_CFG="${WORKSPACE}/tools/yaxunit-native-storage.json" \
YAXUNIT_CFE="${YAXUNIT_CFE}" \
CLIENT_BIN="${CLIENT_BIN}" \
MIN_YAXUNIT_TESTS="${MIN_YAXUNIT_TESTS:-10}" \
"${WORKSPACE}/tools/scripts/build-and-test.sh" --mode ibcmd

echo "Focused Native API storage reports: ${REPORTS_DIR}"
echo "Temporary infobase will be removed; reports are retained in ${RUN_DIR}."
