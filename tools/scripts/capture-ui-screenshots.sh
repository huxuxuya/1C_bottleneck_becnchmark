#!/usr/bin/env bash
set -euo pipefail

# Запуск клиента 1С в виртуальном экране (Xvfb + openbox) внутри Docker
# и снятие скриншотов формы обработки для визуального контроля UI.

MODE="${MODE:-ibcmd}"
SKIP_BUILD=0
RUN_BENCHMARK=0
SCREEN_RES="${SCREEN_RES:-1440x900x24}"
WAIT_WINDOW_SEC="${WAIT_WINDOW_SEC:-30}"
RUN_WAIT_SEC="${RUN_WAIT_SEC:-8}"
DISPLAY_NUM="${DISPLAY_NUM:-:99}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)
      MODE="${2:?Укажите режим: ibcmd или postgres}"
      shift 2
      ;;
    --skip-build)
      SKIP_BUILD=1
      shift
      ;;
    --run-benchmark)
      RUN_BENCHMARK=1
      shift
      ;;
    --screen)
      SCREEN_RES="${2:?Укажите разрешение, например 1440x900x24}"
      shift 2
      ;;
    --wait)
      WAIT_WINDOW_SEC="${2:?Укажите таймаут ожидания окна в секундах}"
      shift 2
      ;;
    --run-wait)
      RUN_WAIT_SEC="${2:?Укажите время ожидания после запуска теста в секундах}"
      shift 2
      ;;
    *)
      echo "Неизвестный аргумент: $1" >&2
      exit 2
      ;;
  esac
done

WORKSPACE="${WORKSPACE:-/workspace}"
XML_DIR="${XML_DIR:-${WORKSPACE}/build/xml}"
IB_DIR="${IB_DIR:-${WORKSPACE}/build/ib-ui}"
SCREENSHOTS_DIR="${SCREENSHOTS_DIR:-${WORKSPACE}/build/screenshots}"

PG_HOST="${PG_HOST:-postgres}"
PG_PORT="${PG_PORT:-5432}"
PG_DB="${PG_DB:-benchmark_ib}"
PG_USER="${PG_USER:-postgres}"
PG_PASSWORD="${PG_PASSWORD:-postgres}"
ONEC_SERVER_HOST="${ONEC_SERVER_HOST:-1c-server}"
ONEC_IB_NAME="${ONEC_IB_NAME:-benchmark_ib}"

find_1c_bin() {
  local name="$1"
  local found
  found="$(command -v "${name}" 2>/dev/null || true)"
  if [[ -n "${found}" ]]; then
    echo "${found}"
    return 0
  fi
  found="$(find /opt/1cv8 -type f -name "${name}" 2>/dev/null | head -n 1 || true)"
  if [[ -n "${found}" ]]; then
    echo "${found}"
    return 0
  fi
  return 1
}

CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8c || find_1c_bin 1cv8 || true)}"
if [[ -z "${CLIENT_BIN}" ]]; then
  echo "Ошибка: не найден клиент 1С (1cv8c или 1cv8)" >&2
  exit 1
fi

for cmd in Xvfb openbox scrot xdotool; do
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    echo "Ошибка: не найдена утилита ${cmd}. Пересоберите Docker-образ: make build-ibcmd" >&2
    exit 1
  fi
done

mkdir -p "${SCREENSHOTS_DIR}"
rm -f "${SCREENSHOTS_DIR}/client.log"

case "${MODE}" in
  ibcmd)
    CLIENT_CONN="/F${IB_DIR}"
    if [[ "${SKIP_BUILD}" -eq 0 ]]; then
      IBCMD_BIN="$(find_1c_bin ibcmd || true)"
      if [[ -z "${IBCMD_BIN}" ]]; then
        if [[ -f "${IB_DIR}/1Cv8.1CD" ]]; then
          echo "Предупреждение: ibcmd не найден, используется готовая ИБ ${IB_DIR}"
        else
          echo "Ошибка: утилита ibcmd не найдена и готовая ИБ ${IB_DIR}/1Cv8.1CD отсутствует" >&2
          exit 1
        fi
      else
        if [[ ! -f "${XML_DIR}/cf/Configuration.xml" ]]; then
          echo "Ошибка: не найден ${XML_DIR}/cf/Configuration.xml. Выполните make export-xml." >&2
          exit 1
        fi
        echo "=== [1/3] Сборка файловой ИБ для UI в ${IB_DIR} ==="
        rm -rf "${IB_DIR}"
        mkdir -p "${IB_DIR}/server-data"
        DB_ARGS=(--db-path="${IB_DIR}" --data="${IB_DIR}/server-data")
        "${IBCMD_BIN}" infobase create "${DB_ARGS[@]}"
        "${IBCMD_BIN}" infobase config import "${DB_ARGS[@]}" "${XML_DIR}/cf"
        "${IBCMD_BIN}" infobase config apply "${DB_ARGS[@]}" --force
      fi
    fi
    ;;
  postgres)
    CLIENT_CONN="/S${ONEC_SERVER_HOST}\\${ONEC_IB_NAME}"
    ;;
  *)
    echo "Неподдерживаемый режим: ${MODE}" >&2
    exit 2
    ;;
