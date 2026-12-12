#!/usr/bin/env bash
set -euo pipefail

WORKSPACE="${WORKSPACE:?Set WORKSPACE to the repository root}"
XML_DIR="${XML_DIR:?Set XML_DIR to the exported XML directory}"
CF_CONFIG="${XML_DIR}/cf/Configuration.xml"
CFE_CONFIG="${XML_DIR}/cfe/BenchmarkTests/Configuration.xml"
EXPORT_STAMP="${XML_DIR}/.edt-export-complete"

if [[ ! -f "${CF_CONFIG}" || ! -f "${CFE_CONFIG}" || ! -f "${EXPORT_STAMP}" ]]; then
  echo "Ошибка: нет отметки завершённого экспорта cf/cfe; выполните make export-xml." >&2
  exit 1
fi

STALE_CF="$(find "${WORKSPACE}/edt/benchmark/src" -newer "${EXPORT_STAMP}" -print -quit 2>/dev/null || true)"
STALE_CFE="$(find "${WORKSPACE}/edt/BenchmarkTests/src" -newer "${EXPORT_STAMP}" -print -quit 2>/dev/null || true)"

if [[ -n "${STALE_CF}" || -n "${STALE_CFE}" ]]; then
  echo "Ошибка: экспорт XML устарел относительно EDT." >&2
  [[ -z "${STALE_CF}" ]] || echo "Обновите cf: ${STALE_CF}" >&2
  [[ -z "${STALE_CFE}" ]] || echo "Обновите cfe/BenchmarkTests: ${STALE_CFE}" >&2
  echo "Выполните make export-xml (или make export-xml-docker) перед прогоном." >&2
  exit 1
fi
