#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib-1c-bin.sh"

# Единый скрипт сборки ИБ из XML-исходников и запуска тестов YAxUnit.
# Поддерживает два режима:
#   --mode ibcmd     (файловая ИБ через ibcmd, режим по умолчанию)
#   --mode postgres  (клиент-серверная ИБ в PostgreSQL + кластер 1С)

MODE="${MODE:-ibcmd}"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)
      MODE="${2:?Укажите режим: ibcmd или postgres}"
      shift 2
      ;;
    *)
      echo "Неизвестный аргумент: $1" >&2
      exit 2
      ;;
  esac
done

# File-mode licensing is supported only on the developer's host, where the
# installed developer license is available. Do not silently run it in Docker.
if [[ "${MODE}" == "ibcmd" && -f /.dockerenv ]]; then
  echo "Файловый режим в Docker отключён. Используйте make test-local на ноутбуке с лицензией разработчика или серверный режим с Rust LicenseService в целевом кластере." >&2
  exit 2
fi

WORKSPACE="${WORKSPACE:-/workspace}"
XML_DIR="${XML_DIR:-${WORKSPACE}/build/exports/xml}"
IB_DIR="${IB_DIR:-${WORKSPACE}/build/runs/ib}"
REPORTS_DIR="${REPORTS_DIR:-${WORKSPACE}/build/runs/reports}"
YAXUNIT_CFE="${YAXUNIT_CFE:-${WORKSPACE}/build/cache/deps/YAxUnit.cfe}"
YAXUNIT_CFG="${YAXUNIT_CFG:-${WORKSPACE}/tools/config/yaxunit.json}"

PG_HOST="postgres"
PG_PORT="5432"
PG_DB="benchmark_ib"
PG_USER="${PG_USER:-postgres}"
PG_PASSWORD="${PG_PASSWORD:-postgres}"
ONEC_SERVER_HOST="1c-server"
ONEC_IB_NAME="benchmark_ib"


IBCMD_BIN="$(find_1c_bin ibcmd || true)"
if [[ -z "${IBCMD_BIN}" ]]; then
  echo "Ошибка: утилита ibcmd не найдена в PATH и /opt/1cv8" >&2
  exit 1
fi

if [[ ! -f "${YAXUNIT_CFE}" ]]; then
  echo "Ошибка: не найден файл ${YAXUNIT_CFE}. Выполните make download-yaxunit." >&2
  exit 1
fi

if [[ ! -f "${XML_DIR}/cf/Configuration.xml" ]]; then
  echo "Ошибка: не найден экспортированный XML (${XML_DIR}/cf/Configuration.xml)." >&2
  echo "Выполните make export-xml (локальный EDT CLI) или make export-xml-docker." >&2
  exit 1
fi

# Проверяет свежесть конфигурации и тестового расширения отдельно: EDT экспортирует
# cf и cfe по очереди, поэтому у них независимые отметки времени.
WORKSPACE="${WORKSPACE}" XML_DIR="${XML_DIR}" \
  python3 -B "${WORKSPACE}/tools/scripts/edt.py" check-freshness

mkdir -p "${REPORTS_DIR}"
# Прежние артефакты не стираются, а сохраняются как *.prev: неудачный прогон
# (например, несовместимая платформа) не должен уничтожать доказательство прошлого успешного.
for artifact in junit.xml exitcode.txt yaxunit.log platform.log; do
  if [[ -f "${REPORTS_DIR}/${artifact}" ]]; then
    mv -f "${REPORTS_DIR}/${artifact}" "${REPORTS_DIR}/${artifact}.prev"
  fi
done

# Обход KnownIssue (docs/runbook.md, "rac create blocker"): пока правило
# LicenseService-always указывает на дополнительный менеджер, rac-вызовы
# infobase create/drop падают с «Ошибка формата потока» или висят. Временно
# снимаем правило (сервис откатывается на главный менеджер), выполняем
# административные операции, затем восстанавливаем правило и перезапускаем
# licsrv, чтобы его `--manager-guid auto` зарегистрировал новую запись
# менеджера. Перезапуск licsrv выполняется через docker unix socket: у
# runner-контейнера нет docker CLI, но curl есть всегда.
ONEC_SERVER_LICSRV="${ONEC_SERVER_LICSRV:-issue8-licsrv}"
LICSRV_RESTART_CONTAINER="${LICSRV_RESTART_CONTAINER:-onec-benchmark-licsrv-1}"
LICSRV_RULE_SWITCHED=0
LICSRV_SERVER_ID=""

