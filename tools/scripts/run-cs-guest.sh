#!/usr/bin/env bash
# Host launcher for an already provisioned guest database.
set -euo pipefail
cd "$(dirname "$0")/../.."
profile=${1:-check}
case "$profile" in
  # guest06 live step: the snapshot deadline (ПределВремениСекунд
  # guest-posting=120) bounds a step that may legally stay silent in the
  # YAxUnit logs for that long, so idle must exceed it: 180 = 120s deadline
  # + margin for polling/finish. YAXUNIT_STARTUP_TIMEOUT=120 (awaiting the
  # first YAxUnit record) is separate and stays unchanged.
  guest06) idle=180 ;;
  # guest13 live tests: silence inside a YAxUnit test is legal up to the
  # background test's poll deadline ЛимитОпросаСек=600 (the ladder's 180s
  # budget sits inside it), so idle must exceed the worst legal deadline:
  # 660 = 600s deadline + margin.
  guest13) idle=660 ;;
  # check stays 60: preflight runs /bin/true under the watcher, not a client test.
  check) idle=60 ;;
  safe) idle=0 ;;
  *) echo "Usage: $0 check|guest06|guest13|safe [benchmark_ib_guest2|benchmark_ib_guest]" >&2; exit 2 ;;
esac
ib=${2:-benchmark_ib_guest2}
case "$ib" in benchmark_ib_guest|benchmark_ib_guest2) ;; *) echo "Unknown guest DB" >&2; exit 2 ;; esac
default_image=pg-amd64-client:8.5.1.1529-watch
image=${CS_CLIENT_IMAGE:-$default_image}
platform=${CS_CLIENT_PLATFORM:-linux/amd64}
client_bin=${CS_CLIENT_BIN:-/opt/1cv8/x86_64/8.5.1.1529/1cv8c}
client_libstdcxx=${CS_CLIENT_LIBSTDCXX:-/usr/lib/x86_64-linux-gnu/libstdc++.so.6}
if [[ "$image" == "$default_image" ]] && ! docker image inspect "$image" >/dev/null 2>&1; then
  docker build --platform "$platform" -t "$image" docker/cs-watch
fi
mkdir -p build
out=$(mktemp -d "$PWD/build/cs-$profile.XXXXXXXX")
echo "CS $profile central/$ib idle=$idle reports=$out"
started=$(date +%s)
observer=
finish_cs() {
  local rc=$?
  if [[ -n "$observer" ]]; then
    kill "$observer" 2>/dev/null || true
    wait "$observer" 2>/dev/null || true
  fi
  echo "profile=$profile ib=$ib exit=$rc elapsed_s=$(( $(date +%s) - started ))" | tee "$out/launcher.status" >&2 || true
  exit "$rc"
}
trap finish_cs EXIT
if [[ $profile != check ]] && command -v python3 >/dev/null; then
  python3 tools/scripts/cs_stall.py "$out" "$started" &
  observer=$!
fi
docker run --rm -i --platform "$platform" --network cluster-lic-851-net \
  -v "$PWD/tools:/tools:ro" -v "$out:/reports" \
  -e YAXUNIT_IDLE_TIMEOUT="$idle" -e YAXUNIT_STARTUP_TIMEOUT=120 \
  -e CS_CLIENT_BIN="$client_bin" -e CS_CLIENT_LIBSTDCXX="$client_libstdcxx" \
  "$image" -seu -- "$profile" "$ib" <<'CLIENT'
set -o pipefail
bin=${CS_CLIENT_BIN:-/opt/1cv8/x86_64/8.5.1.1529/1cv8c}
test -x "$bin"
getent hosts central
python3 --version
export LD_PRELOAD=${CS_CLIENT_LIBSTDCXX:-/usr/lib/x86_64-linux-gnu/libstdc++.so.6}
if [[ $1 == check ]]; then
  xvfb-run -a python3 /tools/scripts/watch_1c.py /reports/yaxunit.log /reports/platform.log /bin/true
  echo "CS preflight OK"
  exit 0
fi
cd /reports
python3 - "$1" <<'PY'
import json, sys
from pathlib import Path
cfg = json.loads(Path('/tools/config/yaxunit.json').read_text().replace('/workspace/build/reports', '/reports'))
if sys.argv[1] != 'safe':
    module = {'guest06':'Тест_Гость06_Исполнитель','guest13':'Тест_Гость13_Проводка'}[sys.argv[1]]
    cfg['filter']['modules'] = [module]
Path('run.json').write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
PY
timeout -k 10 1800 xvfb-run -a -s '-screen 0 1280x800x24' \
  python3 /tools/scripts/watch_1c.py /reports/yaxunit.log /reports/platform.log \
  "$bin" ENTERPRISE "/Scentral\\$2" /Out /reports/platform.log -NoTruncate \
  /DisableStartupDialogs /DisableStartupMessages /CRunUnitTests=/reports/run.json
python3 - "$1" <<'PY'
import json, sys, re
from pathlib import Path
from xml.etree import ElementTree as ET
profile = sys.argv[1]
code = Path('exitcode.txt').read_text(encoding='utf-8-sig').strip()
root = ET.parse('junit.xml')
suites = list(root.iter('testsuite'))
cases = list(root.iter('testcase'))
bad = sum(int(s.get(k, 0)) for s in suites for k in ('failures','errors','skipped'))
minimum = {'guest06':7, 'guest13':3, 'safe':221}[profile]
progress = re.findall(r'\((\d+)/(\d+)\) Завершен тест', Path('yaxunit.log').read_text(errors='replace'))
print(f'YAxUnit exit={code}, cases={len(cases)}, failures+errors+skipped={bad}, progress={progress[-1:]}')
if code != '0' or bad or len(cases) < minimum or any(root.find('.//'+tag) is not None for tag in ('failure','error','skipped')):
    sys.exit(1)
if not progress or tuple(map(int,progress[-1])) != (len(cases),len(cases)):
    sys.exit('Incomplete test progress')
if profile != 'safe':
    module = json.loads(Path('run.json').read_text())['filter']['modules'][0]
    if len(cases) != minimum or any(not c.get('classname','').startswith(module+'.') for c in cases):
        sys.exit('Unexpected testcase for selected module')
PY
if [[ $1 == guest13 ]]; then python3 /tools/scripts/check_guest13_junit.py junit.xml; fi
CLIENT
