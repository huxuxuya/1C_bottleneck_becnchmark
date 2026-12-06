#!/usr/bin/env bash
# Запуск конфигурации «Бенчмарк узких мест 1С» в Docker-стенде с VNC-клиентом
# и снимок экрана.
#
# Стенд (контейнеры) живёт в соседнем репозитории cluster_lic:
#   cluster-lic-851-{central,ras,postgres,license}-1, lic-vnc-guest
#
# Использование:
#   tools/scripts/run-docker-bench-vnc.sh              # запустить + скриншот
#   tools/scripts/run-docker-bench-vnc.sh --repair-db  # сначала починить функции Bench086
#
# Переменные окружения:
#   GUEST        контейнер VNC-клиента        (lic-vnc-guest)
#   CLIENT_BIN   путь к 1cv8c в контейнере    (/opt/1cv8/arm64/8.5.1.1529/1cv8c)
#   CONN         строка подключения 1С        (/Scentral\Bench086)
#   TITLE        заголовок окна               (Бенчмарк узких мест 1С)
#   OUT_DIR      каталог для снимков          (<repo>/build/docker-shots)
#   TIMEOUT      ожидание окна, сек           (90)
set -euo pipefail

GUEST="${GUEST:-lic-vnc-guest}"
CLIENT_BIN="${CLIENT_BIN:-/opt/1cv8/arm64/8.5.1.1529/1cv8c}"
CONN="${CONN:-/Scentral\\Bench086}"
TITLE="${TITLE:-Бенчмарк узких мест 1С}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT_DIR="${OUT_DIR:-$ROOT/build/docker-shots}"
TIMEOUT="${TIMEOUT:-90}"

PG_CONTAINER="${PG_CONTAINER:-cluster-lic-851-postgres-1}"
PG_USER="${PG_USER:-onecadmin}"
BENCH_DB="${BENCH_DB:-bench086}"
DONOR_DB="${DONOR_DB:-conversion_source}"

need() { command -v "$1" >/dev/null 2>&1 || { echo "нет команды: $1" >&2; exit 1; }; }
need docker

repair_db() {
  echo "[db] проверяю системные функции 1С в $BENCH_DB ..."
  local have
  have="$(docker exec "$PG_CONTAINER" psql -U "$PG_USER" -d "$BENCH_DB" -tAc \
    "select count(*) from pg_proc p join pg_namespace n on n.oid=p.pronamespace
     where n.nspname='public' and p.proname='binrowver';")"
  if [ "$have" != "0" ]; then
    echo "[db] binrowver уже есть — пропускаю"
    return
  fi
  echo "[db] binrowver отсутствует — копирую недостающие функции/агрегаты из $DONOR_DB"
  local tmp_sql tmp_aggs
  tmp_sql="$(mktemp)"
  tmp_aggs="$(mktemp)"
  cat >"$tmp_sql" <<'SQL'
\pset tuples_only on
\pset format unaligned
\o /tmp/bench_missing.sql
select pg_get_functiondef(p.oid) || E';\n'
from pg_proc p join pg_namespace n on n.oid=p.pronamespace
where n.nspname='public' and p.prokind='f'
  and ((p.proname='binrowver')
    or (p.proname='btrim' and pg_get_function_identity_arguments(p.oid)='bdata bytea, blen integer')
    or (p.proname='datediff')
    or (p.proname='plpgsql_call_handler')
    or (p.proname in ('state_max_bool','state_max_bytea','state_min_bool','state_min_bytea')))
order by p.proname;
\o
SQL
  cat >"$tmp_aggs" <<'SQL'
CREATE AGGREGATE public.max(boolean) (SFUNC = public.state_max_bool, STYPE = boolean);
CREATE AGGREGATE public.min(boolean) (SFUNC = public.state_min_bool, STYPE = boolean);
CREATE AGGREGATE public.max(bytea)   (SFUNC = public.state_max_bytea, STYPE = bytea);
CREATE AGGREGATE public.min(bytea)   (SFUNC = public.state_min_bytea, STYPE = bytea);
SQL
  docker cp "$tmp_sql" "$PG_CONTAINER:/tmp/bench_gen.sql" >/dev/null
  docker cp "$tmp_aggs" "$PG_CONTAINER:/tmp/bench_aggs.sql" >/dev/null
  rm -f "$tmp_sql" "$tmp_aggs"
  docker exec "$PG_CONTAINER" psql -U "$PG_USER" -d "$DONOR_DB" -q -f /tmp/bench_gen.sql
  docker exec "$PG_CONTAINER" psql -U "$PG_USER" -d "$BENCH_DB" -v ON_ERROR_STOP=1 -f /tmp/bench_missing.sql
  docker exec "$PG_CONTAINER" psql -U "$PG_USER" -d "$BENCH_DB" -v ON_ERROR_STOP=1 -f /tmp/bench_aggs.sql
  echo "[db] готово"
}

launch_client() {
  echo "[client] останавливаю прежний 1cv8c ..."
  docker exec "$GUEST" sh -c 'pkill -KILL -x 1cv8c 2>/dev/null || true; sleep 1'
  docker exec "$GUEST" sh -c 'rm -f /tmp/bench086.log; touch /tmp/bench086.log; chown onec:onec /tmp/bench086.log'
  echo "[client] запускаю $CONN ..."
  docker exec -d -u onec \
    -e DISPLAY=:99 -e HOME=/home/onec -e V8_HOME=/opt/1cv8/arm64/8.5.1.1529 \
    -e LANG=ru_RU.UTF-8 -e LC_ALL=ru_RU.UTF-8 \
    -e LD_PRELOAD=/usr/lib/aarch64-linux-gnu/libstdc++.so.6 \
    "$GUEST" sh -c "$CLIENT_BIN ENTERPRISE \"$CONN\" /DisableStartupDialogs /DisableStartupMessages >> /tmp/bench086.log 2>&1"
}

wait_window() {
  local i info win
  for ((i = 0; i < TIMEOUT; i++)); do
    info="$(docker exec "$GUEST" sh -c 'DISPLAY=:99 xwininfo -root -children 2>/dev/null' || true)"
    win="$(printf '%s\n' "$info" | grep -F "$TITLE" | head -1 | awk '{print $1}')"
    if [ -n "$win" ]; then
      printf '%s' "$win"
      return 0
    fi
    sleep 1
  done
  return 1
}

mkdir -p "$OUT_DIR"
[ "${1:-}" = "--repair-db" ] && repair_db

launch_client
echo "[wait] жду окно «${TITLE}» (до ${TIMEOUT}s) ..."
WIN="$(wait_window)" || {
  echo "окно не появилось. Лог клиента:" >&2
  docker exec "$GUEST" sh -c 'tail -40 /tmp/bench086.log' >&2 || true
  exit 1
}
echo "[wait] окно $WIN"

docker exec "$GUEST" sh -c "DISPLAY=:99 import -window root /tmp/bench-root.png"
docker exec "$GUEST" sh -c "DISPLAY=:99 import -window '$WIN' /tmp/bench-win.png"
docker cp "$GUEST:/tmp/bench-root.png" "$OUT_DIR/docker-bench-root.png" >/dev/null
docker cp "$GUEST:/tmp/bench-win.png" "$OUT_DIR/docker-bench-win.png" >/dev/null

echo "[ok] снимки:"
echo "     $OUT_DIR/docker-bench-root.png"
echo "     $OUT_DIR/docker-bench-win.png"
