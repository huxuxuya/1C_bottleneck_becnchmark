#!/usr/bin/env python3
"""Probe: launch the 1C client against an existing file IB and watch for startup output."""
import os, subprocess, sys, time, threading

ws = os.environ.get("WORKSPACE", os.getcwd())
client_bin = "/opt/1cv8/8.5.1.1621/1cv8"
ib_dir = os.path.join(ws, "build", "ib-issue15-iso")
out_log = os.path.join(ws, "build", "reports-issue15-iso3-probe", "platform.log")
run_cfg = os.path.join(ws, "build", "reports-issue15-iso3", "yaxunit-run.json")

os.makedirs(os.path.dirname(out_log), exist_ok=True)
args = [
    client_bin, "ENTERPRISE", f"/F{ib_dir}\\",
    "/Out", out_log, "-NoTruncate",
    "/DisableStartupDialogs", "/DisableStartupMessages",
    f"/CRunUnitTests={run_cfg}",
]
print("launching:", " ".join(args))
with open(out_log, "wb") as f:
    p = subprocess.Popen(args, stdout=f, stderr=subprocess.STDOUT)

deadline = time.time() + 30
last_size = -1
while time.time() < deadline:
    time.sleep(3)
    try:
        sz = os.path.getsize(out_log)
    except OSError:
        sz = 0
    rc = p.poll()
    print(f"t={int(time.time() - (deadline - 30))}s size={sz} rc={rc}")
    if rc is not None:
        print(f"client exited early with rc={rc}")
        break
    if sz != last_size:
        last_size = sz
if p.poll() is None:
    print("terminating client after 30s probe window")
    p.terminate()
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
print("probe done, platform.log size:", os.path.getsize(out_log))