postgres_licsrv_rule_switch_away() {
  local ras="${ONEC_SERVER_HOST}:1545"
  local main_id lic_mgr srv_id rule matches count
  main_id="$("${RAC_BIN}" manager list "${ras}" --cluster="${CLUSTER_ID}" 2>/dev/null | tr -d ' \t' | awk -F: '
    /^manager:/{m=$2}
    /^using:/ && $2 == "main" && result == "" {result=m}
    END {if (result != "") print result}')"
  lic_mgr="$("${RAC_BIN}" service list "${ras}" --cluster="${CLUSTER_ID}" 2>/dev/null | tr -d ' \t' | awk -F: '
    /^name:/{n=$2}
    /^manager:/ && n == "LicenseService" && result == "" {result=$2}
    END {if (result != "") print result}')"
  if [[ -z "${main_id}" || -z "${lic_mgr}" || "${lic_mgr}" == "${main_id}" ]]; then
    return 0
  fi
  srv_id="$("${RAC_BIN}" server list "${ras}" --cluster="${CLUSTER_ID}" 2>/dev/null | tr -d ' \t' | awk -F: -v expected="${ONEC_SERVER_LICSRV}" '
    /^server:/{s=$2}
    /^agent-host:/{h=$2}
    /^using:/ && h == expected && result == "" {result=s}
    END {if (result != "") print result}')"
  matches="$("${RAC_BIN}" rule list "${ras}" --cluster="${CLUSTER_ID}" --server="${srv_id}" 2>/dev/null | tr -d ' \t"' | awk -F: '
    function flush() { if (ot == "LicenseService" && rt == "always") print r; ot=""; rt="" }
    /^rule:/{ flush(); r=$2 }
    /^object-type:/{ ot=$2 }
    /^rule-type:/{ rt=$2 }
    END { flush() }')"
  count="$(printf '%s\n' "${matches}" | grep -c . || true)"
  if [[ "${count}" == "1" && -n "${srv_id}" ]]; then
    echo "=== Временный перенос LicenseService на главный менеджер (обход rac create/drop) ==="
    "${RAC_BIN}" rule remove "${ras}" \
      --cluster="${CLUSTER_ID}" --server="${srv_id}" \
      --rule="${matches}"
    "${RAC_BIN}" rule apply "${ras}" --cluster="${CLUSTER_ID}" --full
    LICSRV_RULE_SWITCHED=1
    LICSRV_SERVER_ID="${srv_id}"
  else
    echo "Предупреждение: не удалось однозначно определить правило LicenseService (найдено: ${count}); пробую без переноса" >&2
  fi
}

# RAC иногда выполняет admin-операцию, но теряет ответ RAS после изменения
# кластера. Ограничиваем ожидание, затем вызывающий код сверяет фактическое
# состояние до решения о повторе или отказе.
run_rac_admin() {
  local timeout_seconds="${RAC_ADMIN_TIMEOUT_SEC:-120}"
  if [[ "$#" -gt 0 && "$1" =~ ^[0-9]+([.][0-9]+)?$ ]]; then
    timeout_seconds="$1"
    shift
  fi
  if [[ "$#" -eq 0 ]]; then
    echo "Ошибка: run_rac_admin ожидает команду RAC" >&2
    return 2
  fi
  python3 - "${timeout_seconds}" "$@" <<'PY'
import signal
import subprocess
import sys

timeout_seconds = float(sys.argv[1])
command = sys.argv[2:]
process = subprocess.Popen(command)
try:
    result = process.wait(timeout=timeout_seconds)
except subprocess.TimeoutExpired:
    print(
        f"RAC admin timed out after {timeout_seconds:g}s: {' '.join(command)}",
        file=sys.stderr,
        flush=True,
    )
    process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    raise SystemExit(124)
raise SystemExit(result)
PY
}

