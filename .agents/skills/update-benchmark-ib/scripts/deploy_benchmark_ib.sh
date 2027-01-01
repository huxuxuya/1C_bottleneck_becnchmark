#!/usr/bin/env bash
set -euo pipefail

CF_DIR="${1:-}"
if [[ -z "${CF_DIR}" || ! -f "${CF_DIR}/Configuration.xml" ]]; then
  echo "Использование: $0 /путь/к/xml/cf (должен содержать Configuration.xml)" >&2
  exit 2
fi

SRV_CONTAINER="${SRV_CONTAINER:-onec-benchmark-1c-server-1}"
PG_CONTAINER="${PG_CONTAINER:-onec-benchmark-postgres-1}"
PG_HOST="${PG_HOST:-postgres}"
PG_USER="${PG_USER:-postgres}"
IB_NAME="${IB_NAME:-benchmark_ib}"
ONEC_BIN_DIR="${ONEC_BIN_DIR:-/opt/1cv8/arm64/8.5.1.1529}"
RAC_PORT="${RAC_PORT:-1545}"

# 1. Pre-flight: PostgreSQL must be healthy before touching ibcmd/rac.
PG_HEALTH="$(docker inspect --format '{{.State.Health.Status}}' "${PG_CONTAINER}" 2>/dev/null || echo 'missing')"
if [[ "${PG_HEALTH}" != "healthy" ]]; then
  echo "Ошибка: контейнер ${PG_CONTAINER} в состоянии '${PG_HEALTH}' (ожидается 'healthy')." >&2
  echo "Если docker restart зависает ('did not receive an exit event'), перезапустите Docker Desktop." >&2
  exit 1
fi

# 2. Copy XML configuration into the 1C server container.
docker exec "${SRV_CONTAINER}" rm -rf /tmp/bench_ib_cf /tmp/bench_ib_upd_data
docker cp "${CF_DIR}" "${SRV_CONTAINER}:/tmp/bench_ib_cf"

# 3. Terminate all sessions on target infobase and import + apply --force.
docker exec "${PG_CONTAINER}" printenv POSTGRES_PASSWORD | docker exec -i "${SRV_CONTAINER}" bash -ec '
  read -r pass
  cd "$1"
  ib_name="$2"
  pg_host="$3"
  pg_user="$4"
  rac_port="$5"

  cluster_id="$(./rac cluster list "localhost:${rac_port}" | awk "/^cluster[[:space:]]*:/ {print \$3; exit}")"
  if [[ -n "${cluster_id}" ]]; then
    ib_id="$(./rac infobase summary list "localhost:${rac_port}" --cluster="${cluster_id}" \
      | awk -v target="${ib_name}" "/^infobase[[:space:]]*:/ {id=\$3} /^name[[:space:]]*:/ && \$3==target {print id; exit}")"
    if [[ -n "${ib_id}" ]]; then
      for sid in $(./rac session list "localhost:${rac_port}" --cluster="${cluster_id}" --infobase="${ib_id}" \
        | awk "/^session[[:space:]]*:/ {print \$3}"); do
        echo "[INFO] Завершение сеанса ${sid}..."
        ./rac session terminate "localhost:${rac_port}" --cluster="${cluster_id}" --session="${sid}" || true
      done
    fi
  fi

  args=(--dbms=PostgreSQL --db-server="${pg_host}" --db-name="${ib_name}" --db-user="${pg_user}" --db-pwd="${pass}" --data=/tmp/bench_ib_upd_data)
  ./ibcmd infobase config import /tmp/bench_ib_cf "${args[@]}"
  ./ibcmd infobase config apply --force "${args[@]}"
  rm -rf /tmp/bench_ib_cf /tmp/bench_ib_upd_data
' _ "${ONEC_BIN_DIR}" "${IB_NAME}" "${PG_HOST}" "${PG_USER}" "${RAC_PORT}"
