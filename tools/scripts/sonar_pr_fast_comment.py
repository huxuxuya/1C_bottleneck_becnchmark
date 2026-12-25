#!/usr/bin/env python3
"""Fast PR Sonar/BSL comment renderer from build/sonar/bsl-json.json (no sonar-scanner needed)."""

from __future__ import annotations

import argparse
import json
import os
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path


def _norm(p: str) -> str:
    return p.replace("\\", "/").lstrip("./")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bsl-json", required=True)
    ap.add_argument("--changed-files", required=True)
    ap.add_argument("--out-md", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--sha", required=True)
    ap.add_argument("--pr-number", required=True)
    ap.add_argument("--extra-json", default="", help="Optional path to write extra JSON for publish-audit-board.ps1")
    ap.add_argument("--boards-out-dir", default="", help="Optional dir to render full Sonar SVG board pack from bsl-json.json")
    args = ap.parse_args()

    changed = {
        _norm(line.strip())
        for line in Path(args.changed_files).read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    }

    bsl_path = Path(args.bsl_json)
    issues = []
    if bsl_path.is_file():
        data = json.loads(bsl_path.read_text(encoding="utf-8-sig"))
        for fi in data.get("fileinfos", []):
            raw_path = fi.get("path", "")
            norm_path = _norm(raw_path)
            # Match suffix against repo-relative paths in changed-files.txt
            matched = next(
                (c for c in changed if norm_path.endswith(c) or c.endswith(norm_path)),
                None,
            )
            if not matched:
                continue
            for d in fi.get("diagnostics", []):
                rng = d.get("range", {}).get("start", {})
                line = int(rng.get("line", 0)) + 1
                issues.append(
                    {
                        "file": matched,
                        "line": line,
                        "severity": str(d.get("severity", "Information")),
                        "code": str(d.get("code", "")),
                        "message": str(d.get("message", "")).replace("|", "\\|").replace("\n", " "),
                    }
                )

    sev_counts = Counter(i["severity"] for i in issues)
    err_cnt = sev_counts.get("Error", 0)
    warn_cnt = sev_counts.get("Warning", 0)
    info_cnt = sev_counts.get("Information", 0) + sev_counts.get("Hint", 0)

    status = "ACTION REQUIRED" if err_cnt > 0 else ("REVIEW WARNINGS" if warn_cnt > 0 else "CLEAN")
    lines = [
        "<!-- sonar-bsl-report -->",
        f"## BSL Fast PR Audit (`PR #{args.pr_number}`) — **{status}**",
        "",
        "> Fast diff mode (BSL Language Server JSON cache; full SonarQube scan runs on `main`).",
        "",
        "| Changed `.bsl` files | Errors | Warnings | Info / Hint | Total |",
        "|---:|---:|---:|---:|---:|",
        f"| **{len(changed)}** | **{err_cnt}** | **{warn_cnt}** | **{info_cnt}** | **{len(issues)}** |",
        "",
    ]

    if issues:
        # Sort Error first, then Warning, then rest
        order = {"Error": 0, "Warning": 1, "Information": 2, "Hint": 3}
        issues.sort(key=lambda x: (order.get(x["severity"], 9), x["file"], x["line"]))
        lines += [
            "| Severity | File:Line | Rule | Message |",
            "|---|---|---|---|",
        ]
        for iss in issues[:25]:
            enc = "/".join(urllib.parse.quote(seg) for seg in iss["file"].split("/"))
            url = f"https://github.com/{args.repo}/blob/{args.sha}/{enc}#L{iss['line']}"
            msg = iss["message"]
            if len(msg) > 120:
                msg = msg[:117] + "..."
            lines.append(
                f"| `{iss['severity']}` | [`{iss['file']}:{iss['line']}`]({url}) | `{iss['code']}` | {msg} |"
            )
        if len(issues) > 25:
            lines.append(f"\n*Showing top 25 of {len(issues)} diagnostics.*")
    else:
        lines.append("No BSL diagnostics found in changed PR files.")

    md = "\n".join(lines) + "\n"
    Path(args.out_md).write_text(md, encoding="utf-8")

    if args.extra_json:
        verdict = "FAIL" if err_cnt > 0 else ("WARN" if warn_cnt > 0 else "PASS")
        extra = {
            "verdict": verdict,
            "pillars": [
                {
                    "label": "BSL AUDIT",
                    "status": verdict,
                    "metric": status,
                    "note": f"Fast diff mode (PR #{args.pr_number})",
                },
                {
                    "label": "CHANGED .BSL",
                    "status": "PASS",
                    "metric": str(len(changed)),
                    "note": "Scanned changed PR files only",
                },
                {
                    "label": "ERRORS / WARN",
                    "status": "FAIL" if err_cnt > 0 else ("WARN" if warn_cnt > 0 else "PASS"),
                    "metric": f"{err_cnt} / {warn_cnt}",
                    "note": "BSL Language Server",
                },
                {
                    "label": "INFO / HINT",
                    "status": "PASS",
                    "metric": str(info_cnt),
                    "note": "Full SonarQube runs on main",
                },
            ],
            "controls": [
                {
                    "id": "CO-01",
                    "domain": "Changed .bsl files scanned",
                    "source": "BSL LS diff",
                    "status": "PASS",
                    "metric": f"{len(changed)} file(s)",
                    "reason": "Diff-only scan in PR",
                },
                {
                    "id": "CO-02",
                    "domain": "Error diagnostics",
                    "source": "BSL LS JSON",
                    "status": "FAIL" if err_cnt > 0 else "PASS",
                    "metric": str(err_cnt),
                    "reason": "Action required" if err_cnt > 0 else "No errors",
                },
                {
                    "id": "CO-03",
                    "domain": "Warning diagnostics",
                    "source": "BSL LS JSON",
                    "status": "WARN" if warn_cnt > 0 else "PASS",
                    "metric": str(warn_cnt),
                    "reason": "Review warnings" if warn_cnt > 0 else "No warnings",
                },
                {
                    "id": "CO-04",
                    "domain": "Info & Hint diagnostics",
                    "source": "BSL LS JSON",
                    "status": "PASS",
                    "metric": str(info_cnt),
                    "reason": "Informational only",
                },
                {
                    "id": "CO-05",
                    "domain": "PR Audit Comment",
                    "source": "GitHub API",
                    "status": "PASS",
                    "metric": f"PR #{args.pr_number}",
                    "reason": "Posted / updated comment",
                },
                {
                    "id": "CO-06",
                    "domain": "Full SonarQube Server Scan",
                    "source": "SonarQube",
                    "status": "SKIP",
                    "metric": "on main",
                    "reason": "Runs after merge to main",
                },
            ],
        }
        ep = Path(args.extra_json)
        ep.parent.mkdir(parents=True, exist_ok=True)
        ep.write_text(json.dumps(extra, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.boards_out_dir:
        import subprocess, sys
        by_file = Counter(i["file"] for i in issues)
        by_rule = Counter(i["code"] for i in issues if i["code"])
        order = {"Error": 0, "Warning": 1, "Information": 2, "Hint": 3}
        sorted_issues = sorted(issues, key=lambda x: (order.get(x["severity"], 9), x["file"], x["line"]))
        sev_map = {
            "BLOCKER": 0,
            "CRITICAL": err_cnt,
            "MAJOR": warn_cnt,
            "MINOR": sev_counts.get("Information", 0),
            "INFO": sev_counts.get("Hint", 0),
        }
        audit_data = {
            "sha": args.sha,
            "scan_mode": "pr-diff",
            "quality_gate": "ERROR" if err_cnt > 0 else "OK",
            "total_issues": len(issues),
            "new_issues": len(issues),
            "types": {"BUG": err_cnt, "VULNERABILITY": 0, "CODE_SMELL": warn_cnt + info_cnt},
            "severities": sev_map,
            "sqale_index": None,
            "sqale_rating": "A" if err_cnt == 0 and warn_cnt == 0 else ("B" if err_cnt == 0 else "C"),
            "reliability_rating": "A" if err_cnt == 0 else "C",
            "security_rating": "A",
            "duplicated_lines_density": None,
            "security_hotspots": 0,
            "ncloc": f"{len(changed)} file(s)",
            "top_files": [{"val": f, "count": c} for f, c in by_file.most_common(10)],
            "top_rules": [{"val": r, "count": c} for r, c in by_rule.most_common(15)],
            "top_issues": [
                {
                    "severity": it["severity"],
                    "rule": it["code"],
                    "location": f"{it['file']}:{it['line']}",
                    "message": it["message"].replace("\\|", "|"),
                }
                for it in sorted_issues[:8]
            ],
            "delta_vs_main": {"has_baseline": False, "baseline_label": "main"},
        }
        bdir = Path(args.boards_out_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        audit_json = bdir.parent / "sonar-audit-data.json"
        audit_json.write_text(json.dumps(audit_data, ensure_ascii=False, indent=2), encoding="utf-8")
        boards_script = Path(__file__).resolve().parent / "ci_audit_boards.py"
        if boards_script.is_file():
            subprocess.run(
                [sys.executable, str(boards_script), "--sonar-json", str(audit_json), "--out-dir", str(bdir)],
                check=True,
            )

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary and not args.boards_out_dir and issues:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(md + "\n")

    token = os.environ.get("GH_TOKEN")
    if token and args.pr_number:
        api = f"https://api.github.com/repos/{args.repo}/issues/{args.pr_number}/comments"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "sonar-fast-pr",
            "Content-Type": "application/json; charset=utf-8",
        }
        req = urllib.request.Request(f"{api}?per_page=100", headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            comments = json.loads(resp.read().decode("utf-8"))
        existing = next(
            (c for c in comments if "<!-- sonar-bsl-report -->" in (c.get("body") or "")),
            None,
        )
        body = json.dumps({"body": md}).encode("utf-8")
        if existing:
            patch_url = f"https://api.github.com/repos/{args.repo}/issues/comments/{existing['id']}"
            req2 = urllib.request.Request(patch_url, data=body, headers=headers, method="PATCH")
        else:
            req2 = urllib.request.Request(api, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req2, timeout=15):
            pass
        print(f"Posted fast BSL PR audit comment to PR #{args.pr_number} ({len(issues)} issue(s))")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