postgres_existing_ib_ids() {
  "${RAC_BIN}" infobase summary list --cluster="${CLUSTER_ID}" \
    "${ONEC_SERVER_HOST}:1545" | awk -v target="${ONEC_IB_NAME}" '
    /^[[:space:]]*infobase[[:space:]]*:/ {
      id=$0; sub(/^[^:]*:[[:space:]]*/, "", id)
    }
    /^[[:space:]]*name[[:space:]]*:/ {
      name=$0; sub(/^[^:]*:[[:space:]]*/, "", name)
      if (name == target && id != "") print id
    }
  ' | sort -u
}

postgres_register_ib() {
  local ras="${ONEC_SERVER_HOST}:1545"
  local register_rc=0 existing_ids
  echo "=== Регистрация ИБ ${ONEC_IB_NAME} в кластере ${ONEC_SERVER_HOST} через rac ==="
  run_rac_admin "${RAC_ADMIN_TIMEOUT_SEC:-120}" \
    "${RAC_BIN}" infobase create "${ras}" \
    --cluster="${CLUSTER_ID}" \
    --name="${ONEC_IB_NAME}" \
    --dbms=PostgreSQL \
    --db-server="${PG_HOST}" \
    --db-name="${PG_DB}" \
    --db-user="${PG_USER}" \
    --db-pwd="${PG_PASSWORD}" \
    --locale=ru \
    --license-distribution=allow || register_rc=$?
  if [[ "${register_rc}" != "0" ]]; then
    existing_ids="$(postgres_existing_ib_ids)"
    if [[ -n "${existing_ids}" && "$(printf '%s\n' "${existing_ids}" | wc -l | tr -d '[:space:]')" == "1" ]]; then
      echo "Предупреждение: RAC create вернул ${register_rc}, но регистрация ${ONEC_IB_NAME} уже существует; продолжаю по состоянию кластера." >&2
      return 0
    fi
    return "${register_rc}"
  fi
}

postgres_restore_licsrv_rule() { # $1=server-id $2=container-name
  echo "=== Восстановление правила LicenseService на менеджере ${ONEC_SERVER_LICSRV} ==="
  "${RAC_BIN}" rule insert "${ONEC_SERVER_HOST}:1545" \
    --cluster="${CLUSTER_ID}" --server="$1" \
    --position=0 --object-type=LicenseService --rule-type=always
  "${RAC_BIN}" rule apply "${ONEC_SERVER_HOST}:1545" --cluster="${CLUSTER_ID}" --full
  local sock="${DOCKER_SOCK:-/var/run/docker.sock}"
  if [[ -S "${sock}" ]]; then
    echo "=== Перезапуск licsrv-контейнера ${2} через ${sock} ==="
    if ! curl --fail --silent --show-error --unix-socket "${sock}" \
      -X POST "http://localhost/containers/${2}/restart"; then
      echo "Ошибка: не удалось перезапустить ${2} через ${sock}" >&2
      return 1
    fi
    echo
  elif command -v docker >/dev/null 2>&1; then
    echo "=== Перезапуск licsrv через docker CLI ==="
    docker restart "$2"
  else
    echo "Ошибка: нет ни ${sock}, ни docker CLI; licsrv не перезапустится автоматически." >&2
    echo "Выполните вручную: docker restart ${2} и повторите прогон." >&2
    return 1
  fi
  # Живость licsrv проверяем по записи менеджера: pid должен стать ненулевым.
  # В блоках manager list поля идут в порядке manager/pid/using/host/descr,
  # поэтому буферим блок и проверяем его на границе пустой строки.
  local i mgr_pid
  for i in $(seq 1 60); do
    mgr_pid="$("${RAC_BIN}" manager list "${ONEC_SERVER_HOST}:1545" --cluster="${CLUSTER_ID}" 2>/dev/null | tr -d ' \t' | awk -F: -v host="${ONEC_SERVER_LICSRV}" '
      BEGIN { p=""; h="" }
      /^manager:/{ p=""; h="" }
      /^pid:/{ p=$2 }
      /^host:/{ h=$2 }
      /^$/ && h == host && p != "" && result == "" { result=p }
      END { if (result != "") print result }')"
    if [[ -n "${mgr_pid}" && "${mgr_pid}" != "0" ]]; then
      echo "licsrv зарегистрирован в кластере (pid=${mgr_pid}, ${i}s)"
      return 0
    fi
    sleep 1
  done
  echo "Ошибка: licsrv не зарегистрировался в кластере за 60 с; проверьте docker logs ${2}" >&2
  return 1
}

