# Общий поиск бинаря 1С для инструментов репозитория (только определение
# функции, исполняемых команд нет; подключается через source).
#
# Порядок выбора:
#   1) Явный выбор пользователя: <NAME>_BIN в верхнем регистре имени
#      (например, IBCMD_BIN=/opt/1cv8/8.5.1.1621/ibcmd) — только для имён,
#      начинающихся с буквы, и только если файл исполняемый; имена вида
#      1cv8/1cv8c невалидны как имена переменных, для них вызывающий
#      использует CLIENT_BIN на месте вызова.
#   2) PATH.
#   3) /opt/1cv8: наивысшая версия (путь вида /opt/1cv8/<версия>/…/<name>),
#      сортировка по версиям; лексикографический порядок брал 8.3.x вместо
#      8.5.1.1621, поэтому sort -V обязателен (фолбэк, если такого ключа нет).
# Совместимость: только возможности bash 3.2 (macOS /usr/bin/env bash) —
# без ассоциативных массивов и ${name^^}, регистр — через tr.

find_1c_bin() {
  local name="$1"
  local found=""

  case "${name}" in
    [a-zA-Z]*)
      local env_name
      env_name="$(printf '%s' "${name}" | tr '[:lower:]' '[:upper:]')_BIN"
      found="${!env_name:-}"
      if [[ -n "${found}" && -x "${found}" ]]; then
        echo "${found}"
        return 0
      fi
      ;;
  esac

  found="$(command -v "${name}" 2>/dev/null || true)"
  if [[ -n "${found}" ]]; then
    echo "${found}"
    return 0
  fi

  local candidates
  candidates="$(find /opt/1cv8 -type f -name "${name}" 2>/dev/null || true)"
  if [[ -z "${candidates}" ]]; then
    return 1
  fi
  found="$(printf '%s\n' "${candidates}" | sort -V -r 2>/dev/null | head -n 1 || true)"
  if [[ -z "${found}" ]]; then
    found="$(printf '%s\n' "${candidates}" | sort -r | head -n 1 || true)"
  fi
  if [[ -n "${found}" ]]; then
    echo "${found}"
    return 0
  fi
  return 1
}
