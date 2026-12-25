#!/usr/bin/env python3
"""LPT-balanced YAxUnit shard generator & JUnit XML merger for fast parallel CI."""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _read_weights_from_junit(junit_path: Path) -> dict[str, float]:
    weights: dict[str, float] = {}
    if not junit_path or not junit_path.is_file():
        return weights
    try:
        tree = ET.parse(junit_path)
    except ET.ParseError:
        return weights
    for suite in tree.getroot().iter("testsuite"):
        mod = (suite.attrib.get("classname") or suite.attrib.get("name") or "").strip()
        if not mod:
            continue
        mod = mod.split(".")[-1]
        try:
            t = float(suite.attrib.get("time", "0") or "0")
        except ValueError:
            t = 0.0
        if t <= 0:
            t = sum(
                float(tc.attrib.get("time", "0") or "0")
                for tc in suite.findall("testcase")
            )
        weights[mod] = max(weights.get(mod, 0.0), max(t, 0.05))
    return weights


def _load_weights(weights_json: Path | None, junit_path: Path | None) -> dict[str, float]:
    weights: dict[str, float] = {}
    if weights_json and weights_json.is_file():
        try:
            raw = json.loads(weights_json.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    weights[str(k)] = max(float(v), 0.05)
        except Exception:
            pass
    if junit_path and junit_path.is_file():
        for k, v in _read_weights_from_junit(junit_path).items():
            weights[k] = v
    return weights


def cmd_plan(args: argparse.Namespace) -> int:
    cfg_path = Path(args.config)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    modules = list(cfg.get("filter", {}).get("modules", []))
    if not modules:
        raise SystemExit(f"No filter.modules found in {cfg_path}")

    # Deduplicate preserving order while verifying uniqueness
    seen: set[str] = set()
    uniq_modules: list[str] = []
    for m in modules:
        if m not in seen:
            seen.add(m)
            uniq_modules.append(m)

    weights = _load_weights(
        Path(args.weights_json) if args.weights_json else None,
        Path(args.junit_baseline) if args.junit_baseline else None,
    )

    k = max(1, min(int(args.shards), len(uniq_modules)))
    # LPT (Longest Processing Time first) bin packing
    items = sorted(
        uniq_modules,
        key=lambda m: (-weights.get(m, 0.1), m),
    )
    shard_mods: list[list[str]] = [[] for _ in range(k)]
    shard_load: list[float] = [0.0 for _ in range(k)]

    for m in items:
        idx = min(range(k), key=lambda i: (shard_load[i], len(shard_mods[i]), i))
        shard_mods[idx].append(m)
        shard_load[idx] += weights.get(m, 0.1)

    # Sanity check: exact partition
    union = [m for sm in shard_mods for m in sm]
    if len(union) != len(uniq_modules) or set(union) != set(uniq_modules):
        raise SystemExit("Shard partition mismatch!")

    manifest = []
    for i in range(k):
        n = i + 1
        shard_cfg = json.loads(json.dumps(cfg))
        shard_cfg["filter"]["modules"] = shard_mods[i]
        junit_file = out_dir / f"junit-shard-{n}.xml"
        exit_file = out_dir / f"yaxunit-exit-shard-{n}.txt"
        log_file = out_dir / f"yaxunit-shard-{n}.log"
        cfg_file = out_dir / f"yaxunit-shard-{n}.json"

        shard_cfg["reportPath"] = str(junit_file)
        shard_cfg["exitCode"] = str(exit_file)
        shard_cfg.setdefault("logging", {})
        shard_cfg["logging"]["file"] = str(log_file)
        if args.log_level:
            shard_cfg["logging"]["level"] = args.log_level

        cfg_file.write_text(json.dumps(shard_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest.append(
            {
                "index": n,
                "config": str(cfg_file),
                "junit": str(junit_file),
                "exitFile": str(exit_file),
                "log": str(log_file),
                "moduleCount": len(shard_mods[i]),
                "estimatedSeconds": round(shard_load[i], 2),
                "topModules": shard_mods[i][:3],
            }
        )
        print(
            f"Shard {n}/{k}: {len(shard_mods[i]):2d} modules, "
            f"est={shard_load[i]:5.2f}s, top={shard_mods[i][:2]}"
        )

    manifest_path = out_dir / "yaxunit-shards-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    in_dir = Path(args.in_dir)
    out_junit = Path(args.out_junit)
    out_log = Path(args.out_log) if args.out_log else None
    out_weights = Path(args.out_weights) if args.out_weights else None

    xml_files = sorted(in_dir.glob("junit-shard-*.xml"))
    if not xml_files:
        raise SystemExit(f"No junit-shard-*.xml files found in {in_dir}")

    merged_root = ET.Element("testsuites")
    total_tests = 0
    total_failures = 0
    total_errors = 0
    total_skipped = 0
    suite_id = 0
    weights_out: dict[str, float] = {}
    max_suite_span = 0.0

    for xf in xml_files:
        tree = ET.parse(xf)
        root = tree.getroot()
        suites = list(root.findall("testsuite")) if root.tag == "testsuites" else [root]
        shard_time = 0.0
        for s in suites:
            s.attrib["id"] = str(suite_id)
            suite_id += 1
            merged_root.append(s)
            total_tests += int(s.attrib.get("tests", "0") or "0")
            total_failures += int(s.attrib.get("failures", "0") or "0")
            total_errors += int(s.attrib.get("errors", "0") or "0")
            total_skipped += int(s.attrib.get("skipped", "0") or "0")
            try:
                st = float(s.attrib.get("time", "0") or "0")
            except ValueError:
                st = 0.0
            shard_time += st
            mod_name = (s.attrib.get("classname") or s.attrib.get("name") or "").split(".")[-1]
            if mod_name:
                weights_out[mod_name] = round(max(st, 0.05), 3)
        max_suite_span = max(max_suite_span, shard_time)

    merged_root.attrib["tests"] = str(total_tests)
    merged_root.attrib["failures"] = str(total_failures)
    merged_root.attrib["errors"] = str(total_errors)
    merged_root.attrib["skipped"] = str(total_skipped)
    merged_root.attrib["time"] = f"{max_suite_span:.3f}"

    out_junit.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(merged_root).write(out_junit, encoding="utf-8", xml_declaration=True)
    print(
        f"Merged {len(xml_files)} shard XMLs -> {out_junit}: "
        f"suites={suite_id}, tests={total_tests}, failures={total_failures}, "
        f"errors={total_errors}, skipped={total_skipped}, max_shard_time={max_suite_span:.2f}s"
    )

    if out_log:
        log_files = sorted(in_dir.glob("yaxunit-shard-*.log"))
        parts = []
        for lf in log_files:
            parts.append(f"===== {lf.name} =====\n")
            parts.append(lf.read_text(encoding="utf-8", errors="replace"))
            parts.append("\n")
        out_log.write_text("".join(parts), encoding="utf-8")

    if out_weights and total_failures == 0 and total_errors == 0 and weights_out:
        out_weights.parent.mkdir(parents=True, exist_ok=True)
        out_weights.write_text(
            json.dumps(weights_out, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="YAxUnit shard planner & JUnit merger")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("plan", help="Split yaxunit.json into LPT-balanced shards")
    sp.add_argument("--config", required=True)
    sp.add_argument("--out-dir", required=True)
    sp.add_argument("--shards", type=int, default=4)
    sp.add_argument("--weights-json", default="")
    sp.add_argument("--junit-baseline", default="")
    sp.add_argument("--log-level", default="")
    sp.set_defaults(func=cmd_plan)

    sm = sub.add_parser("merge", help="Merge junit-shard-*.xml and logs")
    sm.add_argument("--in-dir", required=True)
    sm.add_argument("--out-junit", required=True)
    sm.add_argument("--out-log", default="")
    sm.add_argument("--out-weights", default="")
    sm.set_defaults(func=cmd_merge)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
