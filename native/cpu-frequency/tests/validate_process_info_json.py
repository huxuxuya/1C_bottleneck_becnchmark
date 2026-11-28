#!/usr/bin/env python3
"""Validate the versioned GetProcessInfo JSON emitted by process_info_json.cpp."""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
from typing import Any


FIELDS = (
    "processId",
    "nodeName",
    "startTimeUtc",
    "uptimeMs",
    "residentSetBytes",
    "privateBytes",
    "privateFootprintBytes",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def nullable_integer(value: Any, field: str, *, positive: bool = False) -> None:
    require(
        value is None
        or (
            isinstance(value, int)
            and not isinstance(value, bool)
            and (value > 0 if positive else value >= 0)
        ),
        f"{field} must be an integer or null",
    )


def validate(result: Any, mode: str) -> None:
    require(isinstance(result, dict), f"{mode}: process info must be an object")
    for field in ("schemaVersion", "componentVersion", "scope", *FIELDS, "unavailable"):
        require(field in result, f"{mode}: process info is missing {field}")
    require(result["schemaVersion"] == 1, f"{mode}: unsupported schemaVersion")
    require(result["componentVersion"] == "test-native", f"{mode}: componentVersion did not pass through")
    require(result["scope"] == "currentProcess", f"{mode}: scope must identify the current process")

    nullable_integer(result["processId"], f"{mode}.processId", positive=True)
    require(
        result["nodeName"] is None
        or (isinstance(result["nodeName"], str) and bool(result["nodeName"])),
        f"{mode}: nodeName must be a non-empty string or null",
    )
    start_time = result["startTimeUtc"]
    require(start_time is None or isinstance(start_time, str), f"{mode}: startTimeUtc must be a string or null")
    if start_time is not None:
        require(
            re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z", start_time) is not None,
            f"{mode}: startTimeUtc must be UTC ISO-8601 with millisecond precision",
        )
        dt.datetime.fromisoformat(start_time[:-1] + "+00:00")

    for field in ("uptimeMs", "residentSetBytes", "privateBytes", "privateFootprintBytes"):
        nullable_integer(result[field], f"{mode}.{field}")

    unavailable = result["unavailable"]
    require(isinstance(unavailable, dict), f"{mode}: unavailable must be an object")
    require(set(unavailable).issubset(FIELDS), f"{mode}: unavailable contains an unknown field")
    for field in FIELDS:
        value = result[field]
        if value is None:
            require(field in unavailable, f"{mode}: null {field} must have an unavailable reason")
            require(
                isinstance(unavailable[field], str) and bool(unavailable[field]),
                f"{mode}: unavailable.{field} must be a non-empty reason",
            )
        else:
            require(field not in unavailable, f"{mode}: available {field} must not have an unavailable reason")


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: validate_process_info_json.py <process-info-json-test>")

    raw = subprocess.run([sys.argv[1]], check=True, capture_output=True, text=True).stdout
    lines = raw.splitlines()
    require(len(lines) == 2, "expected identity-only and memory-enabled process snapshots")
    try:
        identity = json.loads(lines[0])
        memory = json.loads(lines[1])
    except json.JSONDecodeError as error:
        raise SystemExit(f"GetProcessInfo returned invalid JSON: {error}") from error

    validate(identity, "identity-only")
    validate(memory, "memory-enabled")
    require(identity["processId"] == memory["processId"], "snapshots must identify the same process")
    require(identity["nodeName"] == memory["nodeName"], "snapshots must identify the same node")
    for field in ("residentSetBytes", "privateBytes", "privateFootprintBytes"):
        require(identity[field] is None, f"identity-only mode must not collect {field}")
        require(
            identity["unavailable"].get(field) == "Memory collection was not requested.",
            f"identity-only mode must explain why {field} is null",
        )
        if memory[field] is None:
            require(
                memory["unavailable"].get(field) != "Memory collection was not requested.",
                f"memory-enabled mode must attempt to read {field}",
            )

    print(
        "PASS: GetProcessInfo schema v1 in both modes — PID {}, node {}, RSS {} bytes".format(
            memory["processId"], memory["nodeName"], memory["residentSetBytes"]
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
