#!/usr/bin/env bash
set -euo pipefail

ONEC_SERVER_HOST="${ONEC_SERVER_HOST:-1c-server}"
ONEC_RMGR_PORT="${ONEC_RMGR_PORT:-1541}"
ONEC_IB_NAME="${ONEC_IB_NAME:-benchmark_ib}"
ONEC_WEB_BASE="${ONEC_WEB_BASE:-/${ONEC_IB_NAME}}"
WEB_DIR="/var/www/1c/${ONEC_IB_NAME}"

WEBINST="$(find /opt/1cv8 -type f -name webinst 2>/dev/null | sort -V | tail -n 1 || true)"
if [[ -z "${WEBINST}" ]]; then
  echo "ERROR: webinst not found under /opt/1cv8" >&2
  exit 1
fi

mkdir -p "${WEB_DIR}"
chown www-data:www-data "${WEB_DIR}"

CONN_STR="Srvr=${ONEC_SERVER_HOST}:${ONEC_RMGR_PORT};Ref=${ONEC_IB_NAME};"

if ! grep -q "1cws-process" /etc/apache2/apache2.conf; then
  "${WEBINST}" -publish -apache24 \
    -wsdir "${ONEC_WEB_BASE#/}" \
    -dir "${WEB_DIR}" \
    -connstr "${CONN_STR}" \
    -confPath /etc/apache2/apache2.conf
fi

# Гарантируем, что default.vrd актуален для текущих переменных окружения.
cat > "${WEB_DIR}/default.vrd" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<point xmlns="http://v8.1c.ru/8.2/virtual-resource-system"
       xmlns:xs="http://www.w3.org/2001/XMLSchema"
       xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
       base="${ONEC_WEB_BASE}"
       ib="${CONN_STR}">
  <ws pointEnableCommon="true"/>
  <standardOdata enable="false" reuseSessions="autouse" sessionMaxAge="20" poolSize="10" poolTimeout="5"/>
</point>
EOF
chown www-data:www-data "${WEB_DIR}/default.vrd"

# Убираем предупреждение Apache про ServerName.
echo "ServerName localhost" > /etc/apache2/conf-available/servername.conf
a2enconf servername >/dev/null

# Редирект с корня / на публикацию 1С, чтобы открытие http://localhost:8088 сразу вело в базу.
cat > /etc/apache2/conf-available/1c-root-redirect.conf <<EOF
RedirectMatch ^/$ ${ONEC_WEB_BASE}/
EOF
a2enconf 1c-root-redirect >/dev/null

exec apachectl -D FOREGROUND
