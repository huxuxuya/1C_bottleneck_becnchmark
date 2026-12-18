#!/usr/bin/env bash
set -euo pipefail

# Запускает EDT validate для обоих проектов (edt/benchmark и
# edt/BenchmarkTests) в свежем временном workspace и пишет TSV-отчёт
# в build/edt-validate-<дата-время>.tsv (существующий файл не перезаписывается:
# EDT validate сам падает на существующем --file, скрипт проверяет заранее).
# На EDT 2026.2.2 вызов validate сразу с двумя проектами не работает
# (проверено: два аргумента, повторный флаг, список через запятую/пробел и
# -file-скрипт отклоняются), поэтому скрипт валидирует проекты по очереди
# во временные TSV и склеивает их в единый итоговый отчёт.
#
# YAxUnit: модули ЮТ* живут в расширении build/cache/deps/YAxUnit.cfe, а не в
# проектах edt/. Скрипт пробует подключить его как EDT-библиотеку
# (library-create-from-cf + library-register). Если это не удаётся (например,
# .cfe не конвертируется в библиотеку), validate всё равно выполняется, а
# строки вида «Переменная ЮТест/ЮТТесты не определена [Сервер]» в TSV для
# проекта BenchmarkTests являются ОЖИДАЕМЫМ АРТЕФАКТОМ запуска без YAxUnit,
# а не дефектами тестов. Предупреждение об этом печатается в stderr.
#
# Переменные окружения (как в export-edt-to-xml.sh):
#   WORKSPACE       корень репозитория (по умолчанию — каталог репозитория)
#   EDT_CLI         путь к 1cedtcli (по умолчанию ищется автоматически)
#   EDT_WS          workspace для validate (по умолчанию уникальный каталог в build;
#                   каталог должен быть новым)
#   YAXUNIT_CFE     путь к YAxUnit.cfe (по умолчанию build/cache/deps/YAxUnit.cfe)
#   VALIDATE_OUTPUT путь к TSV (по умолчанию build/edt-validate-<дата-время>.tsv)
#   EDT_VMARGS      JVM-аргументы (по умолчанию -Xmx4g)
#   EDT_TIMEOUT     таймаут EDT CLI в секундах (по умолчанию 900)
#   EDT_INI_FILE    готовый ini-файл EDT (по умолчанию генерируется из 1cedt.ini)
#   EDT_JAVA_BIN    путь к серверной Java из поставки EDT (не обязателен)

WORKSPACE="${WORKSPACE:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
EDT_WS="${EDT_WS:-${WORKSPACE}/build/edt-validate-ws-$(date +%Y%m%d-%H%M%S)-$$}"
EDT_CONFIG_DIR="${EDT_WS}/.configuration"
YAXUNIT_CFE="${YAXUNIT_CFE:-${WORKSPACE}/build/cache/deps/YAxUnit.cfe}"
EDT_VMARGS="${EDT_VMARGS:--Xmx4g}"
EDT_INI_FILE="${EDT_INI_FILE:-}"
EDT_TIMEOUT="${EDT_TIMEOUT:-900}"
VALIDATE_OUTPUT="${VALIDATE_OUTPUT:-${WORKSPACE}/build/edt-validate-$(date '+%Y%m%d-%H%M%S')-$$.tsv}"

# Workspace изолирован — защита от случайного сноса корня.
case "${EDT_WS}" in
  /|"${WORKSPACE}"|"${WORKSPACE}/edt"|"${WORKSPACE}/edt/benchmark"|"${WORKSPACE}/edt/BenchmarkTests")
    echo "Ошибка: EDT_WS указывает на защищённый каталог: ${EDT_WS}" >&2
    exit 1
    ;;
esac

if [[ -e "${VALIDATE_OUTPUT}" ]]; then
  echo "Ошибка: файл отчёта уже существует (validate не перезаписывает): ${VALIDATE_OUTPUT}" >&2
  echo "Укажите другой VALIDATE_OUTPUT или удалите файл." >&2
  exit 1
fi

