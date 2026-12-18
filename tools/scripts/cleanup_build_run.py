#!/usr/bin/env python3
"""Remove disposable data from one completed build run, while retaining reports."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
BUILD_ROOT = (ROOT / "build").resolve()
DISPOSABLE_CHILDREN = ("ib", "snapshot")


def fail(message: str) -> int:
    print(f"cleanup-build-run: {message}", file=sys.stderr)
    return 2


def active_pid_files(run_dir: Path) -> list[tuple[Path, str]]:
    active: list[tuple[Path, str]] = []
    for pid_file in run_dir.rglob("*.pid"):
        try:
            raw_pid = pid_file.read_text(encoding="utf-8").strip()
            pid = int(raw_pid)
        except (OSError, ValueError):
            continue
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            continue
        except PermissionError:
            active.append((pid_file, f"{pid} (permission denied; treating as active)"))
        else:
            active.append((pid_file, str(pid)))
    return active


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Preview or remove only the ib/ and snapshot/ subdirectories of a "
            "completed build run. Reports are always retained."
        )
    )
    parser.add_argument("run_dir", help="run directory under build/")
    parser.add_argument(
        "--apply", action="store_true", help="perform cleanup (default: preview only)"
    )
    parser.add_argument(
        "--allow-failed",
        action="store_true",
        help="allow cleanup when reports/exitcode.txt is nonzero",
    )
    args = parser.parse_args()

    supplied = Path(args.run_dir)
    if not supplied.is_absolute():
        supplied = ROOT / supplied
    if supplied.is_symlink():
        return fail("refusing a symlink run directory")
    try:
        run_dir = supplied.resolve(strict=True)
    except OSError as exc:
        return fail(f"run directory does not exist: {exc}")
    try:
        run_dir.relative_to(BUILD_ROOT)
    except ValueError:
        return fail("run directory must be inside this repository's build/ directory")
    if run_dir == BUILD_ROOT or not run_dir.is_dir():
        return fail("expected a run directory below build/")

    reports = run_dir / "reports"
    exitcode_path = reports / "exitcode.txt"
    junit_path = reports / "junit.xml"
    if not exitcode_path.is_file() or not junit_path.is_file():
        return fail("keep the run: reports/exitcode.txt and reports/junit.xml are required")
    try:
        exit_code = int(exitcode_path.read_text(encoding="utf-8-sig").strip())
        junit_root = ET.parse(junit_path).getroot()
    except (OSError, ValueError, ET.ParseError) as exc:
        return fail(f"keep the run: result files are incomplete or invalid ({exc})")

    if exit_code != 0 and not args.allow_failed:
        return fail(
            f"keep the failed run (exitcode {exit_code}); use --allow-failed only "
            "after its database is no longer needed for diagnosis"
        )

    active = active_pid_files(run_dir)
    if active:
        details = ", ".join(f"{path.relative_to(run_dir)}: PID {pid}" for path, pid in active)
        return fail(f"a recorded process may still be active: {details}")

    targets: list[Path] = []
    for name in DISPOSABLE_CHILDREN:
        target = run_dir / name
        if target.is_symlink():
            return fail(f"refusing symlink target: {target.relative_to(ROOT)}")
        if target.exists():
            if not target.is_dir():
                return fail(f"expected a directory: {target.relative_to(ROOT)}")
            targets.append(target)

    mode = "remove" if args.apply else "would remove"
    print(
        f"Run exitcode={exit_code}; JUnit root={junit_root.tag}; "
        f"reports retained at {reports.relative_to(ROOT)}"
    )
    if not targets:
        print("No disposable ib/ or snapshot/ directories found.")
        return 0
    for target in targets:
        print(f"{mode}: {target.relative_to(ROOT)}")
    if args.apply:
        for target in targets:
            shutil.rmtree(target)
        print("Cleanup complete; reports and the run directory were retained.")
    else:
        print("Preview only. Add --apply after reviewing the paths.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
