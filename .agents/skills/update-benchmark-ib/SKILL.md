---
name: update-benchmark-ib
description: Быстрая накатка изменений конфигурации в рабочую базу benchmark_ib (Docker): проверка здоровья PostgreSQL, принудительное завершение сеансов через rac, импорт и apply --force через ibcmd.
---

# Навык: update-benchmark-ib — быстрая накатка изменений в `benchmark_ib`

Используй этот навык, когда нужно максимально быстро применить правки конфигурации в локальную клиент-серверную базу `benchmark_ib` (`http://127.0.0.1:8088/benchmark_ib/`).

## 1. Быстрый запуск (1 команда)

Если XML конфигурации уже выгружен (например, `build/ui-cf.XXXXXXXX/xml/cf`):
```bash
bash .agents/skills/update-benchmark-ib/scripts/deploy_benchmark_ib.sh build/ui-cf.XXXXXXXX/xml/cf
```

Если нужен полный цикл (статика + свежий экспорт UI + накатка):
```bash
make check-fast && \
EDT_WS="$PWD/build/edt-ws-$(date +%s)" make ui-export >build/ui-export-latest.log 2>&1 && \
CF_DIR="$(grep -o '/[^ ]*/xml/cf' build/ui-export-latest.log | tail -n 1)" && \
bash .agents/skills/update-benchmark-ib/scripts/deploy_benchmark_ib.sh "$CF_DIR"
```

## 2. Что делает скрипт и зачем
1. **Проверяет здоровье `onec-benchmark-postgres-1`** (`State.Health.Status == healthy`). Если PostgreSQL `unhealthy`, сразу завершается с понятной ошибкой вместо бесконечного зависания `ibcmd`/`rac`.
2. **Убивает все активные сеансы `benchmark_ib` через `rac session terminate`** (чтобы обновление не ждало блокировок открытых вкладок браузера).
3. **Копирует XML в `/tmp/bench_ib_cf` и выполняет `ibcmd infobase config import` + `config apply --force`** в отдельном каталоге `--data=/tmp/bench_ib_upd_data`.
4. **Выводит новое поколение конфигурации** и удаляет временные папки в контейнере.

## 3. Переменные окружения (по умолчанию под локальный стек)
- `SRV_CONTAINER` — `onec-benchmark-1c-server-1`
- `PG_CONTAINER` — `onec-benchmark-postgres-1`
- `PG_HOST` — `postgres`
- `PG_USER` — `postgres`
- `IB_NAME` — `benchmark_ib`
- `ONEC_BIN_DIR` — `/opt/1cv8/arm64/8.5.1.1529`
- `RAC_PORT` — `1545`

## 4. Если зависло
- Если `onec-benchmark-postgres-1` в статусе `unhealthy` и `docker restart` не завершается (`did not receive an exit event`), перезапусти **Docker Desktop**, дождись `healthy` и запусти `deploy_benchmark_ib.sh` с уже готовым `xml/cf` (повторный `make ui-export` не нужен).
- После накатки переснимай кадры на `1440×900` и `1280×720` **в одной сессии Playwright**, открывая сразу `http://127.0.0.1:8088/benchmark_ib/ru_RU/` (без лишнего редиректа и перезапуска браузера на каждый кадр; см. `.agents/skills/1c-form/SKILL.md` и `docs/runbook.md#ui-first`).
