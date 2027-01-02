#!/usr/bin/env python3
"""Run the native diagnostic suite and validate its JSON contract."""

from __future__ import annotations

import json
import math
import subprocess
import sys


EXPECTED_CODES = [
    "CPU_002_INDEPENDENT_INSTRUCTIONS",
    "CPU_003_WAKE_LATENCY",
    "CPU_004_READY_QUEUE",
    "CPU_005_CPU_QUOTA",
    "CPU_006_SMT_COMPETITION",
    "CPU_007_CORE_MIGRATION",
    "CPU_008_IDLE_RECOVERY",
    "CPU_009_SUSTAINED_SPEED",
    "CPU_010_INTERRUPT_JITTER",
    "CPU_011_VCPU_WAIT",
    "CPU_014_NUMA_REMOTE_LATENCY",
    "CPU_015_NUMA_BANDWIDTH",
    "CPU_018_CACHE_LATENCY",
    "CPU_019_MEMORY_READ_BANDWIDTH",
    "CPU_020_MEMORY_WRITE_BANDWIDTH",
    "CPU_021_MEMORY_CONTENTION_LATENCY",
    "CPU_022_TLB_PRESSURE",
    "CPU_023_FALSE_SHARING",
    "CPU_024_GUEST_RECLAIM",
    "CPU_025_GUEST_SWAP_RETURN",
]


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: validate_diagnostics_json.py <cpu-frequency-cli>")
    output = subprocess.run(
        [sys.argv[1], "--all-diagnostics"], check=True, capture_output=True, text=True
    ).stdout
    results = json.loads(output)
    if [result.get("probeCode") for result in results] != EXPECTED_CODES:
        raise SystemExit("diagnostic suite returned missing, duplicate, or reordered probe codes")
    for result in results:
        for field in ("schemaVersion", "componentVersion", "probeName", "available", "status",
                      "primaryMetric", "primaryValue", "primaryUnit", "details", "measurements"):
            if field not in result:
                raise SystemExit(f"{result['probeCode']} is missing {field}")
        if result["schemaVersion"] != 1 or not isinstance(result["measurements"], dict):
            raise SystemExit(f"{result['probeCode']} has an incompatible JSON shape")
        if not math.isfinite(result["primaryValue"]):
            raise SystemExit(f"{result['probeCode']} returned a non-finite primary value")
        if result["available"]:
            if result["status"] != "Косвенный сигнал" or result["primaryUnit"] == "н/д":
                raise SystemExit(f"{result['probeCode']} has inconsistent available status")
            if result["primaryMetric"] not in result["measurements"]:
                raise SystemExit(f"{result['probeCode']} omitted its primary metric from measurements")
        elif result["status"] != "Недоступно" or result["primaryValue"] != 0:
            raise SystemExit(f"{result['probeCode']} has inconsistent unavailable status")
        print(f"{result['probeCode']}: {result['status']} — {result['primaryMetric']}={result['primaryValue']} {result['primaryUnit']}")
    print(f"PASS: validated {len(results)} native diagnostic results")

    disk_output = subprocess.run(
        [sys.argv[1], "--diagnostic", "DISK_026_DIRECT_RANDOM_4K"],
        check=True, capture_output=True, text=True
    ).stdout
    disk_result = json.loads(disk_output)
    if disk_result.get("probeCode") != "DISK_026_DIRECT_RANDOM_4K" or disk_result.get("schemaVersion") != 1:
        raise SystemExit("DISK_026_DIRECT_RANDOM_4K returned invalid identity or schema version")
    if disk_result.get("available"):
        if disk_result["primaryMetric"] not in disk_result.get("measurements", {}):
            raise SystemExit("DISK_026_DIRECT_RANDOM_4K omitted its primary metric from measurements")
        print(f"DISK_026_DIRECT_RANDOM_4K: {disk_result['status']} — "
              f"{disk_result['primaryMetric']}={disk_result['primaryValue']} {disk_result['primaryUnit']}")
    else:
        print(f"DISK_026_DIRECT_RANDOM_4K: {disk_result['status']} — {disk_result.get('details')}")

    for extra_code in ("NET_073_TCP_RETRANSMIT", "NET_075_DNS_LOOKUP", "NET_071_TCP_FLOW_AND_RTT"):
        extra_out = subprocess.run(
            [sys.argv[1], "--diagnostic", extra_code],
            check=True, capture_output=True, text=True
        ).stdout
        extra = json.loads(extra_out)
        if extra.get("probeCode") != extra_code or extra.get("schemaVersion") != 1:
            raise SystemExit(f"{extra_code} returned invalid identity or schema version")
        if extra.get("available"):
            if extra["primaryMetric"] not in extra.get("measurements", {}):
                raise SystemExit(f"{extra_code} omitted its primary metric from measurements")
            print(f"{extra_code}: {extra['status']} — "
                  f"{extra['primaryMetric']}={extra['primaryValue']} {extra['primaryUnit']}")
        else:
            print(f"{extra_code}: {extra['status']} — {extra.get('details')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
