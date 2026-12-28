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
PR_SQUASH_RE = re.compile(r"\(#(\d+)\)\s*$")
PR_MERGE_RE = re.compile(r"^Merge pull request #(\d+)\b")
BUMP_PRIORITY = {"patch": 0, "minor": 1, "major": 2}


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


def detect_bump_from_messages(messages: list[str]) -> str:
    """Choose the highest semver bump level across multiple commit messages."""
    best = "patch"
    for message in messages:
        if not message.strip():
            continue
        candidate = detect_bump(message)
        if BUMP_PRIORITY[candidate] > BUMP_PRIORITY[best]:
            best = candidate
            if best == "major":
                return best
    return best


def count_merged_prs(subjects: list[str]) -> int:
    """Count distinct merged PRs from commit subject lines."""
    pr_numbers: set[str] = set()
    for subject in subjects:
        line = subject.strip()
        if not line or "[skip ci]" in line or line.startswith("chore(release):"):
            continue
        match = PR_SQUASH_RE.search(line) or PR_MERGE_RE.match(line)
        if match:
            pr_numbers.add(match.group(1))
    return len(pr_numbers)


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


def get_commit_messages_in_range(rev_range: str) -> list[str]:
    out = subprocess.check_output(
        ["git", "log", rev_range, "--pretty=%B%x00"],
        text=True,
        encoding="utf-8",
    )
    return [msg.strip() for msg in out.split("\x00") if msg.strip()]


def get_commit_subjects_in_range(rev_range: str) -> list[str]:
    out = subprocess.check_output(
        ["git", "log", rev_range, "--pretty=%s"],
        text=True,
        encoding="utf-8",
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mdo", type=pathlib.Path, default=DEFAULT_MDO, help="Path to Configuration.mdo")
    parser.add_argument("--get", action="store_true", help="Print current version and exit")
    parser.add_argument(
        "--bump",
        choices=("patch", "minor", "major", "auto"),
        help="Bump level (auto detects from commit message or --range)",
    )
    parser.add_argument("--message", help="Commit message for --bump auto (defaults to git log -1)")
    parser.add_argument(
        "--range",
        dest="rev_range",
        help="Git revision range (e.g. v0.21.3..HEAD) for --bump auto or --count-prs",
    )
    parser.add_argument(
        "--count-prs",
        action="store_true",
        help="Print number of distinct merged PRs in --range (or HEAD if omitted) and exit",
    )
    parser.add_argument("--write", action="store_true", help="Write updated version back to Configuration.mdo")
    parser.add_argument("--json", action="store_true", help="Output result as JSON")
    args = parser.parse_args(argv)

    if args.count_prs:
        rev_range = args.rev_range or "HEAD"
        try:
            subjects = get_commit_subjects_in_range(rev_range)
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        count = count_merged_prs(subjects)
        if args.json:
            print(json.dumps({"range": rev_range, "prs": count}))
        else:
            print(count)
        return 0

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
        if args.rev_range:
            try:
                messages = get_commit_messages_in_range(args.rev_range)
            except (OSError, subprocess.CalledProcessError) as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            level = detect_bump_from_messages(messages)
        else:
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
