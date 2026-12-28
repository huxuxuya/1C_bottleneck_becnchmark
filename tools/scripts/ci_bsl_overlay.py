#!/usr/bin/env python3
"""Pure-BSL diff detector and EDT -> 1C XML path mapper for fast CI overlay (#240).

Used to skip full EDT export when a PR modifies only existing .bsl modules:
1. `plan` inspects changed files and maps EDT paths to 1C XML dump paths,
   verifying every source file and baseline XML target exists.
2. `apply` copies only the mapped .bsl files into the target XML overlay dir
   for `ibcmd infobase config import files`.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys
from typing import Any

OBJECT_MODULES = {
    "Module.bsl",
    "ObjectModule.bsl",
    "ManagerModule.bsl",
    "RecordSetModule.bsl",
    "CommandModule.bsl",
}
CONFIG_MODULES = {
    "ManagedApplicationModule.bsl",
    "SessionModule.bsl",
    "OrdinaryApplicationModule.bsl",
    "ExternalConnectionModule.bsl",
    "CommandModule.bsl",
}


def map_edt_bsl_to_xml(rel_path: str) -> tuple[str, str] | None:
    """Map an EDT repo-relative .bsl path to (project_kind, xml_rel_path).

    project_kind is 'cf' (benchmark) or 'cfe' (BenchmarkTests).
    Returns None if the path cannot be safely mapped.
    """
    norm = rel_path.replace("\\", "/").lstrip("./")
    parts = norm.split("/")
    if len(parts) < 5 or parts[0] != "edt" or parts[2] != "src":
        return None
    if parts[1] == "benchmark":
        kind = "cf"
    elif parts[1] == "BenchmarkTests":
        kind = "cfe"
    else:
        return None

    sub = parts[3:]
    # edt/<proj>/src/Configuration/<ConfigModule>.bsl -> Ext/<ConfigModule>.bsl
    if len(sub) == 2 and sub[0] == "Configuration" and sub[1] in CONFIG_MODULES:
        return kind, f"Ext/{sub[1]}"
    # edt/<proj>/src/<Collection>/<Obj>/<Module>.bsl -> <Collection>/<Obj>/Ext/<Module>.bsl
    if len(sub) == 3 and sub[2] in OBJECT_MODULES:
        return kind, f"{sub[0]}/{sub[1]}/Ext/{sub[2]}"
    # edt/<proj>/src/<Collection>/<Obj>/Forms/<Form>/Module.bsl -> <Collection>/<Obj>/Forms/<Form>/Ext/Form/Module.bsl
    if len(sub) == 5 and sub[2] == "Forms" and sub[4] == "Module.bsl":
        return kind, f"{sub[0]}/{sub[1]}/Forms/{sub[3]}/Ext/Form/Module.bsl"
    # edt/<proj>/src/<Collection>/<Obj>/Commands/<Cmd>/CommandModule.bsl -> .../Ext/CommandModule.bsl
    if len(sub) == 5 and sub[2] == "Commands" and sub[4] == "CommandModule.bsl":
        return kind, f"{sub[0]}/{sub[1]}/Commands/{sub[3]}/Ext/CommandModule.bsl"
    return None


def plan_overlay(
    repo_root: Path,
    changed_files: list[str],
    base_cf_xml: Path,
    base_cfe_xml: Path,
) -> dict[str, Any]:
    edt_changes = [
        c.replace("\\", "/").lstrip("./")
        for c in changed_files
        if c.strip() and c.replace("\\", "/").lstrip("./").startswith("edt/")
    ]
    if not edt_changes:
        return {"eligible": False, "reason": "no-edt-changes", "cf_files": [], "cfe_files": []}

    cf_files: list[dict[str, str]] = []
    cfe_files: list[dict[str, str]] = []
    for rel in edt_changes:
        if not rel.lower().endswith(".bsl"):
            return {"eligible": False, "reason": f"non-bsl-change:{rel}", "cf_files": [], "cfe_files": []}
        src = repo_root / rel
        if not src.is_file():
            return {"eligible": False, "reason": f"missing-or-deleted:{rel}", "cf_files": [], "cfe_files": []}
        mapped = map_edt_bsl_to_xml(rel)
        if mapped is None:
            return {"eligible": False, "reason": f"unmapped-path:{rel}", "cf_files": [], "cfe_files": []}
        kind, xml_rel = mapped
        base_dir = base_cf_xml if kind == "cf" else base_cfe_xml
        target = base_dir / xml_rel
        if not target.is_file():
            return {"eligible": False, "reason": f"missing-baseline-xml:{kind}:{xml_rel}", "cf_files": [], "cfe_files": []}
        entry = {"src": rel, "xml_rel": xml_rel}
        if kind == "cf":
            cf_files.append(entry)
        else:
            cfe_files.append(entry)

    return {
        "eligible": True,
        "reason": "ok",
        "cf_files": cf_files,
        "cfe_files": cfe_files,
    }


def apply_overlay(
    repo_root: Path,
    manifest: dict[str, Any],
    cf_xml_dst: Path | None,
    cfe_xml_dst: Path | None,
) -> dict[str, int]:
    if not manifest.get("eligible"):
        raise ValueError(f"Overlay manifest is not eligible: {manifest.get('reason')}")
    copied_cf = 0
    copied_cfe = 0
    for item in manifest.get("cf_files", []):
        if cf_xml_dst is None:
            raise ValueError("cf_xml_dst is required when cf_files is non-empty")
        dst = cf_xml_dst / item["xml_rel"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo_root / item["src"], dst)
        copied_cf += 1
    for item in manifest.get("cfe_files", []):
        if cfe_xml_dst is None:
            raise ValueError("cfe_xml_dst is required when cfe_files is non-empty")
        dst = cfe_xml_dst / item["xml_rel"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo_root / item["src"], dst)
        copied_cfe += 1
    return {"copied_cf": copied_cf, "copied_cfe": copied_cfe}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="BSL-overlay planner/applier for ibcmd import files (#240)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_plan = sub.add_parser("plan")
    p_plan.add_argument("--repo", required=True)
    p_plan.add_argument("--changed-files", required=True)
    p_plan.add_argument("--base-cf-xml", required=True)
    p_plan.add_argument("--base-cfe-xml", required=True)
    p_plan.add_argument("--out", default="")

    p_apply = sub.add_parser("apply")
    p_apply.add_argument("--repo", required=True)
    p_apply.add_argument("--manifest", required=True)
    p_apply.add_argument("--cf-xml-dst", default="")
    p_apply.add_argument("--cfe-xml-dst", default="")

    args = ap.parse_args(argv)
    if args.cmd == "plan":
        changed = [
            line.strip()
            for line in Path(args.changed_files).read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
        ]
        result = plan_overlay(
            Path(args.repo),
            changed,
            Path(args.base_cf_xml),
            Path(args.base_cfe_xml),
        )
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8-sig"))
    counts = apply_overlay(
        Path(args.repo),
        manifest,
        Path(args.cf_xml_dst) if args.cf_xml_dst else None,
        Path(args.cfe_xml_dst) if args.cfe_xml_dst else None,
    )
    print(json.dumps(counts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
