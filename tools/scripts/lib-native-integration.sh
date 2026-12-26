# Общие хелперы для focused Native API integration-раннеров (подключается через source).
# Совместимость: только возможности bash 3.2 (macOS /usr/bin/env bash).

NATIVE_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib-1c-bin.sh
source "${NATIVE_LIB_DIR}/lib-1c-bin.sh"

TCP_PID=""
RTT_PID=""
NATIVE_IB_DIR=""
NATIVE_RUN_PREFIX=""

native_init_paths() {
  WORKSPACE="${WORKSPACE:-$(cd "${NATIVE_LIB_DIR}/../.." && pwd)}"
  XML_DIR="${XML_DIR:-${WORKSPACE}/build/exports/xml}"
  YAXUNIT_CFE="${YAXUNIT_CFE:-${WORKSPACE}/build/cache/deps/YAxUnit.cfe}"
}

native_require_ui_safety() {
  if ! command -v xvfb-run >/dev/null 2>&1 && [[ "${ALLOW_VISIBLE_UI:-0}" != "1" ]]; then
    echo "Ошибка: тесты Native API могут вызвать диалог подключения компоненты." >&2
    echo "Запустите в окружении с xvfb-run либо явно задайте ALLOW_VISIBLE_UI=1." >&2
    exit 2
  fi
}

native_check_xml_modules() {
  if [[ ! -f "${XML_DIR}/cf/Configuration.xml" \
    || ! -f "${XML_DIR}/cfe/BenchmarkTests/Configuration.xml" ]]; then
    echo "Ошибка: нет свежего XML конфигурации или BenchmarkTests. Сначала экспортируйте EDT в ${XML_DIR}." >&2
    exit 1
  fi
  local mod
  for mod in "$@"; do
    if [[ ! -f "${XML_DIR}/cfe/BenchmarkTests/CommonModules/${mod}/Ext/Module.bsl" ]]; then
      echo "Ошибка: нет свежего XML с модулем ${mod}. Сначала экспортируйте EDT в ${XML_DIR}." >&2
      exit 1
    fi
  done
}

native_prepare_runtime() {
  if [[ ! -f "${YAXUNIT_CFE}" ]]; then
    "${WORKSPACE}/tools/scripts/download-yaxunit.sh"
  fi

  CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8 || find_1c_bin 1cv8c || true)}"
  if [[ -z "${CLIENT_BIN}" ]]; then
    echo "Ошибка: не найден клиент 1cv8 или 1cv8c." >&2
    exit 1
  fi
}

native_check_ports_free() {
  python3 - "$@" <<'PY'
import socket
import sys

for text in sys.argv[1:]:
    port = int(text)
    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as error:
            raise SystemExit(f"Ошибка: loopback порт {port} уже занят: {error}")
PY
}

native_wait_for_endpoint() {
  local port="$1"
  local label="$2"
  local pid="$3"
  local log_file="$4"
  for _ in $(seq 1 50); do
    if ! kill -0 "${pid}" 2>/dev/null; then
      cat "${log_file}" >&2
      echo "Ошибка: ${label} endpoint завершился при запуске." >&2
      return 1
    fi
    if python3 - "${port}" <<'PY' >/dev/null 2>&1
import socket
import sys

with socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=0.2):
    pass
PY
    then
      return 0
    fi
    sleep 0.1
  done
  echo "Ошибка: не дождались endpoint ${label} на порту ${port}." >&2
  return 1
}

native_stop_loopback_endpoints() {
  local pid
  for pid in "${TCP_PID}" "${RTT_PID}"; do
    if [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null; then
      kill "${pid}" 2>/dev/null || true
      wait "${pid}" 2>/dev/null || true
    fi
  done
  TCP_PID=""
  RTT_PID=""
}

native_cleanup() {
  native_stop_loopback_endpoints
  if [[ -n "${NATIVE_IB_DIR}" ]]; then
    case "${NATIVE_IB_DIR}" in
      "${WORKSPACE}"/build/"${NATIVE_RUN_PREFIX}".*/ib)
        rm -rf -- "${NATIVE_IB_DIR}"
        ;;
      *)
        echo "Ошибка: отказ очистить неожиданный путь ИБ: ${NATIVE_IB_DIR}" >&2
        ;;
    esac
  fi
}

native_setup_run_dir() {
  local prefix="$1"
  NATIVE_RUN_PREFIX="${prefix}"
  RUN_DIR="$(mktemp -d "${WORKSPACE}/build/${prefix}.XXXXXX")"
  IB_DIR="${RUN_DIR}/ib"
  NATIVE_IB_DIR="${IB_DIR}"
  REPORTS_DIR="${RUN_DIR}/reports"
  mkdir -p "${REPORTS_DIR}"
  trap native_cleanup EXIT
}

native_start_loopback_endpoints() {
  local tcp_port="$1"
  local rtt_port="$2"
  python3 "${WORKSPACE}/native/cpu-frequency/tools/tcp_receiver.py" \
    --port "${tcp_port}" >"${RUN_DIR}/tcp-receiver.log" 2>&1 &
  TCP_PID=$!
  python3 "${WORKSPACE}/native/cpu-frequency/tools/loaded_rtt_endpoint.py" \
    --port "${rtt_port}" >"${RUN_DIR}/loaded-rtt-endpoint.log" 2>&1 &
  RTT_PID=$!
  native_wait_for_endpoint "${tcp_port}" TCP "${TCP_PID}" "${RUN_DIR}/tcp-receiver.log"
  native_wait_for_endpoint "${rtt_port}" RTT "${RTT_PID}" "${RUN_DIR}/loaded-rtt-endpoint.log"
}

native_run_yaxunit() {
  local banner="$1"
  local cfg_name="$2"
  local min_tests="$3"
  echo "=== ${banner} ==="
  WORKSPACE="${WORKSPACE}" \
  XML_DIR="${XML_DIR}" \
  IB_DIR="${IB_DIR}" \
  REPORTS_DIR="${REPORTS_DIR}" \
  YAXUNIT_CFG="${WORKSPACE}/tools/config/${cfg_name}" \
  YAXUNIT_CFE="${YAXUNIT_CFE}" \
  CLIENT_BIN="${CLIENT_BIN}" \
  MIN_YAXUNIT_TESTS="${min_tests}" \
  "${WORKSPACE}/tools/scripts/build-and-test.sh" --mode ibcmd
}
