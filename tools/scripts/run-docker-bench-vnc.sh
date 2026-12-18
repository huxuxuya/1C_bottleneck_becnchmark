#!/usr/bin/env bash
set -euo pipefail

cat >&2 <<'MESSAGE'
Этот исторический VNC-маршрут использовал отдельные PostgreSQL и ИБ Bench086 и отключён.
Для проектной клиент-серверной UI-проверки используйте единственную ИБ benchmark_ib:
  make ui-screenshot-cluster
Для обновления конфигурации и YAxUnit используйте:
  make test-postgres
MESSAGE
exit 2