case "${MODE}" in
  ibcmd)
    rm -rf "${IB_DIR}"
    mkdir -p "${IB_DIR}/server-data"
    DB_ARGS=(--db-path="${IB_DIR}" --data="${IB_DIR}/server-data")
    CREATE_EXTRA=()
    # 8.5.1 macOS client treats bare /F<path> as an unresolved connection;
    # the final backslash is required to identify the file infobase.
    CLIENT_CONN="/F${IB_DIR}\\"
    ;;
  postgres)
    SERVER_DATA_DIR="${SERVER_DATA_DIR:-${WORKSPACE}/build/runs/ibcmd-server-data/postgres}"
    mkdir -p "${SERVER_DATA_DIR}"
    DB_ARGS=(
      --data="${SERVER_DATA_DIR}"
      --dbms=PostgreSQL
      --db-server="${PG_HOST} port=${PG_PORT}"
      --db-name="${PG_DB}"
      --db-user="${PG_USER}"
      --db-pwd="${PG_PASSWORD}"
    )
    CREATE_EXTRA=(--create-database)
    CLIENT_CONN="/S${ONEC_SERVER_HOST}\\${ONEC_IB_NAME}"

    # Keep one named server infobase for every client-server workflow. Remove
    # only its old RAC registration/database, then recreate it from fresh XML.
    RAC_BIN="$(find_1c_bin rac || true)"
    if [[ -z "${RAC_BIN}" ]]; then
      echo "Ошибка: rac не найден; нельзя безопасно сбросить регистрацию ${ONEC_IB_NAME}" >&2
      exit 1
    fi
    CLUSTER_ID="$("${RAC_BIN}" cluster list "${ONEC_SERVER_HOST}:1545" | awk -F': ' '/^cluster[[:space:]]*:/ {print $2; exit}' | tr -d '[:space:]')"
    if [[ -z "${CLUSTER_ID}" ]]; then
      echo "Ошибка: не найден кластер 1С на ${ONEC_SERVER_HOST}:1545; ИБ не сбрасывалась" >&2
      exit 1
    fi

    # Обход KnownIssue: до любых rac-опросов кластера временно снимаем
    # правило LicenseService с дополнительного менеджера (иначе drop/create
    # висят или падают с «Ошибка формата потока»).
    postgres_licsrv_rule_switch_away

    EXISTING_IB_IDS="$(postgres_existing_ib_ids)"
    if [[ -n "${EXISTING_IB_IDS}" ]]; then
      if [[ "$(printf '%s\n' "${EXISTING_IB_IDS}" | wc -l | tr -d '[:space:]')" != "1" ]]; then
        echo "Ошибка: в кластере найдено несколько регистраций ИБ ${ONEC_IB_NAME}; сброс остановлен" >&2
        exit 1
      fi
      echo "=== Удаление прежней регистрации ИБ ${ONEC_IB_NAME} в целевом кластере ==="
      drop_rc=0
      run_rac_admin "${RAC_ADMIN_TIMEOUT_SEC:-120}" \
        "${RAC_BIN}" infobase --cluster="${CLUSTER_ID}" drop \
        --infobase="${EXISTING_IB_IDS}" "${ONEC_SERVER_HOST}:1545" || drop_rc=$?
      if [[ "${drop_rc}" != "0" ]]; then
        REMAINING_IB_IDS="$(postgres_existing_ib_ids)"
        if [[ -z "${REMAINING_IB_IDS}" ]]; then
          echo "Предупреждение: RAC drop вернул ${drop_rc}, но регистрация ${ONEC_IB_NAME} уже удалена; продолжаю со сбросом той же PostgreSQL-БД." >&2
          drop_rc=0
        fi
      fi
      if [[ "${drop_rc}" != "0" ]]; then
        if [[ "${LICSRV_RULE_SWITCHED}" == "1" ]]; then
          postgres_restore_licsrv_rule "${LICSRV_SERVER_ID}" "${LICSRV_RESTART_CONTAINER}"
        fi
        exit "${drop_rc}"
      fi
    fi

    if ! command -v psql >/dev/null 2>&1; then
      echo "Ошибка: psql не найден; невозможно удалить оставшуюся тестовую БД ${PG_DB}" >&2
      exit 1
    fi
    echo "=== Сброс только PostgreSQL-ИБ ${PG_DB} (служебная БД postgres сохраняется) ==="
    PGPASSWORD="${PG_PASSWORD}" psql --no-psqlrc --set ON_ERROR_STOP=1 \
      --host="${PG_HOST}" --port="${PG_PORT}" --username="${PG_USER}" \
      --dbname=postgres --command="DROP DATABASE IF EXISTS \"${PG_DB}\" WITH (FORCE);"
    ;;
  *)
    echo "Неподдерживаемый режим: ${MODE} (ожидается ibcmd или postgres)" >&2
    exit 2
    ;;
