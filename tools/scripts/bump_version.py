#!/usr/bin/env python3
"""Read and bump the 1C configuration version in Configuration.mdo."""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys

DEFAULT_MDO = pathlib.Path("edt/benchmark/src/Configuration/Configuration.mdo")
VERSION_TAG_RE = re.compile(r"(<version>\s*)(\d+\.\d+\.\d+)(\s*</version>)")
CONVENTIONAL_HEADER_RE = re.compile(r"^(?P<type>[a-zA-Z]+)(?:\([^)]*\))?(?P<bang>!)?:\s")


def detect_bump(message: str) -> str:
    """Choose semver bump level from a commit message."""
    lines = message.strip().splitlines()
    if not lines:
        return "patch"
    header = lines[0].strip()
    if "BREAKING CHANGE" in message or "BREAKING-CHANGE" in message:
        return "major"
    match = CONVENTIONAL_HEADER_RE.match(header)
    if match:
        if match.group("bang"):
            return "major"
        if match.group("type").lower() == "feat":
            return "minor"
    return "patch"


def compute_next_version(current: str, bump: str) -> str:
    """Increment a X.Y.Z version string."""
    parts = current.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise ValueError(f"Unsupported version format: {current!r} (expected X.Y.Z)")
    major, minor, patch = (int(p) for p in parts)
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    if bump == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"Unknown bump level: {bump!r}")


def read_version(mdo_path: pathlib.Path) -> str:
    text = mdo_path.read_text(encoding="utf-8")
    match = VERSION_TAG_RE.search(text)
    if not match:
        raise ValueError(f"No <version>X.Y.Z</version> tag found in {mdo_path}")
    return match.group(2)


def write_version(mdo_path: pathlib.Path, new_version: str) -> str:
    text = mdo_path.read_text(encoding="utf-8")
    match = VERSION_TAG_RE.search(text)
    if not match:
        raise ValueError(f"No <version>X.Y.Z</version> tag found in {mdo_path}")
    old_version = match.group(2)
    updated = VERSION_TAG_RE.sub(rf"\g<1>{new_version}\g<3>", text, count=1)
    mdo_path.write_text(updated, encoding="utf-8")
    return old_version


def get_head_commit_message() -> str:
    return subprocess.check_output(
        ["git", "log", "-1", "--pretty=%B"],
        text=True,
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mdo", type=pathlib.Path, default=DEFAULT_MDO, help="Path to Configuration.mdo")
    parser.add_argument("--get", action="store_true", help="Print current version and exit")
    parser.add_argument(
        "--bump",
        choices=("patch", "minor", "major", "auto"),
        help="Bump level (auto detects from commit message)",
    )
    parser.add_argument("--message", help="Commit message for --bump auto (defaults to git log -1)")
    parser.add_argument("--write", action="store_true", help="Write updated version back to Configuration.mdo")
    parser.add_argument("--json", action="store_true", help="Output result as JSON")
    args = parser.parse_args(argv)

    try:
        current = read_version(args.mdo)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.get or not args.bump:
        if args.json:
            print(json.dumps({"version": current}))
        else:
            print(current)
        return 0

    level = args.bump
    if level == "auto":
        message = args.message if args.message is not None else get_head_commit_message()
        level = detect_bump(message)

    try:
        next_version = compute_next_version(current, level)
        if args.write:
            write_version(args.mdo, next_version)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps({"old": current, "new": next_version, "bump": level, "written": bool(args.write)}))
    else:
        print(next_version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