find_edt_cli() {
  local bin
  for name in 1cedtcli ring; do
    bin="$(command -v "${name}" 2>/dev/null || true)"
    if [[ -n "${bin}" ]]; then
      echo "${bin}"
      return 0
    fi
  done
  if [[ -d /Applications/1C ]]; then
    bin="$(find /Applications/1C -type f -name "1cedtcli" 2>/dev/null | sort | tail -n 1 || true)"
    if [[ -n "${bin}" ]]; then
      echo "${bin}"
      return 0
    fi
  fi
  if [[ -n "${HOME:-}" ]]; then
    bin="$(find "${HOME}/Library/Application Support/1C/1cedtstart/installations" \
      -type f -name "1cedtcli" 2>/dev/null | sort | tail -n 1 || true)"
    if [[ -n "${bin}" ]]; then
      echo "${bin}"
      return 0
    fi
  fi
  bin="$(find /opt/1C /Applications -type f \( -name "1cedtcli" -o -name "ring" \) 2>/dev/null | head -n 1 || true)"
  if [[ -n "${bin}" ]]; then
    echo "${bin}"
    return 0
  fi
  return 1
}

find_edt_server_java() {
  if [[ -n "${EDT_JAVA_BIN:-}" ]]; then
    if [[ ! -x "${EDT_JAVA_BIN}" ]]; then
      echo "Ошибка: EDT_JAVA_BIN не является исполняемым файлом: ${EDT_JAVA_BIN}" >&2
      return 1
    fi
    echo "${EDT_JAVA_BIN}"
    return 0
  fi

  local cli_components root bin
  cli_components="$(cd "$(dirname "${EDT_CLI}")/../../../.." 2>/dev/null && pwd || true)"
  for root in "${cli_components}" /Applications/1C/1CE/components /opt/1C/1CE/components; do
    [[ -d "${root}" ]] || continue
    bin="$(find "${root}" -maxdepth 3 -type f -path '*/axiom-jdk-full*/bin/java' \
      -perm -111 2>/dev/null | sort -V | tail -n 1 || true)"
    if [[ -n "${bin}" ]]; then
      echo "${bin}"
      return 0
    fi
  done

  return 1
}

EDT_CLI="${EDT_CLI:-$(find_edt_cli || true)}"
if [[ -z "${EDT_CLI}" ]]; then
  echo "Ошибка: не найден 1cedtcli или ring." >&2
  echo "Установите 1C:EDT локально или передайте путь в EDT_CLI." >&2
  exit 1
fi
if [[ "$(basename "${EDT_CLI}")" != "1cedtcli" ]]; then
  echo "Ошибка: validate-edt.sh поддерживает только 1cedtcli (найден: ${EDT_CLI})." >&2
  echo "Передайте EDT_CLI с путём к 1cedtcli." >&2
  exit 1
fi

# Готовит ini-файл с -configuration на свежий workspace (тот же приём, что
# в export-edt-to-xml.sh): без этого EDT пишет состояние в установку, а не
# в наш workspace, и импорт/validate могут терять проекты между запусками.
prepare_ini_file() {
  if [[ -n "${EDT_INI_FILE}" ]]; then
    echo "${EDT_INI_FILE}"
    return 0
  fi
  local server_java source_ini validate_ini
  if [[ -n "${EDT_JAVA_BIN:-}" ]]; then
    server_java="$(find_edt_server_java)"
  else
    server_java="$(find_edt_server_java || true)"
  fi
  source_ini="$(dirname "${EDT_CLI}")/1cedt.ini"
  validate_ini="${EDT_WS}/1cedt-validate.ini"
  if [[ -f "${source_ini}" ]]; then
    awk -v configuration_dir="${EDT_CONFIG_DIR}" -v server_java="${server_java}" '
      $0 == "-vmargs" {
        print "-configuration"
        print configuration_dir
        if (server_java != "") {
          print "-vm"
          print server_java
        }
      }
      { print }
    ' "${source_ini}" > "${validate_ini}"
    echo "${validate_ini}"
  else
    echo ""
  fi
}

# run_edt_command <команда> [аргументы...] — один запуск 1cedtcli.
run_edt_command() {
  local cli_args=(-data "${EDT_WS}" -timeout "${EDT_TIMEOUT}")
  local vm_args=()
  local ini_file
  ini_file="$(prepare_ini_file)"
  if [[ -n "${ini_file}" ]]; then
    cli_args+=(-ini-file "${ini_file}")
  fi
  cli_args+=(-nl ru_RU -vmargs)
  read -r -a vm_args <<< "${EDT_VMARGS}"
  cli_args+=("${vm_args[@]}" -command "$@")
  local started=$SECONDS rc=0
  "${EDT_CLI}" "${cli_args[@]}" || rc=$?
  echo "EDT $1: $((SECONDS-started)) s, exit=$rc" >&2
  return "$rc"
}

