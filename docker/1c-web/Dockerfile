# Веб-сервер 1С (Apache 2.4 + модуль wsap24.so) поверх готового образа onec-benchmark:latest.
# Не пересобирает базовый 4.3 GB образ: доустанавливает только apache2 и пакеты ws/ws-nls.
ARG BASE_IMAGE=onec-benchmark:latest
FROM ${BASE_IMAGE}

USER root
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    apache2 \
    && rm -rf /var/lib/apt/lists/*

COPY docker/dist/1c-enterprise-*-ws_*.deb docker/dist/1c-enterprise-*-ws-nls_*.deb /tmp/1c-ws/
RUN dpkg -i /tmp/1c-ws/1c-enterprise-*-ws_*.deb \
            /tmp/1c-ws/1c-enterprise-*-ws-nls_*.deb \
    || (apt-get update && apt-get install -f -y && rm -rf /var/lib/apt/lists/*) \
    && rm -rf /tmp/1c-ws

COPY docker/1c-web/start-web.sh /usr/local/bin/1c-web-start.sh
RUN chmod 0755 /usr/local/bin/1c-web-start.sh

EXPOSE 80
ENTRYPOINT ["/usr/local/bin/1c-web-start.sh"]
