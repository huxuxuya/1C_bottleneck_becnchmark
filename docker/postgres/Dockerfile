# Вариант 2: образ PostgreSQL for 1C (PostgresPro 1C) для стенда test-postgres (issue #8).
# База на базе PostgreSQL for 1C: расширение mchar уже включено в образ —
# .so из vanilla PostgreSQL не копируется (ABI mismatch, см. AGENTS.md).
# Базовый образ переопределяется через POSTGRES_1C_BASE_IMAGE (build arg)
# или POSTGRES_1C_IMAGE (тег результата, см. docker/docker-compose.yml).
ARG POSTGRES_1C_BASE_IMAGE=cluster-lic-postgrespro-1c:16.14-amd64
FROM ${POSTGRES_1C_BASE_IMAGE}

# Локаль ru_RU.UTF-8 для initdb --locale=ru_RU.UTF-8.
# В текущем базовом образе локаль уже есть; генерация выполняется только при её отсутствии.
RUN if ! locale -a 2>/dev/null | grep -qix 'ru_RU.utf8'; then \
        sed -i 's/^# *ru_RU.UTF-8/ru_RU.UTF-8/' /etc/locale.gen \
        && locale-gen ru_RU.UTF-8; \
    fi

ENV LANG=ru_RU.UTF-8 \
    LC_ALL=ru_RU.UTF-8 \
    MAX_PREPARED_TRANSACTIONS=100

COPY docker/postgres/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

EXPOSE 5432

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["postgres"]