esac

XVFB_PID=""
WM_PID=""
CLIENT_PID=""

cleanup() {
  set +e
  if [[ -n "${CLIENT_PID}" ]] && kill -0 "${CLIENT_PID}" 2>/dev/null; then
    kill "${CLIENT_PID}" 2>/dev/null || true
    sleep 1
    kill -9 "${CLIENT_PID}" 2>/dev/null || true
  fi
  if [[ -n "${WM_PID}" ]] && kill -0 "${WM_PID}" 2>/dev/null; then
    kill "${WM_PID}" 2>/dev/null || true
  fi
  if [[ -n "${XVFB_PID}" ]] && kill -0 "${XVFB_PID}" 2>/dev/null; then
    kill "${XVFB_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT

echo "=== [2/3] Запуск Xvfb (${SCREEN_RES}) и клиента 1С ==="
Xvfb "${DISPLAY_NUM}" -screen 0 "${SCREEN_RES}" -ac +extension GLX +render -noreset >/dev/null 2>&1 &
XVFB_PID=$!
export DISPLAY="${DISPLAY_NUM}"
sleep 1

openbox >/dev/null 2>&1 &
WM_PID=$!
sleep 1

SYS_LIBSTDCPP=""
for candidate in /lib/aarch64-linux-gnu/libstdc++.so.6 /lib/x86_64-linux-gnu/libstdc++.so.6 /usr/lib/aarch64-linux-gnu/libstdc++.so.6 /usr/lib/x86_64-linux-gnu/libstdc++.so.6; do
  if [[ -f "${candidate}" ]]; then
    SYS_LIBSTDCPP="${candidate}"
    break
  fi
done

if [[ -n "${SYS_LIBSTDCPP}" ]]; then
  export LD_PRELOAD="${SYS_LIBSTDCPP}${LD_PRELOAD:+:${LD_PRELOAD}}"
fi

"${CLIENT_BIN}" ENTERPRISE \
  "${CLIENT_CONN}" \
  /DisableStartupDialogs \
  /DisableStartupMessages \
  /Out "${SCREENSHOTS_DIR}/client.log" -NoTruncate >"${SCREENSHOTS_DIR}/client-stdout.log" 2>&1 &
CLIENT_PID=$!

WIN_ID=""
for ((i=1; i<=WAIT_WINDOW_SEC; i++)); do
  if ! kill -0 "${CLIENT_PID}" 2>/dev/null; then
    echo "Ошибка: клиент 1С завершился раньше времени. Логи:" >&2
    cat "${SCREENSHOTS_DIR}/client-stdout.log" "${SCREENSHOTS_DIR}/client.log" 2>/dev/null || true
    exit 1
  fi
  WIN_ID="$(xdotool search --onlyvisible --pid "${CLIENT_PID}" 2>/dev/null | tail -n 1 || true)"
  if [[ -n "${WIN_ID}" ]]; then
    break
  fi
  sleep 1
done

if [[ -z "${WIN_ID}" ]]; then
  echo "Предупреждение: окно 1С не найдено за ${WAIT_WINDOW_SEC}с, снимаем экран как есть." >&2
else
  SCREEN_W="${SCREEN_RES%%x*}"
  REST="${SCREEN_RES#*x}"
  SCREEN_H="${REST%%x*}"
  xdotool windowactivate --sync "${WIN_ID}" 2>/dev/null || true
  xdotool windowmove "${WIN_ID}" 0 0 2>/dev/null || true
  xdotool windowsize "${WIN_ID}" "${SCREEN_W}" "${SCREEN_H}" 2>/dev/null || true
  xdotool key --window "${WIN_ID}" alt+F10 2>/dev/null || true
fi

# Даём форме время на полную отрисовку
sleep 3

echo "=== [3/3] Снятие скриншотов в ${SCREENSHOTS_DIR} ==="
scrot -o "${SCREENSHOTS_DIR}/01-initial.png"
echo "Сохранён скриншот: ${SCREENSHOTS_DIR}/01-initial.png"

if [[ "${RUN_BENCHMARK}" -eq 1 ]]; then
  if [[ -n "${WIN_ID}" ]]; then
    xdotool windowactivate --sync "${WIN_ID}" 2>/dev/null || true
    xdotool key --window "${WIN_ID}" Return 2>/dev/null || true
  fi
  sleep "${RUN_WAIT_SEC}"
  scrot -o "${SCREENSHOTS_DIR}/02-after-run.png"
  echo "Сохранён скриншот: ${SCREENSHOTS_DIR}/02-after-run.png"
fi