try_yaxunit_library() {
  local lib_file="${EDT_WS}/YAxUnit.edtlib"
  if [[ ! -f "${YAXUNIT_CFE}" ]]; then
    echo "Предупреждение: ${YAXUNIT_CFE} не найден; YAxUnit не подключается." >&2
    echo "Строки ЮТ* в TSV будут ожидаемым артефактом запуска без расширения." >&2
    return 0
  fi
  echo "=== Попытка подключения YAxUnit как EDT-библиотеки ==="
  if ! run_edt_command library-create-from-cf "${YAXUNIT_CFE}" "${lib_file}"; then
    echo "Предупреждение: library-create-from-cf не смог конвертировать ${YAXUNIT_CFE}." >&2
    echo "Validate продолжится без YAxUnit; строки ЮТ* в TSV — ожидаемый артефакт." >&2
    return 0
  fi
  if [[ ! -s "${lib_file}" ]]; then
    echo "Предупреждение: библиотека не создана: ${lib_file}" >&2
    echo "Validate продолжится без YAxUnit; строки ЮТ* в TSV — ожидаемый артефакт." >&2
    return 0
  fi
  if ! run_edt_command library-register -u true "${lib_file}"; then
    echo "Предупреждение: library-register не зарегистрировал ${lib_file}." >&2
    echo "Validate продолжится без YAxUnit; строки ЮТ* в TSV — ожидаемый артефакт." >&2
    return 0
  fi
  echo "YAxUnit подключён как EDT-библиотека: ${lib_file}"
}

case "${1:-}" in
  --watch|--main|--both)
    if [[ -n "${EDT_JAVA_BIN:-}" ]]; then
      java="$(find_edt_server_java)"
    else
      java="$(find_edt_server_java || true)"
    fi
    if [[ "$1" == --watch ]]; then
      exec python3 -Bu "$(dirname "$0")/edt_warm.py" watch "$WORKSPACE" "$EDT_CLI" "$java" "$EDT_VMARGS" "$EDT_TIMEOUT"
    fi
    exec python3 -u "$(dirname "$0")/edt_dev.py" "$1" "$WORKSPACE" "$EDT_CLI" "$java" "$EDT_VMARGS" "$EDT_TIMEOUT"
    ;;
  "") ;;
  *) echo "Usage: $0 [--main|--both|--watch]" >&2; exit 2 ;;
esac
mkdir -p "$(dirname "$EDT_WS")"
mkdir "$EDT_WS" || { echo "Для EDT_WS нужен новый каталог: $EDT_WS" >&2; exit 1; }
mkdir -p "${EDT_CONFIG_DIR}"
mkdir -p "$(dirname "${VALIDATE_OUTPUT}")"

echo "=== [EDT validate] Импорт основной конфигурации (edt/benchmark) ==="
run_edt_command import --project "${WORKSPACE}/edt/benchmark"

echo "=== [EDT validate] Импорт расширения тестов (edt/BenchmarkTests) ==="
run_edt_command import --project "${WORKSPACE}/edt/BenchmarkTests"

try_yaxunit_library

echo "=== [EDT validate] Проверка проектов (по очереди, слияние в ${VALIDATE_OUTPUT}) ==="
BENCHMARK_PART="${VALIDATE_OUTPUT}.benchmark.part"
TESTS_PART="${VALIDATE_OUTPUT}.BenchmarkTests.part"
rm -f "${BENCHMARK_PART}" "${TESTS_PART}"

run_edt_command validate \
  --file "${BENCHMARK_PART}" \
  --project-list "${WORKSPACE}/edt/benchmark"

run_edt_command validate \
  --file "${TESTS_PART}" \
  --project-list "${WORKSPACE}/edt/BenchmarkTests"

for part in "${BENCHMARK_PART}" "${TESTS_PART}"; do
  if [[ ! -s "${part}" ]]; then
    echo "Ошибка: EDT validate не создал непустой временный отчёт: ${part}" >&2
    exit 1
  fi
done
cat "${BENCHMARK_PART}" "${TESTS_PART}" > "${VALIDATE_OUTPUT}"
rm -f "${BENCHMARK_PART}" "${TESTS_PART}"

if [[ ! -s "${VALIDATE_OUTPUT}" ]]; then
  echo "Ошибка: EDT validate не создал непустой отчёт: ${VALIDATE_OUTPUT}" >&2
  exit 1
fi

echo "Готово: отчёт validate записан в ${VALIDATE_OUTPUT} ($(wc -l < "${VALIDATE_OUTPUT}" | tr -d ' ') строк)"
