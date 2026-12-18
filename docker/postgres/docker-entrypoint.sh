#!/bin/bash
# Инициализация тестового стенда PostgreSQL for 1C (ALT Linux p10, ARM64).
#
# База данных для 1С создаётся ТОЛЬКО через 1С (ibcmd/rac с --create-database,
# см. AGENTS.md «PostgreSQL-ИБ: только образ PostgreSQL for 1C и создание через 1С»).
# Этот entrypoint готовит сам кластер СУБД: initdb с ru_RU.UTF-8/UTF8,
# trust-auth и max_prepared_transactions (нужно серверу 1С).
# mchar установлен пакетами postgresql15-1C-server/contrib — .so не копируется.
set -e

# Если контейнеру передана собственная команда (bash, psql и т.п.) — просто выполнить её.
if [ "$1" != 'postgres' ]; then
    exec "$@"
fi

: "${PGDATA:=/var/lib/pgsql/data}"

# initdb и postgres не работают от root. runuser не открывает PAM-сессию:
# su в минимальном контейнере ALT завершается с ошибкой «Cannot make/remove an
# entry for the specified session».
as_postgres() {
    runuser -u postgres -- /bin/sh -c "$*"
}

# Владелец данных должен совпадать с пользователем postgres этого образа
# (в примонтированном томе могут остаться файлы другого образа, например uid 70).
mkdir -p "$PGDATA"
chown -R postgres:postgres "$PGDATA"

if [ ! -s "$PGDATA/PG_VERSION" ]; then
    echo "docker-entrypoint: инициализация кластера СУБД в $PGDATA (только при первом старте)"

    # Права на каталог данных и его родителя (том может быть примонтирован пустым).
    chown -R postgres:postgres "$(dirname "$PGDATA")"

    # POSTGRES_INITDB_ARGS из окружения/Compose, например:
    #   "--locale=ru_RU.UTF-8 --encoding=UTF8"
    initdb_args=()
    if [ -n "${POSTGRES_INITDB_ARGS:-}" ]; then
        read -r -a initdb_args <<< "$POSTGRES_INITDB_ARGS"
    fi

    # Аутентификация: trust для локальных/стендовых соединений (issue #8).
    # Совместимо с официальным поведением: если задан POSTGRES_HOST_AUTH_METHOD,
    # он применяется и к local, и к host-соединениям.
    if [ -n "${POSTGRES_HOST_AUTH_METHOD:-}" ]; then
        initdb_args+=(--auth-host="${POSTGRES_HOST_AUTH_METHOD}" --auth-local="${POSTGRES_HOST_AUTH_METHOD}")
    elif [ -n "${POSTGRES_PASSWORD:-}" ]; then
        initdb_args+=(--auth-host=scram-sha-256)
    fi

    as_postgres "initdb -D '$PGDATA' ${initdb_args[*]}"
fi

# trust-auth для удалённых подключений (issue #8): initdb --auth-host=trust
# может создать только loopback-записи, но раннер и кластер 1С подключаются
# по TCP из других контейнеров.
# Строка добавляется идемпотентно при КАЖДОМ старте (до запуска postgres).
if [ "${POSTGRES_HOST_AUTH_METHOD:-}" = "trust" ]; then
    if ! grep -qE '^[[:space:]]*host[[:space:]]+all[[:space:]]+all[[:space:]]+all[[:space:]]+trust[[:space:]]*$' "$PGDATA/pg_hba.conf"; then
        echo "host all all all trust" >> "$PGDATA/pg_hba.conf"
    fi
fi

# Обязательные параметры применяются и при перезапуске уже инициализированного тома:
# в postgresql.conf действует ПОСЛЕДНЕЕ присваивание параметра.
# max_prepared_transactions > 0 обязателен серверу 1С (двухфазные транзакции).
required_mpt="${MAX_PREPARED_TRANSACTIONS:-100}"
current_mpt=$(sed -nE 's/^[[:space:]]*max_prepared_transactions[[:space:]]*=[[:space:]]*([0-9]+).*/\1/p' "$PGDATA/postgresql.conf" | tail -1)
if [ "${current_mpt:-0}" -lt "$required_mpt" ]; then
    {
        echo ""
        echo "# Добавлено docker-entrypoint.sh (issue #8): требуется серверу 1С"
        echo "max_prepared_transactions = ${required_mpt}"
    } >> "$PGDATA/postgresql.conf"
fi

# listen_addresses='*' — чтобы раннер и кластер 1С подключались по TCP из других контейнеров.
last_listen=$(sed -nE "s/^[[:space:]]*listen_addresses[[:space:]]*=[[:space:]]*'?([^[:space:];]+)'?[;]?.*/\1/p" "$PGDATA/postgresql.conf" | tail -1)
case "$last_listen" in
    '*'|'0.0.0.0'|'')
        echo "listen_addresses = '*'" >> "$PGDATA/postgresql.conf"
        ;;
esac

exec runuser -u postgres -- postgres -D "$PGDATA"
