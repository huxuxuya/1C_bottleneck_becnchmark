#!/usr/bin/env bash
set -euo pipefail

# Конвертирует проекты 1C:EDT (edt/benchmark и edt/BenchmarkTests)
# в XML-формат Конфигуратора (build/exports/xml/cf и build/exports/xml/cfe/BenchmarkTests)
# для последующей загрузки в ИБ через ibcmd.

WORKSPACE="${WORKSPACE:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
EDT_WS="${EDT_WS:-${WORKSPACE}/build/edt/edt-workspace}"
EDT_CONFIG_DIR="${EDT_CONFIG_DIR:-${EDT_WS}/.configuration}"
XML_OUT="${XML_OUT:-${WORKSPACE}/build/exports/xml}"
EDT_VMARGS="${EDT_VMARGS:--Xmx4g}"
EDT_INI_FILE="${EDT_INI_FILE:-}"
EDT_TIMEOUT="${EDT_TIMEOUT:-150}"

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
  echo "Установите 1C:EDT локально, передайте путь в EDT_CLI или используйте профиль edt-export в Docker." >&2
  exit 1
fi

export_project() {
  local project_dir="$1"
  local target_xml_dir="$2"

  rm -rf "${target_xml_dir}"
  mkdir -p "${target_xml_dir}"

  if [[ "$(basename "${EDT_CLI}")" == "1cedtcli" ]]; then
    local cli_args=(-data "${EDT_WS}" -timeout "${EDT_TIMEOUT}")
    local vm_args=() server_java
    if [[ -n "${EDT_JAVA_BIN:-}" ]]; then
      server_java="$(find_edt_server_java)"
    else
      server_java="$(find_edt_server_java || true)"
    fi
    if [[ -n "${EDT_INI_FILE}" ]]; then
      cli_args+=(-ini-file "${EDT_INI_FILE}")
    else
      local source_ini="$(dirname "${EDT_CLI}")/1cedt.ini"
      local export_ini="${EDT_WS}/1cedt-export.ini"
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
        ' "${source_ini}" > "${export_ini}"
        cli_args+=(-ini-file "${export_ini}")
      fi
    fi
    cli_args+=(-nl ru_RU -vmargs)
    read -r -a vm_args <<< "${EDT_VMARGS}"
    cli_args+=("${vm_args[@]}" -command export
      --project "${project_dir}"
      --configuration-files "${target_xml_dir}")
    "${EDT_CLI}" "${cli_args[@]}"
  else
    "${EDT_CLI}" edt workspace export \
      --workspace-location "${EDT_WS}" \
      --project "${project_dir}" \
      --configuration-files "${target_xml_dir}"
  fi
}

validate_configuration_export() {
  local project_label="$1"
  local target_xml_dir="$2"
  local configuration_xml="${target_xml_dir}/Configuration.xml"

  if [[ ! -s "${configuration_xml}" ]]; then
    echo "Ошибка: EDT завершил экспорт ${project_label}, но не создал непустой ${configuration_xml}." >&2
    return 1
  fi

  if ! LC_ALL=C grep -Eq '<MetaDataObject([[:space:]>])' "${configuration_xml}" \
    || ! LC_ALL=C grep -Eq '<Configuration([[:space:]>])' "${configuration_xml}"; then
    echo "Ошибка: EDT создал некорректный Configuration.xml для ${project_label}: ${configuration_xml}." >&2
    return 1
  fi
}

source_signature() {
  python3 - "$1" <<'PY'
from hashlib import sha256
from pathlib import Path
import sys

root = Path(sys.argv[1])
digest = sha256()
for path in sorted(item for item in root.rglob("*") if item.is_file()):
    relative = path.relative_to(root).as_posix().encode("utf-8")
    content = path.read_bytes()
    digest.update(len(relative).to_bytes(8, "big"))
    digest.update(relative)
    digest.update(len(content).to_bytes(8, "big"))
    digest.update(content)
print(digest.hexdigest())
PY
}

# UI preview always uses a new private snapshot. It cannot certify a full export.
ui_only=0
if [[ "${1:-}" == --ui-cf ]]; then
  ui_only=1
  source_root="$WORKSPACE"
  mkdir -p "$source_root/build"
  WORKSPACE="$(mktemp -d "$source_root/build/ui-cf.XXXXXXXX")"
  echo "UI_RUN=$WORKSPACE"
  EDT_WS="$WORKSPACE/ws-x"
  EDT_CONFIG_DIR="$EDT_WS/.configuration"
  XML_OUT="$WORKSPACE/xml"
  mkdir -p "$WORKSPACE/edt"
  for project in benchmark BenchmarkTests; do
    cp -R "$source_root/edt/$project" "$WORKSPACE/edt/"
    diff -qr "$source_root/edt/$project" "$WORKSPACE/edt/$project"
  done
fi

mkdir -p "${EDT_WS}" "${EDT_CONFIG_DIR}"
mkdir -p "${XML_OUT}"
rm -f "${XML_OUT}/.edt-export-complete"
CF_SOURCE_SIGNATURE="$(source_signature "${WORKSPACE}/edt/benchmark/src")"
CFE_SOURCE_SIGNATURE="$(source_signature "${WORKSPACE}/edt/BenchmarkTests/src")"

echo "=== [EDT -> XML] Экспорт основной конфигурации (edt/benchmark) ==="
export_project "${WORKSPACE}/edt/benchmark" "${XML_OUT}/cf"
validate_configuration_export "основной конфигурации" "${XML_OUT}/cf"

if (( ui_only )); then
  # EDT во время экспорта сам создаёт .settings/org.eclipse.core.resources.prefs
  # в снимке проекта; это служебные метаданные IDE, не исходники конфигурации.
  for project in benchmark BenchmarkTests; do
    diff -qr -x .settings "$source_root/edt/$project" "$WORKSPACE/edt/$project"
  done
  [[ "$(source_signature "$WORKSPACE/edt/benchmark/src")" == "$CF_SOURCE_SIGNATURE" ]]
  printf '%s\n' "$CF_SOURCE_SIGNATURE" > "$XML_OUT/.ui-cf-complete"
  echo "Только UI, ${SECONDS} с. Готово $XML_OUT/cf. Расширение не экспортировалось."
  exit 0
fi

echo "=== [EDT -> XML] Экспорт расширения тестов (edt/BenchmarkTests) ==="
export_project "${WORKSPACE}/edt/BenchmarkTests" "${XML_OUT}/cfe/BenchmarkTests"
validate_configuration_export "расширения BenchmarkTests" "${XML_OUT}/cfe/BenchmarkTests"

# Если исходники изменили параллельно с долгим EDT export, не ставим свежую
# отметку на XML, который мог быть собран из разных версий двух проектов.
if [[ "$(source_signature "${WORKSPACE}/edt/benchmark/src")" != "${CF_SOURCE_SIGNATURE}" \
  || "$(source_signature "${WORKSPACE}/edt/BenchmarkTests/src")" != "${CFE_SOURCE_SIGNATURE}" ]]; then
  echo "Ошибка: EDT-исходники изменились во время экспорта; отметка свежести не создана." >&2
  echo "Повторите export после завершения редактирования." >&2
  exit 1
fi

# Отметка ставится только после обоих успешных экспортов и служит общей
# границей свежести для исходников конфигурации и тестового расширения.
touch "${XML_OUT}/.edt-export-complete"

echo "Готово: XML-файлы выгружены в ${XML_OUT}"
