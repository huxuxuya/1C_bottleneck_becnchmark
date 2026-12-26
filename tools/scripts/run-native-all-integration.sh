#!/usr/bin/env bash
set -euo pipefail

# shellcheck source=lib-native-integration.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib-native-integration.sh"

# Focused 1C runtime integration for all implemented Native API probes.
# Runs system methods, CPU 010-011, NUMA 014-015, memory 018-025, storage 036-046,
# and network 071-072 (loopback endpoints).

native_init_paths
TCP_PORT="${TCP_PORT:-8765}"
LOADED_RTT_PORT="${LOADED_RTT_PORT:-8766}"

REQUIRED_MODULES=(
  "Тест_НативныйAPI_СистемныеМетодыКлиент"
  "Тест_Проба010011_НативныйCPUКлиент"
  "Тест_Проба014015_НативнаяNUMAКлиент"
  "Тест_Проба018025_НативнаяПамятьКлиент"
  "Тест_Проба036046_НативноеХранилищеКлиент"
  "Тест_Проба071072_НативнаяСетьКлиент"
)

native_require_ui_safety
native_check_xml_modules "${REQUIRED_MODULES[@]}"
native_prepare_runtime
native_check_ports_free "${TCP_PORT}" "${LOADED_RTT_PORT}"
native_setup_run_dir "native-all-run"
native_start_loopback_endpoints "${TCP_PORT}" "${LOADED_RTT_PORT}"

native_run_yaxunit \
  "Focused Native API runtime: все реализованные пробы; одноразовая файловая ИБ" \
  "yaxunit-native-all.json" \
  "${MIN_YAXUNIT_TESTS:-28}"

echo "Focused Native API reports: ${REPORTS_DIR}"
echo "Endpoint logs: ${RUN_DIR}/tcp-receiver.log ${RUN_DIR}/loaded-rtt-endpoint.log"
echo "Temporary infobase will be removed; reports are retained in ${RUN_DIR}."
