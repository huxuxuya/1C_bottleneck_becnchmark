#!/usr/bin/env bash
set -euo pipefail

network="${ONEC_DOCKER_NETWORK:-docker_default}"
server="${ONEC_SERVER_CONTAINER:-onec-benchmark-1c-server-1}"

fail() {
    echo "Сетевая политика Docker не соблюдена: $*" >&2
    exit 1
}

docker network inspect "$network" >/dev/null 2>&1 || fail "нет сети $network; сначала запусти make up-postgres"
masquerade="$(docker network inspect --format '{{index .Options "com.docker.network.bridge.enable_ip_masquerade"}}' "$network")"
ipv6="$(docker network inspect --format '{{.EnableIPv6}}' "$network")"
[[ "$masquerade" == "false" ]] || fail "$network должен иметь enable_ip_masquerade=false, получено: $masquerade"
[[ "$ipv6" == "false" ]] || fail "$network должен иметь EnableIPv6=false, получено: $ipv6"

docker inspect "$server" >/dev/null 2>&1 || fail "нет контейнера $server"
state="$(docker inspect --format '{{.State.Status}}' "$server")"
[[ "$state" == "running" ]] || fail "$server не запущен (state=$state)"

attached="$(docker inspect --format '{{range $name, $endpoint := .NetworkSettings.Networks}}{{printf "%s " $name}}{{end}}' "$server" | xargs)"
[[ "$attached" == "$network" ]] || fail "$server подключён к сетям [$attached], ожидалась только [$network]"
mode="$(docker inspect --format '{{.HostConfig.NetworkMode}}' "$server")"
[[ "$mode" != "host" ]] || fail "$server использует network_mode=host"

# Probe a literal public IPv4 address so a DNS failure cannot mask an allowed route.
if docker exec "$server" bash -lc 'timeout 4 bash -c "</dev/tcp/1.1.1.1/443"' >/dev/null 2>&1; then
    fail "из $server доступен внешний TCP 1.1.1.1:443"
fi

# Keep the supported laptop-client path alive through the published RAgent port.
published="$(docker port "$server" 1540/tcp 2>/dev/null | head -n 1)"
[[ -n "$published" ]] || fail "порт 1540/tcp не опубликован для локального клиента"
host_port="${published##*:}"
python3 - "$host_port" <<'PY'
import socket
import sys

try:
    with socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=3):
        pass
except OSError as exc:
    print(f"Сетевая политика Docker не соблюдена: host -> 1C port {sys.argv[1]} недоступен: {exc}", file=sys.stderr)
    raise SystemExit(1)
PY

echo "OK: сеть $network без IPv6 и source NAT; у $server нет дополнительной сети; внешний TCP заблокирован; опубликованный 1C port доступен с хоста."
