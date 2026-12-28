#!/usr/bin/env python3
"""Convert BSL Language Server bsl-json.json report to SARIF 2.1.0 (#260)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

LEVEL_MAP = {
    "Error": "error",
    "Warning": "warning",
    "Information": "note",
    "Hint": "note",
}


def to_repo_relative(raw_path: str, repo_root: Path | None = None) -> str:
    norm = raw_path.replace("\\", "/")
    if repo_root is not None:
        root_norm = str(repo_root.resolve()).replace("\\", "/").rstrip("/") + "/"
        if norm.lower().startswith(root_norm.lower()):
            return norm[len(root_norm):]
    idx = norm.find("edt/")
    if idx >= 0:
        return norm[idx:]
    return norm.lstrip("/")


def convert_bsl_json_to_sarif(data: dict[str, Any], repo_root: Path | None = None) -> dict[str, Any]:
    rules: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []

    for fi in data.get("fileinfos", []):
        rel_path = to_repo_relative(str(fi.get("path", "")), repo_root)
        for diag in fi.get("diagnostics", []):
            code = str(diag.get("code", "BSL"))
            sev = str(diag.get("severity", "Information"))
            level = LEVEL_MAP.get(sev, "note")
            msg = str(diag.get("message", ""))
            rng = diag.get("range", {})
            start = rng.get("start", {})
            end = rng.get("end", {})
            start_line = max(1, int(start.get("line", 0)) + 1)
            start_col = max(1, int(start.get("character", 0)) + 1)
            end_line = max(start_line, int(end.get("line", start_line - 1)) + 1)
            end_col = max(1, int(end.get("character", start_col - 1)) + 1)

            if code not in rules:
                rules[code] = {
                    "id": code,
                    "name": code,
                    "shortDescription": {"text": f"BSL Language Server rule {code}"},
                    "defaultConfiguration": {"level": level},
                }

            results.append(
                {
                    "ruleId": code,
                    "level": level,
                    "message": {"text": msg},
                    "locations": [
                        {
                            "physicalLocation": {
                                "artifactLocation": {"uri": rel_path},
                                "region": {
                                    "startLine": start_line,
                                    "startColumn": start_col,
                                    "endLine": end_line,
                                    "endColumn": end_col,
                                },
                            }
                        }
                    ],
                }
            )

    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "BSL Language Server",
                        "informationUri": "https://1c-syntax.github.io/bsl-language-server/",
                        "rules": list(rules.values()),
                    }
                },
                "results": results,
            }
        ],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-json", required=True)
    ap.add_argument("--out-sarif", required=True)
    ap.add_argument("--repo-root", default=".")
    args = ap.parse_args(argv)

    data = json.loads(Path(args.in_json).read_text(encoding="utf-8-sig"))
    sarif = convert_bsl_json_to_sarif(data, Path(args.repo_root))
    out = Path(args.out_sarif)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(sarif, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote SARIF with {len(sarif['runs'][0]['results'])} result(s) -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
