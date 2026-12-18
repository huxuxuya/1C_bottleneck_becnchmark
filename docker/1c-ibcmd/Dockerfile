# Вариант 1: Образ для запуска ibcmd + headless клиента 1С (YAxUnit) без полноценного кластера.
# Положите .deb-пакеты платформы 1С в docker/dist/: common, server, client, client-nls
# (arm64, 8.5.1.1529). НЕ кладите thin-client/thin-client-nls: он конфликтует с common
# в dpkg (trying to overwrite addin.so) и не даёт ibcmd/rac/ragent — проверено живьём 18.12.
# Либо передайте BASE_IMAGE с уже установленной платформой 1С.
ARG BASE_IMAGE=ubuntu:22.04
FROM ${BASE_IMAGE}

USER root
ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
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
    xauth \
    xdotool \
    xvfb \
    && sed -i '/ru_RU.UTF-8/s/^# //g' /etc/locale.gen \
    && locale-gen ru_RU.UTF-8 \
    && rm -rf /var/lib/apt/lists/*

ENV LANG=ru_RU.UTF-8
ENV LC_ALL=ru_RU.UTF-8

# Установка .deb-пакетов 1С, если они скопированы в docker/dist/
COPY docker/dist/ /tmp/1c-dist/
RUN if ls /tmp/1c-dist/*.deb >/dev/null 2>&1; then \
      dpkg -i /tmp/1c-dist/*.deb || apt-get update && apt-get install -f -y; \
    fi && rm -rf /tmp/1c-dist /var/lib/apt/lists/* && \
    find /opt/1cv8 -maxdepth 4 -type l -name 'libstdc++.so.6' -delete

WORKDIR /workspace
ENTRYPOINT ["/bin/bash"]