esac

install_extension_from_xml() {
  local ext_name="$1"
  local ext_prefix="$2"
  local ext_dir="$3"
  "${IBCMD_BIN}" infobase config extension create "${DB_ARGS[@]}" \
    --name="${ext_name}" --name-prefix="${ext_prefix}" --purpose="customization"
  "${IBCMD_BIN}" infobase config import "${DB_ARGS[@]}" \
    --extension="${ext_name}" "${ext_dir}"
  "${IBCMD_BIN}" infobase config extension update "${DB_ARGS[@]}" \
    --name="${ext_name}" --safe-mode=no --unsafe-action-protection=no
  "${IBCMD_BIN}" infobase config apply "${DB_ARGS[@]}" --extension="${ext_name}" --force
}

install_extension_from_cfe() {
  local ext_name="$1"
  local ext_prefix="$2"
  local cfe_path="$3"
  "${IBCMD_BIN}" infobase config extension create "${DB_ARGS[@]}" \
    --name="${ext_name}" --name-prefix="${ext_prefix}" --purpose="customization"
  "${IBCMD_BIN}" infobase config load "${DB_ARGS[@]}" \
    --extension="${ext_name}" "${cfe_path}"
  "${IBCMD_BIN}" infobase config extension update "${DB_ARGS[@]}" \
    --name="${ext_name}" --safe-mode=no --unsafe-action-protection=no
  "${IBCMD_BIN}" infobase config apply "${DB_ARGS[@]}" --extension="${ext_name}" --force
}

echo "=== [1/5] Создание ИБ (режим: ${MODE}) ==="
"${IBCMD_BIN}" infobase create "${DB_ARGS[@]}" ${CREATE_EXTRA[@]+"${CREATE_EXTRA[@]}"}

echo "=== [2/5] Импорт основной конфигурации из ${XML_DIR}/cf ==="
"${IBCMD_BIN}" infobase config import "${DB_ARGS[@]}" "${XML_DIR}/cf"
"${IBCMD_BIN}" infobase config apply "${DB_ARGS[@]}" --force

echo "=== [3/5] Подключение расширения тестов BenchmarkTests ==="
install_extension_from_xml "BenchmarkTests" "Тест_" "${XML_DIR}/cfe/BenchmarkTests"

echo "=== [4/5] Подключение расширения YAxUnit ==="
install_extension_from_cfe "YAXUnit" "ЮТ" "${YAXUNIT_CFE}"

if [[ "${MODE}" == "postgres" ]]; then
  register_rc=0
  postgres_register_ib || register_rc=$?
  if [[ "${register_rc}" != "0" ]]; then
    if [[ "${LICSRV_RULE_SWITCHED}" == "1" ]]; then
      echo "Ошибка регистрации ИБ при снятом правиле; восстанавливаю правило" >&2
      postgres_restore_licsrv_rule "${LICSRV_SERVER_ID}" "${LICSRV_RESTART_CONTAINER}" || true
    fi
    exit "${register_rc}"
  fi
  if [[ "${LICSRV_RULE_SWITCHED}" == "1" ]]; then
    postgres_restore_licsrv_rule "${LICSRV_SERVER_ID}" "${LICSRV_RESTART_CONTAINER}"
  fi
fi

