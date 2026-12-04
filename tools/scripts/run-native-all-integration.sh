#!/usr/bin/env bash
set -euo pipefail

# Focused 1C runtime integration for all implemented Native API probes.
# Runs system methods, CPU 010-011, NUMA 014-015, memory 018-025, storage 036-046,
# and network 071-072 (loopback endpoints).

WORKSPACE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
XML_DIR="${XML_DIR:-${WORKSPACE}/build/xml}"
YAXUNIT_CFE="${YAXUNIT_CFE:-${WORKSPACE}/build/deps/YAxUnit.cfe}"
TCP_PORT=8765
LOADED_RTT_PORT=8766

if ! command -v xvfb-run >/dev/null 2>&1 && [[ "${ALLOW_VISIBLE_UI:-0}" != "1" ]]; then
  echo "Ошибка: тесты Native API могут вызвать диалог подключения компоненты." >&2
  echo "Запустите в окружении с xvfb-run либо явно задайте ALLOW_VISIBLE_UI=1." >&2
  exit 2
fi

REQUIRED_MODULES=(
  "Тест_НативныйAPI_СистемныеМетоды"
  "Тест_Проба010011_НативныйCPU"
  "Тест_Проба014015_НативнаяNUMA"
  "Тест_Проба018025_НативнаяПамять"
  "Тест_Проба036046_НативноеХранилище"
  "Тест_Проба071072_НативнаяСеть"
)
for mod in "${REQUIRED_MODULES[@]}"; do
  if [[ ! -f "${XML_DIR}/cfe/BenchmarkTests/CommonModules/${mod}/Ext/Module.bsl" ]]; then
    echo "Ошибка: нет свежего XML с модулем ${mod}. Сначала экспортируйте EDT в ${XML_DIR}." >&2
    exit 1
  fi
done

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

python3 - "${TCP_PORT}" "${LOADED_RTT_PORT}" <<'PY'
import socket, sys
for text in sys.argv[1:]:
    port = int(text)
    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as error:
            raise SystemExit(f"Ошибка: loopback порт {port} уже занят: {error}")
PY

RUN_DIR="$(mktemp -d "${WORKSPACE}/build/native-all-run.XXXXXX")"
IB_DIR="${RUN_DIR}/ib"
REPORTS_DIR="${RUN_DIR}/reports"
mkdir -p "${REPORTS_DIR}"
TCP_PID=""
RTT_PID=""

cleanup() {
  for pid in "${TCP_PID}" "${RTT_PID}"; do
    if [[ -n "${pid}" ]] && kill -0 "${pid}" 2>/dev/null; then
      kill "${pid}" 2>/dev/null || true
      wait "${pid}" 2>/dev/null || true
    fi
  done
  case "${IB_DIR}" in
    "${WORKSPACE}"/build/native-all-run.*/ib)
      rm -rf -- "${IB_DIR}"
      ;;
    *)
      echo "Ошибка: отказ очистить неожиданный путь ИБ: ${IB_DIR}" >&2
      ;;
  esac
}
trap cleanup EXIT

python3 "${WORKSPACE}/native/cpu-frequency/tools/tcp_receiver.py" \
  --port "${TCP_PORT}" >"${RUN_DIR}/tcp-receiver.log" 2>&1 &
TCP_PID=$!
python3 "${WORKSPACE}/native/cpu-frequency/tools/loaded_rtt_endpoint.py" \
  --port "${LOADED_RTT_PORT}" >"${RUN_DIR}/loaded-rtt-endpoint.log" 2>&1 &
RTT_PID=$!

wait_for_endpoint() {
  local port="$1"
  local label="$2"
  for _ in $(seq 1 50); do
    if ! kill -0 "${TCP_PID}" 2>/dev/null && [[ "${label}" == "TCP" ]]; then
      cat "${RUN_DIR}/tcp-receiver.log" >&2
      echo "Ошибка: TCP endpoint завершился при запуске." >&2
      return 1
    fi
    if ! kill -0 "${RTT_PID}" 2>/dev/null && [[ "${label}" == "RTT" ]]; then
      cat "${RUN_DIR}/loaded-rtt-endpoint.log" >&2
      echo "Ошибка: RTT endpoint завершился при запуске." >&2
      return 1
    fi
    if python3 - "${port}" <<'PY' >/dev/null 2>&1
import socket, sys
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

wait_for_endpoint "${TCP_PORT}" TCP
wait_for_endpoint "${LOADED_RTT_PORT}" RTT

echo "=== Focused Native API runtime: все реализованные пробы; одноразовая файловая ИБ ==="
WORKSPACE="${WORKSPACE}" \
XML_DIR="${XML_DIR}" \
IB_DIR="${IB_DIR}" \
REPORTS_DIR="${REPORTS_DIR}" \
YAXUNIT_CFG="${WORKSPACE}/tools/yaxunit-native-all.json" \
YAXUNIT_CFE="${YAXUNIT_CFE}" \
CLIENT_BIN="${CLIENT_BIN}" \
MIN_YAXUNIT_TESTS="${MIN_YAXUNIT_TESTS:-28}" \
"${WORKSPACE}/tools/scripts/build-and-test.sh" --mode ibcmd

echo "Focused Native API reports: ${REPORTS_DIR}"
echo "Endpoint logs: ${RUN_DIR}/tcp-receiver.log ${RUN_DIR}/loaded-rtt-endpoint.log"
echo "Temporary infobase will be removed; reports are retained in ${RUN_DIR}."
