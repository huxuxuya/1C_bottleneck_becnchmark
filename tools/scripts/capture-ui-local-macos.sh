#!/usr/bin/env bash
set -euo pipefail

# Локальный запуск 1С на macOS и снятие скриншота формы в build/ui/local/.
# Использование:
#   ./tools/scripts/capture-ui-local-macos.sh [--run-benchmark] [--run-wait 12] [--wait 25]

RUN_BENCHMARK=0
RUN_WAIT_SEC=12
WAIT_SEC=25

while [[ $# -gt 0 ]]; do
  case "$1" in
    --run-benchmark)
      RUN_BENCHMARK=1
      shift
      ;;
    --run-wait)
      RUN_WAIT_SEC="${2:?Укажите секунды ожидания}"
      shift 2
      ;;
    --wait)
      WAIT_SEC="${2:?Укажите таймаут окна}"
      shift 2
      ;;
    *)
      echo "Неизвестный аргумент: $1" >&2
      exit 2
      ;;
  esac
done

WORKSPACE="${WORKSPACE:-$(cd "$(dirname "$0")/../.." && pwd)}"
IB_DIR="${IB_DIR:-${WORKSPACE}/build/runs/ib-local-test}"
OUT_DIR="${SCREENSHOTS_DIR:-${WORKSPACE}/build/ui/local}"

if [[ ! -f "${IB_DIR}/1Cv8.1CD" ]]; then
  echo "Ошибка: ИБ ${IB_DIR} не найдена. Сначала выполните make test-local." >&2
  exit 2
fi

source "${WORKSPACE}/tools/scripts/lib-1c-bin.sh"
CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8 || find_1c_bin 1cv8c || true)}"
if [[ -z "${CLIENT_BIN}" ]]; then
  echo "Ошибка: не найден локальный клиент 1cv8/1cv8c" >&2
  exit 1
fi

mkdir -p "${OUT_DIR}"
CLIENT_PID=""
cleanup() {
  if [[ -n "${CLIENT_PID}" ]] && kill -0 "${CLIENT_PID}" 2>/dev/null; then
    kill "${CLIENT_PID}" 2>/dev/null || true
    sleep 1
    kill -9 "${CLIENT_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT

"${CLIENT_BIN}" ENTERPRISE "/F${IB_DIR}\\" /DisableStartupDialogs /DisableStartupMessages \
  /Out "${OUT_DIR}/client.log" -NoTruncate >/dev/null 2>&1 &
CLIENT_PID=$!

# Ждём появления окна 1cv8/1cv8c
PROC_NAME="$(basename "${CLIENT_BIN}")"
WIN_FOUND=0
for ((i=1; i<=WAIT_SEC; i++)); do
  if ! kill -0 "${CLIENT_PID}" 2>/dev/null; then
    echo "Ошибка: клиент 1С завершился до появления окна." >&2
    cat "${OUT_DIR}/client.log" 2>/dev/null || true
    exit 1
  fi
  if osascript -e "tell application \"System Events\" to exists (window 1 of process \"${PROC_NAME}\")" 2>/dev/null | grep -q "true"; then
    WIN_FOUND=1
    break
  fi
  sleep 1
done

if [[ "${WIN_FOUND}" -eq 1 ]]; then
  osascript -e "tell application \"System Events\" to set frontmost of process \"${PROC_NAME}\" to true" 2>/dev/null || true
  sleep 2
else
  echo "Предупреждение: окно ${PROC_NAME} не обнаружено за ${WAIT_SEC}с, снимаю экран." >&2
fi

screencapture -x "${OUT_DIR}/01-initial.png"
echo "Сохранён скриншот: ${OUT_DIR}/01-initial.png"

if [[ "${RUN_BENCHMARK}" -eq 1 ]]; then
  osascript -e "tell application \"System Events\" to set frontmost of process \"${PROC_NAME}\" to true" 2>/dev/null || true
  osascript -e 'tell application "System Events" to key code 36' 2>/dev/null || true
  sleep "${RUN_WAIT_SEC}"
  screencapture -x "${OUT_DIR}/02-after-run.png"
  echo "Сохранён скриншот: ${OUT_DIR}/02-after-run.png"
fi
