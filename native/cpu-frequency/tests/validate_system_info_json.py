#!/usr/bin/env python3
"""Validate the GetSystemInfo JSON schema emitted by the native CLI."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from typing import Any


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def require_nullable_string(value: Any, field: str) -> None:
    require(value is None or isinstance(value, str), f"{field} must be a string or null")


def require_nullable_bool(value: Any, field: str) -> None:
    require(value is None or isinstance(value, bool), f"{field} must be a boolean or null")


def require_nullable_positive_integer(value: Any, field: str) -> None:
    require(
        value is None or (isinstance(value, int) and not isinstance(value, bool) and value > 0),
        f"{field} must be a positive integer or null",
    )


def require_nullable_positive_number(value: Any, field: str) -> None:
    require(
        value is None
        or (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and value > 0
        ),
        f"{field} must be a positive finite number or null",
    )


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: validate_system_info_json.py <cpu-frequency-cli>")

    output = subprocess.run(
        [sys.argv[1], "--system-info"], check=True, capture_output=True, text=True
    ).stdout
    try:
        result = json.loads(output)
    except json.JSONDecodeError as error:
        raise SystemExit(f"GetSystemInfo returned invalid JSON: {error}") from error

    require(isinstance(result, dict), "system info must be a JSON object")
    for field in (
        "schemaVersion",
        "componentVersion",
        "system",
        "cpu",
        "memory",
        "virtualization",
        "power",
        "storage",
        "security",
        "scope",
    ):
        require(field in result, f"system info is missing {field}")
    require(result["schemaVersion"] == 1, "unsupported system info schemaVersion")
    require(
        isinstance(result["componentVersion"], str) and bool(result["componentVersion"]),
        "componentVersion must be a non-empty string",
    )

    system = result["system"]
    cpu = result["cpu"]
    memory = result["memory"]
    virtualization = result["virtualization"]
    power = result["power"]
    storage = result["storage"]
    security = result["security"]
    for name, section in (
        ("system", system),
        ("cpu", cpu),
        ("memory", memory),
        ("virtualization", virtualization),
        ("power", power),
        ("storage", storage),
        ("security", security),
    ):
        require(isinstance(section, dict), f"{name} must be an object")

    for field in ("name", "version", "kernelVersion", "architecture", "machineModel", "boardModel", "biosVersion"):
        require(field in system, f"system is missing {field}")
        require_nullable_string(system[field], f"system.{field}")
    require(bool(system["name"]), "system.name must be available")
    require(bool(system["architecture"]), "system.architecture must be available")

    for field in ("vendor", "model"):
        require(field in cpu, f"cpu is missing {field}")
        require_nullable_string(cpu[field], f"cpu.{field}")
    for field in (
        "logicalProcessorsReportedByOS",
        "physicalCoresReportedByOS",
        "socketsReportedByOS",
        "numaNodesReportedByOS",
        "baseFrequencyMHz",
        "maxFrequencyMHz",
        "currentFrequencyMHz",
    ):
        require(field in cpu, f"cpu is missing {field}")
        require_nullable_positive_integer(cpu[field], f"cpu.{field}")
    for field in ("cgroupQuotaCores", "jobCpuRatePercent"):
        require(field in cpu, f"cpu is missing {field}")
        require_nullable_positive_number(cpu[field], f"cpu.{field}")

    for field in ("physicalTotalBytes", "physicalAvailableBytes", "processLimitBytes", "dimmCount", "dimmSpeedMTs"):
        require(field in memory, f"memory is missing {field}")
        require_nullable_positive_integer(memory[field], f"memory.{field}")
    for field in ("limitSource", "dimmType"):
        require(field in memory, f"memory is missing {field}")
        require_nullable_string(memory[field], f"memory.{field}")

    require("detected" in virtualization, "virtualization is missing detected")
    require_nullable_bool(virtualization["detected"], "virtualization.detected")
    require("hypervisor" in virtualization, "virtualization is missing hypervisor")
    require_nullable_string(virtualization["hypervisor"], "virtualization.hypervisor")

    for field in ("scheme", "cpuGovernor", "tunedProfile"):
        require(field in power, f"power is missing {field}")
        require_nullable_string(power[field], f"power.{field}")

    for field in ("path", "filesystem", "deviceModel", "mediaType"):
        require(field in storage, f"storage is missing {field}")
        require_nullable_string(storage[field], f"storage.{field}")
    require(
        storage["mediaType"] in (None, "NVMe", "SSD", "HDD"),
        f"storage.mediaType has unexpected value: {storage['mediaType']}",
    )
    for field in ("totalBytes", "availableBytes"):
        require(field in storage, f"storage is missing {field}")
        require_nullable_positive_integer(storage[field], f"storage.{field}")

    require("defenderRealtimeEnabled" in security, "security is missing defenderRealtimeEnabled")
    require_nullable_bool(security["defenderRealtimeEnabled"], "security.defenderRealtimeEnabled")

    require(isinstance(result["scope"], str) and bool(result["scope"]), "scope must be a non-empty string")
    require(len(output.strip()) <= 8192, f"system info JSON exceeds 8192 chars: {len(output.strip())}")

    print(
        "PASS: GetSystemInfo schema v{} — {} {}, {} logical processors, {} bytes".format(
            result["schemaVersion"],
            system["name"],
            system["architecture"],
            cpu["logicalProcessorsReportedByOS"],
            len(output.strip()),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
