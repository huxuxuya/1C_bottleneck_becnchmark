#!/usr/bin/env bash
set -euo pipefail

# Focused 1C runtime integration for Native API probes (system methods, CPU 010-011,
# NUMA 014-015, memory 018-025) in a disposable file infobase.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib-1c-bin.sh
source "${SCRIPT_DIR}/lib-1c-bin.sh"

WORKSPACE="${WORKSPACE:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"
XML_DIR="${XML_DIR:-${WORKSPACE}/build/exports/xml}"
YAXUNIT_CFE="${YAXUNIT_CFE:-${WORKSPACE}/build/cache/deps/YAxUnit.cfe}"

if ! command -v xvfb-run >/dev/null 2>&1 && [[ "${ALLOW_VISIBLE_UI:-0}" != "1" ]]; then
  echo "Ошибка: тесты Native API могут вызвать диалог подключения компоненты." >&2
  echo "Запустите в окружении с xvfb-run либо явно задайте ALLOW_VISIBLE_UI=1." >&2
  exit 2
fi

if [[ ! -f "${XML_DIR}/cf/Configuration.xml" \
  || ! -f "${XML_DIR}/cfe/BenchmarkTests/Configuration.xml" ]]; then
  echo "Ошибка: нет свежего XML конфигурации или BenchmarkTests в ${XML_DIR}." >&2
  exit 1
fi

for mod in \
  "Тест_НативныйAPI_СистемныеМетодыКлиент" \
  "Тест_Проба010011_НативныйCPUКлиент" \
  "Тест_Проба014015_НативнаяNUMAКлиент" \
  "Тест_Проба018025_НативнаяПамятьКлиент"; do
  if [[ ! -f "${XML_DIR}/cfe/BenchmarkTests/CommonModules/${mod}/Ext/Module.bsl" ]]; then
    echo "Ошибка: нет свежего XML с модулем ${mod}. Сначала экспортируйте EDT." >&2
    exit 1
  fi
done

[[ -f "${YAXUNIT_CFE}" ]] || "${WORKSPACE}/tools/scripts/download-yaxunit.sh"
CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8 || find_1c_bin 1cv8c || true)}"
[[ -n "${CLIENT_BIN}" ]] || { echo "Ошибка: не найден клиент 1cv8 или 1cv8c." >&2; exit 1; }

RUN_DIR="$(mktemp -d "${WORKSPACE}/build/native-run.XXXXXX")"
IB_DIR="${RUN_DIR}/ib"
REPORTS_DIR="${RUN_DIR}/reports"
mkdir -p "${REPORTS_DIR}"
trap '[[ "${IB_DIR}" == "${WORKSPACE}"/build/native-run.*/ib ]] && rm -rf -- "${IB_DIR}"' EXIT

echo "=== Focused Native API runtime: одноразовая файловая ИБ ==="
WORKSPACE="${WORKSPACE}" \
XML_DIR="${XML_DIR}" \
IB_DIR="${IB_DIR}" \
REPORTS_DIR="${REPORTS_DIR}" \
YAXUNIT_CFG="${WORKSPACE}/tools/config/yaxunit-native-all.json" \
YAXUNIT_CFE="${YAXUNIT_CFE}" \
CLIENT_BIN="${CLIENT_BIN}" \
MIN_YAXUNIT_TESTS="${MIN_YAXUNIT_TESTS:-15}" \
"${WORKSPACE}/tools/scripts/build-and-test.sh" --mode ibcmd

echo "Focused Native API reports: ${REPORTS_DIR}"
