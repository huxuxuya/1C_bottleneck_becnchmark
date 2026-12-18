# Native ARM64 PostgreSQL with 1C patches from ALT Linux p10.
# The official ALT p10 repository publishes postgresql15-1C for aarch64; its
# server/contrib packages supply mchar. No amd64 image or copied extension is used.
FROM --platform=linux/arm64 alpine:3.22 AS ca-bundle

FROM --platform=linux/arm64 alt:p10

# ALT p10's minimal image has no CA bundle. The Yandex mirror redirects package
# downloads to HTTPS, so copy a standard Alpine CA bundle into the build stage.
COPY --from=ca-bundle /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt

RUN sed -i \
        's@http://ftp.altlinux.org/pub/distributions/ALTLinux@https://mirror.yandex.ru/altlinux@g' \
        /etc/apt/sources.list.d/alt.list \
    && apt-get -o Acquire::https::CaInfo=/etc/ssl/certs/ca-certificates.crt update \
    && apt-get -o Acquire::https::CaInfo=/etc/ssl/certs/ca-certificates.crt install -y \
        glibc-i18ndata \
        glibc-locales \
        glibc-utils \
        postgresql15-1C-server \
        postgresql15-1C-contrib \
    && localedef -i ru_RU -c -f UTF-8 ru_RU.UTF-8 \
    && rm -rf /var/lib/pgsql/data \
    && test "$(uname -m)" = aarch64 \
    && command -v postgres \
    && command -v initdb \
    && find /usr -path '*/extension/mchar.control' -print -quit | grep -q . \
    && rm -rf /var/cache/apt /var/lib/apt/lists/*

ENV LANG=ru_RU.UTF-8 \
    LC_ALL=ru_RU.UTF-8 \
    PGDATA=/var/lib/pgsql/data \
    MAX_PREPARED_TRANSACTIONS=100

COPY docker/postgres/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod 0755 /usr/local/bin/docker-entrypoint.sh

EXPOSE 5432

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["postgres"]
