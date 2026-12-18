# Единый образ 1С для всех ролей проекта: серверный демон (ragent/ras/rmngr/rphost),
# файловый раннер (ibcmd + клиент YAxUnit) и клиентский прогон против PostgreSQL.
# Раньше это были два образа (onec-benchmark-server и onec-benchmark-ibcmd), дублировавшие
# платформу 1С (~4.5 GB на диск). Теперь один образ onec-benchmark:latest.
#
# Архитектура .deb в docker/dist/ должна совпадать с DOCKER_PLATFORM.
# НЕ кладите thin-client/thin-client-nls: он конфликтует с common в dpkg
# (trying to overwrite addin.so) и не даёт ibcmd/rac/ragent — проверено живьём 18.12.
ARG BASE_IMAGE=ubuntu:22.04
ARG POSTGRES_1C_BASE_IMAGE=cluster-lic-postgrespro-1c:16.14-amd64
# Стадия только извлекает файлы (psql/libpq), ничего не исполняет, поэтому
# platform=linux/amd64: buildkit берёт локальный образ amd64 и не пытится
# тянуть его из реестра при сборке другой архитектуры (у PostgresPro 1C
# в repo.postgres.ru нет arm64-пакетов — проверено 18.12).
FROM --platform=linux/amd64 ${POSTGRES_1C_BASE_IMAGE} AS pg-client

FROM ${BASE_IMAGE}
ARG INSTALL_OS_DEPENDENCIES=1
ARG INSTALL_1C_PACKAGES=1

USER root
ENV DEBIAN_FRONTEND=noninteractive

# Зависимости: надмножество прежних образов сервера и ibcmd. GUI/X11-стек нужен
# клиенту и YAxUnit-раннеру; серверной роли он не мешает.
RUN if [ "${INSTALL_OS_DEPENDENCIES}" = "1" ]; then \
    apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    fontconfig \
    fonts-dejavu-core \
    fonts-liberation \
    iproute2 \
    libfreetype6 \
    libatk1.0-0 \
    libcups2 \
    libgdk-pixbuf-2.0-0 \
    libglib2.0-0 \
    libglu1-mesa \
    libgsf-1-114 \
    libgtk-3-0 \
    libjavascriptcoregtk-4.0-18 \
    libodbc1 \
    libsoup2.4-1 \
    libwebkit2gtk-4.0-37 \
    libx11-6 \
    libxcb1 \
    libxrender1 \
    locales \
    openbox \
    python3 \
    procps \
    scrot \
    util-linux \
    xauth \
    xdotool \
    xvfb \
    && sed -i '/ru_RU.UTF-8/s/^# //g' /etc/locale.gen \
    && locale-gen ru_RU.UTF-8 \
    && rm -rf /var/lib/apt/lists/*; \
    fi

ENV LANG=ru_RU.UTF-8
ENV LC_ALL=ru_RU.UTF-8

# psql для сброса тестовой БД берём из того же PostgreSQL for 1C образа. Это
# исключает отдельную загрузку postgresql-client и гарантирует совпадение libpq.
COPY --from=pg-client /opt/pgpro/1c-16/bin/psql /opt/pgpro/1c-16/bin/psql
COPY --from=pg-client /opt/pgpro/1c-16/lib/libpq.so.5* /opt/pgpro/1c-16/lib/
COPY docker/1c/psql-entrypoint.sh /usr/local/bin/psql
RUN chmod 0755 /usr/local/bin/psql
# На arm64-сборке заменяем amd64-клиент на нативный: psql из PostgresPro нужен
# только для сброса тестовой БД (build-and-test.sh), протокол PG14-клиента
# совместим с сервером 1C-16. libpq.so.5 подменяем симлинком на системную,
# чтобы entrypoint-обёртка (/usr/local/bin/psql) не трогала чужие пути.
RUN if [ "$TARGETPLATFORM" = "linux/arm64" ]; then \
      apt-get update && apt-get install -y --no-install-recommends postgresql-client \
      && rm -f /opt/pgpro/1c-16/bin/psql /opt/pgpro/1c-16/lib/libpq.so.5* \
      && ln -s /usr/bin/psql /opt/pgpro/1c-16/bin/psql \
      && ln -s "$(find /usr/lib -name 'libpq.so.5' | head -1)" /opt/pgpro/1c-16/lib/libpq.so.5; \
    fi

# Установка .deb-пакетов 1С, если они скопированы в docker/dist/.
# Порядок зависимостей явный: common -> server -> client (dpkg -i не переставляет
# пакеты сам; при обратном порядке конфигурация падает с "dependency problems").
COPY docker/dist/ /tmp/1c-dist/
RUN if [ "${INSTALL_1C_PACKAGES}" = "1" ] && ls /tmp/1c-dist/*.deb >/dev/null 2>&1; then \
      dpkg -i /tmp/1c-dist/1c-enterprise-*-common_*.deb \
              /tmp/1c-dist/1c-enterprise-*-common-nls_*.deb \
              /tmp/1c-dist/1c-enterprise-*-server_*.deb \
              /tmp/1c-dist/1c-enterprise-*-server-nls_*.deb \
              /tmp/1c-dist/1c-enterprise-*-client_*.deb \
              /tmp/1c-dist/1c-enterprise-*-client-nls_*.deb \
      || apt-get update && apt-get install -f -y; \
    fi && rm -rf /tmp/1c-dist /var/lib/apt/lists/* && \
    find /opt/1cv8 -maxdepth 4 -type l -name 'libstdc++.so.6' -delete

# Техжурнал (как в прежнем образе сервера).
COPY docker/techlog/logcfg.xml /opt/1cv8/conf/logcfg.xml

# Скрипт запуска серверного демона (логика прежнего CMD образа onec-benchmark-server).
COPY docker/1c/start-server.sh /usr/local/bin/1c-server-start.sh
RUN chmod 0755 /usr/local/bin/1c-server-start.sh

WORKDIR /workspace
ENTRYPOINT ["/bin/bash"]
