#!/bin/bash
# Запускает ragent, ждёт его TCP listener и только затем запускает RAS.
# Если поднять ras до ragent, RAS может остаться недоступным для RAC даже после
# появления кластера. В контейнере 18.12.2026 это подтвердилось: новый RAS,
# запущенный после готовности ragent, отвечал на cluster list.

RAGENT=$(find /opt/1cv8 -type f -name ragent -print -quit)
RAS=$(find /opt/1cv8 -type f -name ras -print -quit)

if [ -z "$RAS" ] || [ -z "$RAGENT" ]; then
    echo "1c-server-start: не найдены бинарники платформы 1С в /opt/1cv8" >&2
    echo "RAS=$RAS RAGENT=$RAGENT" >&2
    exit 127
fi

RAGENT_PORT=1540
RAGENT_REGPORT=1541
RPHOST_RANGE=1560:1591
RAS_PORT=1545
RAGENT_PID=

stop_ragent() {
    pkill -TERM -x ragent 2>/dev/null || true
    if [ -n "$RAGENT_PID" ]; then
        wait "$RAGENT_PID" 2>/dev/null || true
    fi
}
trap 'stop_ragent; exit 0' TERM INT

"$RAGENT" \
    -d /var/1C/srvinfo \
    -port "$RAGENT_PORT" \
    -regport "$RAGENT_REGPORT" \
    -range "$RPHOST_RANGE" \
    -seclev 0 \
    -pingPeriod 1000 \
    -pingTimeout 5000 \
    -debug &
RAGENT_PID=$!

# Bash /dev/tcp confirms the listener is reachable before RAS attaches to it.
ready=0
for _ in $(seq 1 60); do
    if (exec 3<>"/dev/tcp/127.0.0.1/${RAGENT_PORT}") 2>/dev/null; then
        ready=1
        break
    fi
    sleep 1
done

if [ "$ready" -ne 1 ]; then
    echo "1c-server-start: ragent не открыл порт ${RAGENT_PORT} за 60 секунд" >&2
    stop_ragent
    exit 1
fi

if ! "$RAS" --port="$RAS_PORT" cluster --daemon "localhost:${RAGENT_PORT}"; then
    echo "1c-server-start: не удалось запустить RAS на порту ${RAS_PORT}" >&2
    stop_ragent
    exit 1
fi

ras_ready=0
for _ in $(seq 1 10); do
    if (exec 3<>"/dev/tcp/127.0.0.1/${RAS_PORT}") 2>/dev/null; then
        ras_ready=1
        break
    fi
    sleep 1
done
if [ "$ras_ready" -ne 1 ]; then
    echo "1c-server-start: RAS не открыл порт ${RAS_PORT} за 10 секунд" >&2
    stop_ragent
    exit 1
fi

# Завершает спящие/неактивные WebClient-сеансы старше ONEC_IDLE_WEB_SESSION_TIMEOUT_SEC
# (по умолчанию 300 с / 5 мин), чтобы не занимать лицензии после закрытия вкладок.
RAC=$(find /opt/1cv8 -type f -name rac -print -quit)
IDLE_WEB_TIMEOUT="${ONEC_IDLE_WEB_SESSION_TIMEOUT_SEC:-300}"
reap_idle_web_sessions() {
    local cluster_id
    [ -n "$RAC" ] || return 0
    [ "$IDLE_WEB_TIMEOUT" -gt 0 ] 2>/dev/null || return 0
    while pgrep -x ragent >/dev/null 2>&1; do
        sleep 60
        cluster_id=$("$RAC" "127.0.0.1:${RAS_PORT}" cluster list 2>/dev/null | awk '/^cluster/{print $3; exit}')
        [ -n "$cluster_id" ] || continue
        "$RAC" "127.0.0.1:${RAS_PORT}" session list --cluster="$cluster_id" 2>/dev/null | python3 -c '
import datetime, subprocess, sys
rac, cluster, timeout = sys.argv[1], sys.argv[2], int(sys.argv[3])
now = datetime.datetime.utcnow()
cur = {}
def flush():
    sid = cur.get("session")
    app = cur.get("app-id", "")
    la = cur.get("last-active-at", "")
    if sid and app == "WebClient" and la:
        try:
            dt = datetime.datetime.strptime(la[:19], "%Y-%m-%dT%H:%M:%S")
            if (now - dt).total_seconds() > timeout:
                subprocess.run([rac, "127.0.0.1:1545", "session", "terminate", f"--cluster={cluster}", f"--session={sid}"], check=False)
        except ValueError:
            pass
for line in sys.stdin:
    line = line.strip()
    if not line:
        flush(); cur = {}
    elif ":" in line:
        k, v = line.split(":", 1)
        cur[k.strip()] = v.strip()
flush()
' "$RAC" "$cluster_id" "$IDLE_WEB_TIMEOUT" >/dev/null 2>&1 || true
    done
}
reap_idle_web_sessions &

# ragent may detach during startup when launched from the supervisor shell.
# Monitor its actual process name rather than only the original background PID.
while pgrep -x ragent >/dev/null 2>&1; do
    sleep 2
done
wait "$RAGENT_PID" 2>/dev/null || true
echo "1c-server-start: ragent завершился" >&2
exit 1
