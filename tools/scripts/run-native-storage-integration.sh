#!/usr/bin/env bash
set -euo pipefail

# shellcheck source=lib-native-integration.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib-native-integration.sh"

# Focused 1C runtime integration for Native API storage probes 036-041,043,044,046.
# Uses a disposable file infobase and a disposable temp directory on the test host.

native_init_paths
MODULE_NAME="Тест_Проба036046_НативноеХранилищеКлиент"

native_require_ui_safety
native_check_xml_modules "${MODULE_NAME}"
native_prepare_runtime
native_setup_run_dir "native-storage-run"

native_run_yaxunit \
  "Focused Native API runtime: storage-пробы 036-046; одноразовая файловая ИБ" \
  "yaxunit-native-storage.json" \
  "${MIN_YAXUNIT_TESTS:-10}"

echo "Focused Native API storage reports: ${REPORTS_DIR}"
echo "Temporary infobase will be removed; reports are retained in ${RUN_DIR}."