echo "=== [5/5] Запуск тестов YAxUnit ==="
CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8 || find_1c_bin 1cv8c || true)}"
if [[ -z "${CLIENT_BIN}" ]]; then
  echo "Ошибка: не найден 1cv8c или 1cv8 для выполнения RunUnitTests" >&2
  exit 1
fi

YAXUNIT_RUN_CFG="${REPORTS_DIR}/yaxunit-run.json"
sed \
  -e "s|/workspace/build/reports|${REPORTS_DIR}|g" \
  -e "s|/workspace|${WORKSPACE}|g" \
  "${YAXUNIT_CFG}" > "${YAXUNIT_RUN_CFG}"

CLIENT_ARGS=(
  ENTERPRISE
  "${CLIENT_CONN}"
  /Out "${REPORTS_DIR}/platform.log" -NoTruncate
  /DisableStartupDialogs
  /DisableStartupMessages
  "/CRunUnitTests=${YAXUNIT_RUN_CFG}"
)

LAUNCH=()
if command -v xvfb-run >/dev/null 2>&1; then
  LAUNCH=(xvfb-run -a -s "-screen 0 1024x768x24")
fi
${LAUNCH[@]+"${LAUNCH[@]}"} python3 "${WORKSPACE}/tools/scripts/watch_1c.py" \
  "${REPORTS_DIR}/yaxunit.log" "${REPORTS_DIR}/platform.log" \
  "${CLIENT_BIN}" "${CLIENT_ARGS[@]}"

echo "=== Результаты тестирования ==="
if [[ -f "${REPORTS_DIR}/junit.xml" ]]; then
  echo "JUnit отчёт: ${REPORTS_DIR}/junit.xml"
fi

if [[ -f "${REPORTS_DIR}/exitcode.txt" ]]; then
  TEST_CODE="$(tr -dc '0-9' < "${REPORTS_DIR}/exitcode.txt")"
  echo "YAxUnit exitcode: ${TEST_CODE}"
  if [[ -z "${TEST_CODE}" || "${TEST_CODE}" != "0" ]]; then
    exit "${TEST_CODE:-1}"
  fi

python3 - "${REPORTS_DIR}/junit.xml" "${REPORTS_DIR}/yaxunit.log" "${MIN_YAXUNIT_TESTS:-188}" <<'PY'
import sys
import re
import xml.etree.ElementTree as ET
from pathlib import Path

report_path, log_path, minimum_text = sys.argv[1:]
minimum = int(minimum_text)
report = Path(report_path)
log = Path(log_path)
if not report.is_file():
    raise SystemExit(f"Ошибка: YAxUnit не создал JUnit-отчёт: {report}")

root = ET.parse(report).getroot()
suites = list(root.iter("testsuite"))
tests = sum(int(suite.attrib.get("tests", 0)) for suite in suites)
failures = sum(int(suite.attrib.get("failures", 0)) for suite in suites)
errors = sum(int(suite.attrib.get("errors", 0)) for suite in suites)
log_text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
compile_markers = ("Ошибка инициализации модуля", "[ОшибкаКомпиляцииВстроенногоЯзыка]")
if any(marker in log_text for marker in compile_markers):
    raise SystemExit("Ошибка: YAxUnit зарегистрировал ошибку инициализации/компиляции модуля; см. yaxunit.log")
progress = [
    (int(done), int(total))
    for done, total in re.findall(r"\((\d+)/(\d+)\) Завершен тест", log_text)
]
if not progress:
    raise SystemExit("Ошибка: в yaxunit.log нет прогресса выполнения тестов")
completed, registered = max(progress, key=lambda item: (item[1], item[0]))
if completed < minimum or registered < minimum:
    raise SystemExit(
        f"Ошибка: YAxUnit завершил {completed} из {registered} тестов; "
        f"требуется не менее {minimum}"
    )
if failures or errors:
    raise SystemExit(f"Ошибка: JUnit содержит failures={failures}, errors={errors}")

print(
    f"YAxUnit progress: {completed}/{registered}; JUnit cases: {tests}; "
    f"failures: {failures}; errors: {errors}"
)
PY
  exit 0
fi

echo "Предупреждение: файл ${REPORTS_DIR}/exitcode.txt не создан (проверьте ${REPORTS_DIR}/yaxunit.log)" >&2
exit 1
