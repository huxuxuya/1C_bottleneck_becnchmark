#!/usr/bin/env bash
set -euo pipefail

# shellcheck source=lib-native-integration.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib-native-integration.sh"

# Focused 1C runtime integration for Native API probes 071/072. Uses only a
# disposable file infobase and loopback endpoints; does not touch build/ib or
# any registered user infobase.

native_init_paths
MODULE_NAME="Тест_Проба071072_НативнаяСетьКлиент"
TCP_PORT="${TCP_PORT:-8765}"
LOADED_RTT_PORT="${LOADED_RTT_PORT:-8766}"

native_require_ui_safety
native_check_xml_modules "${MODULE_NAME}"
native_prepare_runtime
native_check_ports_free "${TCP_PORT}" "${LOADED_RTT_PORT}"
native_setup_run_dir "native-network-run"
native_start_loopback_endpoints "${TCP_PORT}" "${LOADED_RTT_PORT}"

native_run_yaxunit \
  "Focused Native API runtime: пробы 071/072; одноразовая файловая ИБ" \
  "yaxunit-native-network.json" \
  "${MIN_YAXUNIT_TESTS:-2}"

echo "Focused Native API reports: ${REPORTS_DIR}"
echo "Endpoint logs: ${RUN_DIR}/tcp-receiver.log ${RUN_DIR}/loaded-rtt-endpoint.log"
echo "Temporary infobase will be removed; reports and logs are retained in ${RUN_DIR}."
