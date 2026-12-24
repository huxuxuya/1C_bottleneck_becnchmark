#!/usr/bin/env python3
"""Generate rich GitHub Actions PR reports from 1C EDT TSV, YAxUnit JUnit XML,
step timings, and optional screenshots.

Outputs (written into --out-dir):
  - summary.md      : Rich Markdown for GITHUB_STEP_SUMMARY (with Mermaid charts)
  - pr-comment.md   : Compact sticky PR comment Markdown (with marker)
  - report.html     : Self-contained offline HTML dashboard (inline SVG charts,
                      interactive search/filters, EDT explorer, screenshots)
  - metrics.json    : Lightweight machine-readable snapshot for baseline diffs

Also emits GitHub workflow annotations (::error / ::warning) to stdout when
--emit-annotations is passed.

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

COMMENT_MARKER = "<!-- 1c-benchmark-ci-report -->"

SEVERITY_RANK = {
    "BLOCKER": 5,
    "CRITICAL": 4,
    "ERROR": 4,
    "MAJOR": 3,
    "WARNING": 2,
    "MINOR": 1,
    "INFO": 0,
    "TRIVIAL": 0,
}

SEVERITY_RU_MAP = {
    "блокирующая": "BLOCKER",
    "критическая": "CRITICAL",
    "ошибка": "ERROR",
    "error": "ERROR",
    "значительная": "MAJOR",
    "серьезная": "MAJOR",
    "серьёзная": "MAJOR",
    "предупреждение": "WARNING",
    "warning": "WARNING",
    "незначительная": "MINOR",
    "minor": "MINOR",
    "тривиальная": "TRIVIAL",
    "trivial": "TRIVIAL",
    "информация": "INFO",
    "info": "INFO",
    "blocker": "BLOCKER",
    "critical": "CRITICAL",
    "major": "MAJOR",
}

LINE_RE = re.compile(r"(?:строка|line)\s+(\d+)", re.IGNORECASE)


def normalize_severity(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key in SEVERITY_RU_MAP:
        return SEVERITY_RU_MAP[key]
    upper = (raw or "").strip().upper()
    return upper if upper in SEVERITY_RANK else "INFO"


def parse_line_number(raw: str) -> int | None:
    m = LINE_RE.search(raw or "")
    if m:
        return int(m.group(1))
    digits = re.search(r"(\d+)", raw or "")
    return int(digits.group(1)) if digits else None


def guess_repo_file_from_object(project: str, obj_loc: str) -> str | None:
    """Best-effort mapping of 1C metadata object name to EDT path for annotations."""
    if not obj_loc:
        return None
    parts = obj_loc.split(".")
    if len(parts) < 2:
        return None
    kind, name = parts[0], parts[1]
    base = f"edt/{project}"
    if kind == "ОбщийМодуль":
        return f"{base}/src/CommonModules/{name}/Module.bsl"
    if kind == "Обработка":
        if "Форма" in parts:
            idx = parts.index("Форма")
            if idx + 1 < len(parts):
                form_name = parts[idx + 1]
                return f"{base}/src/DataProcessors/{name}/Forms/{form_name}/Module.bsl"
        return f"{base}/src/DataProcessors/{name}/ObjectModule.bsl"
    if kind == "Справочник":
        return f"{base}/src/Catalogs/{name}/ObjectModule.bsl"
    if kind == "Документ":
        return f"{base}/src/Documents/{name}/ObjectModule.bsl"
    if kind == "РегистрСведений":
        return f"{base}/src/InformationRegisters/{name}/RecordSetModule.bsl"
    return None


def _edt_fingerprint(item: dict[str, Any], include_line: bool = False) -> tuple[str, ...]:
    base = (item["project"], item["rule_id"], item["object"], item["message"])
    if include_line:
        return base + (str(item["line"] or ""),)
    return base


def parse_edt_tsv(
    paths: list[Path],
    changed_files: set[str] | None = None,
    baseline_paths: list[Path] | None = None,
) -> dict[str, Any]:
    """Parse one or more EDT validate TSV files (8-column Russian or English)."""
    baseline_fps: set[tuple[str, ...]] = set()
    has_baseline = False
    if baseline_paths:
        base_res = parse_edt_tsv(baseline_paths, changed_files=None, baseline_paths=None)
        if base_res["files_read"]:
            has_baseline = True
            for bi in base_res["items"]:
                baseline_fps.add(_edt_fingerprint(bi, include_line=False))

    items: list[dict[str, Any]] = []
    by_severity: dict[str, int] = {}
    by_project: dict[str, int] = {}
    files_read: list[str] = []

    for p in paths:
        if not p.is_file():
            continue
        files_read.append(p.name)
        text = p.read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            if not line.strip():
                continue
            cols = line.split("\t")
            if len(cols) < 5:
                continue
            if len(cols) >= 8:
                ts, sev_raw, category, project, rule_id, obj_loc, line_raw, message = (
                    cols[0],
                    cols[1],
                    cols[2],
                    cols[3],
                    cols[4],
                    cols[5],
                    cols[6],
                    "\t".join(cols[7:]),
                )
            elif len(cols) >= 6:
                ts, sev_raw, category, project, rule_id = cols[0], cols[1], cols[2], cols[3], cols[4]
                obj_loc, line_raw, message = cols[5], "", ""
            else:
                continue

            sev = normalize_severity(sev_raw)
            line_no = parse_line_number(line_raw)
            repo_file = guess_repo_file_from_object(project, obj_loc)
            in_changed = False
            if changed_files:
                if repo_file and repo_file in changed_files:
                    in_changed = True
                elif any(obj_loc and obj_loc in cf for cf in changed_files):
                    in_changed = True

            rec = {
                "timestamp": ts.strip(),
                "severity": sev,
                "severity_raw": sev_raw.strip(),
                "category": category.strip(),
                "project": project.strip(),
                "rule_id": rule_id.strip(),
                "object": obj_loc.strip(),
                "line": line_no,
                "line_raw": line_raw.strip(),
                "message": message.strip(),
                "repo_file": repo_file,
                "in_changed": in_changed,
                "diff_status": "existing",
            }
            if has_baseline:
                fp = _edt_fingerprint(rec, include_line=False)
                rec["diff_status"] = "existing" if fp in baseline_fps else "new"
            items.append(rec)
            by_severity[sev] = by_severity.get(sev, 0) + 1
            by_project[project.strip()] = by_project.get(project.strip(), 0) + 1

    items.sort(
        key=lambda x: (
            -SEVERITY_RANK.get(x["severity"], 0),
            x["diff_status"] != "new",
            not x["in_changed"],
            x["project"],
            x["object"],
        )
    )
    errors = sum(by_severity.get(k, 0) for k in ("BLOCKER", "CRITICAL", "ERROR"))
    warnings = sum(by_severity.get(k, 0) for k in ("MAJOR", "WARNING"))
    minor_info = sum(by_severity.get(k, 0) for k in ("MINOR", "TRIVIAL", "INFO"))
    changed_count = sum(1 for x in items if x["in_changed"])
    new_count = sum(1 for x in items if x["diff_status"] == "new") if has_baseline else 0
    resolved_count = 0
    if has_baseline:
        curr_fps = {_edt_fingerprint(x, include_line=False) for x in items}
        resolved_count = len(baseline_fps - curr_fps)

    return {
        "files_read": files_read,
        "total": len(items),
        "errors": errors,
        "warnings": warnings,
        "minor_info": minor_info,
        "in_changed_count": changed_count,
        "has_baseline": has_baseline,
        "new_count": new_count,
        "resolved_count": resolved_count,
        "by_severity": by_severity,
        "by_project": by_project,
        "items": items,
    }


def parse_junit_xml(path: Path | None) -> dict[str, Any]:
    """Parse YAxUnit JUnit XML report."""
    empty: dict[str, Any] = {
        "present": False,
        "total": 0,
        "passed": 0,
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "time_s": 0.0,
        "properties": {},
        "suites": [],
        "cases": [],
    }
    if not path or not path.is_file():
        return empty

    tree = ET.parse(path)
    root = tree.getroot()
    props: dict[str, str] = {}
    for prop in root.findall("./properties/property"):
        name = prop.attrib.get("name", "")
        val = prop.attrib.get("value", "")
        if name:
            props[name] = val

    if root.tag == "testsuites":
        suite_nodes = root.findall("testsuite")
    elif root.tag == "testsuite":
        suite_nodes = [root]
    else:
        suite_nodes = root.findall(".//testsuite")

    cases: list[dict[str, Any]] = []
    suites: list[dict[str, Any]] = []
    total_time = 0.0

    for sn in suite_nodes:
        s_name = sn.attrib.get("name", "Suite")
        s_class = sn.attrib.get("classname", "")
        s_time = float(sn.attrib.get("time", "0") or 0)
        s_context = sn.attrib.get("context", "")
        s_cases_count = 0
        s_fail = 0
        s_err = 0
        s_skip = 0

        for tc in sn.findall("testcase"):
            c_name = tc.attrib.get("name", "")
            c_class = tc.attrib.get("classname", s_class)
            c_time = float(tc.attrib.get("time", "0") or 0)
            c_context = tc.attrib.get("context", s_context)

            failure_el = tc.find("failure")
            error_el = tc.find("error")
            skipped_el = tc.find("skipped")

            if failure_el is not None:
                status = "failed"
                msg = (failure_el.attrib.get("message") or "").strip()
                detail = (failure_el.text or "").strip()
                s_fail += 1
            elif error_el is not None:
                status = "error"
                msg = (error_el.attrib.get("message") or "").strip()
                detail = (error_el.text or "").strip()
                s_err += 1
            elif skipped_el is not None:
                status = "skipped"
                msg = (skipped_el.attrib.get("message") or "").strip()
                detail = (skipped_el.text or "").strip()
                s_skip += 1
            else:
                status = "passed"
                msg = ""
                detail = ""

            s_cases_count += 1
            cases.append(
                {
                    "suite": s_name,
                    "name": c_name,
                    "classname": c_class,
                    "context": c_context,
                    "time_s": round(c_time, 3),
                    "status": status,
                    "message": msg,
                    "detail": detail,
                }
            )

        total_time += s_time
        suites.append(
            {
                "name": s_name,
                "classname": s_class,
                "context": s_context,
                "tests": s_cases_count,
                "failures": s_fail,
                "errors": s_err,
                "skipped": s_skip,
                "time_s": round(s_time, 3),
            }
        )

    total = len(cases)
    failures = sum(1 for c in cases if c["status"] == "failed")
    errors = sum(1 for c in cases if c["status"] == "error")
    skipped = sum(1 for c in cases if c["status"] == "skipped")
    passed = total - failures - errors - skipped
    if total_time == 0.0 and cases:
        total_time = sum(c["time_s"] for c in cases)

    return {
        "present": True,
        "total": total,
        "passed": passed,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "time_s": round(total_time, 2),
        "properties": props,
        "suites": suites,
        "cases": cases,
    }


def parse_timings(path: Path | None) -> list[dict[str, Any]]:
    if not path or not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(data, list):
        return []
    out: list[dict[str, Any]] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name", "")).strip()
        if not name:
            continue
        try:
            sec = float(row.get("seconds", 0) or 0)
        except (TypeError, ValueError):
            sec = 0.0
        out.append(
            {
                "name": name,
                "conclusion": str(row.get("conclusion") or "unknown").lower(),
                "seconds": round(sec, 1),
            }
        )
    return out


def parse_baseline(path: Path | None) -> dict[str, Any] | None:
    if not path or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def read_tail(path: Path | None, lines: int = 30) -> str:
    if not path or not path.is_file():
        return ""
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    all_lines = content.splitlines()
    return "\n".join(all_lines[-lines:])


def _encode_image(path: Path, max_bytes_inline: int = 1_500_000) -> dict[str, Any]:
    raw = path.read_bytes()
    size = len(raw)
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    if path.suffix.lower() == ".webp":
        mime = "image/webp"
    data_uri = ""
    if size <= max_bytes_inline:
        data_uri = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
    return {
        "name": path.name,
        "label": path.stem.replace("_", " ").replace("-", " "),
        "size_kb": round(size / 1024, 1),
        "sha256": hashlib.sha256(raw).hexdigest()[:12],
        "data_uri": data_uri,
        "path": str(path),
    }


def collect_screenshots(dirs: list[Path], max_bytes_inline: int = 1_500_000) -> list[dict[str, Any]]:
    images: list[dict[str, Any]] = []
    for d in dirs:
        if not d:
            continue
        if d.is_file() and d.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            files = [d]
        elif d.is_dir():
            files = sorted(
                p for p in d.rglob("*") if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            )
        else:
            continue
        for f in files[:12]:
            images.append(_encode_image(f, max_bytes_inline=max_bytes_inline))
    return images


def collect_screenshot_pairs(
    baseline_dir: Path | None,
    current_dir: Path | None,
    max_bytes_inline: int = 1_500_000,
) -> list[dict[str, Any]]:
    """Pair screenshots by filename between baseline (before) and current (after)."""
    if not baseline_dir or not current_dir or not baseline_dir.is_dir() or not current_dir.is_dir():
        return []
    exts = (".png", ".jpg", ".jpeg", ".webp")
    base_map = {p.name: p for p in sorted(baseline_dir.iterdir()) if p.is_file() and p.suffix.lower() in exts}
    curr_map = {p.name: p for p in sorted(current_dir.iterdir()) if p.is_file() and p.suffix.lower() in exts}
    pairs: list[dict[str, Any]] = []
    for name in sorted(set(base_map) | set(curr_map))[:12]:
        b_img = _encode_image(base_map[name], max_bytes_inline) if name in base_map else None
        c_img = _encode_image(curr_map[name], max_bytes_inline) if name in curr_map else None
        if b_img and c_img:
            changed = b_img["sha256"] != c_img["sha256"]
            status = "changed" if changed else "unchanged"
        elif c_img:
            status = "added"
        else:
            status = "removed"
        pairs.append(
            {
                "name": name,
                "label": Path(name).stem.replace("_", " ").replace("-", " "),
                "status": status,
                "before": b_img,
                "after": c_img,
            }
        )
    return pairs


def fmt_duration(seconds: float) -> str:
    s = int(round(seconds))
    if s < 60:
        return f"{s}s"
    m, rem = divmod(s, 60)
    if m < 60:
        return f"{m}m {rem:02d}s"
    h, m2 = divmod(m, 60)
    return f"{h}h {m2:02d}m"


def fmt_delta(current: float, previous: float | None) -> str:
    if previous is None or previous <= 0:
        return "—"
    diff = current - previous
    pct = (diff / previous) * 100.0
    if abs(diff) < 0.2 and abs(pct) < 2.0:
        return "≈ 0%"
    arrow = "▲" if diff > 0 else "▼"
    sign = "+" if diff > 0 else ""
    return f"{sign}{diff:.1f}s ({sign}{pct:.0f}% {arrow})"


def escape_annotation(msg: str) -> str:
    return msg.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def parse_history(path: Path | None) -> list[dict[str, Any]]:
    if not path or not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def append_history(history: list[dict[str, Any]], metrics: dict[str, Any], max_points: int = 20) -> list[dict[str, Any]]:
    meta = metrics.get("meta") or {}
    entry = {
        "sha": (meta.get("sha") or "")[:8] or "local",
        "branch": meta.get("branch") or "",
        "generated_at": metrics.get("generated_at", "")[:16],
        "total_step_time_s": metrics.get("total_step_time_s", 0.0),
        "junit_time_s": (metrics.get("junit") or {}).get("time_s", 0.0),
        "passed": (metrics.get("junit") or {}).get("passed", 0),
        "failed": (metrics.get("junit") or {}).get("failures", 0) + (metrics.get("junit") or {}).get("errors", 0),
        "edt_errors": (metrics.get("edt") or {}).get("errors", 0),
        "edt_warnings": (metrics.get("edt") or {}).get("warnings", 0),
    }
    updated = list(history) + [entry]
    return updated[-max_points:]


def emit_github_annotations(edt: dict[str, Any], junit: dict[str, Any], max_items: int = 30) -> None:
    emitted = 0
    for item in edt["items"]:
        if emitted >= max_items:
            break
        sev = item["severity"]
        if edt.get("has_baseline"):
            # Do not spam old pre-existing EDT tech debt on unrelated PRs
            if item.get("diff_status") != "new":
                continue
            is_err = sev in ("BLOCKER", "CRITICAL", "ERROR")
            is_warn = sev in ("MAJOR", "WARNING")
        else:
            is_err = sev in ("BLOCKER", "CRITICAL", "ERROR")
            is_warn = sev in ("MAJOR", "WARNING") and item.get("in_changed")
        if not (is_err or is_warn):
            continue
        level = "error" if is_err else "warning"
        file_part = f"file={item['repo_file']}" if item.get("repo_file") else ""
        line_part = f"line={item['line']}" if item.get("line") else ""
        meta = ",".join(p for p in (file_part, line_part, f"title=EDT {item['rule_id']}") if p)
        msg = escape_annotation(f"[{item['project']}] {item['object']}: {item['message']}")
        print(f"::{level} {meta}::{msg}")
        emitted += 1

    for c in junit["cases"]:
        if emitted >= max_items:
            break
        if c["status"] not in ("failed", "error"):
            continue
        msg = escape_annotation(f"{c['suite']} / {c['name']}: {c['message'] or c['detail'][:240]}")
        print(f"::error title=YAxUnit {c['status']}::{msg}")
        emitted += 1


def parse_exit_code(path: Path | None) -> str | None:
    if not path or not path.is_file():
        return None
    raw = path.read_text(encoding="utf-8", errors="replace").strip()
    return raw if raw else None


def parse_designer_check(exit_path: Path | None, log_path: Path | None) -> dict[str, Any]:
    exit_code = parse_exit_code(exit_path)
    tail = read_tail(log_path, lines=20)
    return {
        "present": exit_code is not None,
        "exit_code": exit_code,
        "ok": exit_code == "0" if exit_code is not None else None,
        "log_tail": tail,
    }


def _svg_esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _trunc(text: str, max_len: int) -> str:
    s = " ".join((text or "").split())
    if len(s) <= max_len:
        return s
    return s[: max_len - 1].rstrip() + "…"


AUDIT_STATUS_STYLE: dict[str, dict[str, str]] = {
    "PASS": {"fg": "#0F766E", "bg": "#ECFDF5", "border": "#0F766E", "label": "PASS"},
    "WARN": {"fg": "#B45309", "bg": "#FFFBEB", "border": "#B45309", "label": "WARN"},
    "FAIL": {"fg": "#B91C1C", "bg": "#FEF2F2", "border": "#B91C1C", "label": "FAIL"},
    "SKIP": {"fg": "#64748B", "bg": "#F1F5F9", "border": "#94A3B8", "label": "SKIP"},
    "NOT VERIFIED": {"fg": "#475569", "bg": "#F8FAFC", "border": "#94A3B8", "label": "N/V"},
}


def evaluate_control_objectives(
    *,
    edt: dict[str, Any],
    designer: dict[str, Any],
    junit: dict[str, Any],
    yaxunit_exit_code: str | None,
    screenshots: list[dict[str, Any]],
    screenshot_pairs: list[dict[str, Any]] | None,
    timings: list[dict[str, Any]],
    baseline: dict[str, Any] | None,
    meta: dict[str, str],
) -> dict[str, Any]:
    """Compute honest Big4/Gartner control objectives CO-01..CO-06 from real CI evidence."""
    eff_scope = (meta.get("effective_scope") or meta.get("scope") or "").strip().lower()
    files_read = edt.get("files_read") or []

    # CO-01: Static metadata & code integrity (EDT Validate)
    if len(files_read) < 2 and edt["total"] == 0:
        co1_status = "NOT VERIFIED"
        co1_metric = f"{len(files_read)}/2 TSV"
        co1_reason = "Недостаточно TSV-отчётов EDT (ожидается benchmark + BenchmarkTests)"
    elif edt["errors"] > 0:
        co1_status = "FAIL"
        co1_metric = f"{edt['errors']} err / {edt['warnings']} warn"
        co1_reason = f"Блокирующие ошибки EDT: {edt['errors']}"
    elif edt["warnings"] > 0:
        co1_status = "WARN"
        co1_metric = f"0 err / {edt['warnings']} warn"
        co1_reason = (
            f"Новых: +{edt['new_count']} / закрыто: -{edt['resolved_count']} vs main"
            if edt.get("has_baseline")
            else f"Есть предупреждения EDT ({edt['warnings']})"
        )
    else:
        co1_status = "PASS"
        co1_metric = "0 err / 0 warn"
        co1_reason = "Оба проекта EDT прошли проверку без ошибок и предупреждений"

    # CO-02: 1C Designer Compilation
    if not designer.get("present"):
        co2_status = "NOT VERIFIED"
        co2_metric = "нет exit-файла"
        co2_reason = "designer-check-exit.txt не передан в отчёт"
    elif designer.get("exit_code") != "0":
        co2_status = "FAIL"
        co2_metric = f"exit {designer.get('exit_code')}"
        co2_reason = "Компиляция модулей в 1C Designer завершилась с ошибкой"
    else:
        co2_status = "PASS"
        co2_metric = "exit 0"
        co2_reason = "Толстый/тонкий клиент и сервер скомпилированы без ошибок"

    # CO-03: Functional correctness (YAxUnit)
    fail_tests = junit["failures"] + junit["errors"]
    if eff_scope == "skip" and not junit["present"]:
        co3_status = "SKIP"
        co3_metric = "scope=skip"
        co3_reason = "Пропущено политикой scope для изменений только разметки/документации"
    elif (yaxunit_exit_code is not None and yaxunit_exit_code != "0") or fail_tests > 0:
        co3_status = "FAIL"
        co3_metric = (
            f"{junit['passed']}/{junit['total']} ({fail_tests} fail)"
            if junit["present"]
            else f"exit {yaxunit_exit_code}"
        )
        co3_reason = (
            f"Упало тестов: {fail_tests}"
            if fail_tests > 0
            else f"YAxUnit завершился с кодом {yaxunit_exit_code}"
        )
    elif not junit["present"]:
        co3_status = "NOT VERIFIED"
        co3_metric = "нет JUnit"
        co3_reason = "Отчёт junit-windows.xml не сформирован"
    elif junit["total"] == 0 or junit["skipped"] > 0:
        co3_status = "WARN"
        co3_metric = f"{junit['passed']}/{junit['total']} ({junit['skipped']} skip)"
        co3_reason = "Часть тестов пропущена" if junit["skipped"] > 0 else "В JUnit 0 выполненных тестов"
    else:
        pass_pct = (junit["passed"] / junit["total"]) * 100.0 if junit["total"] else 0.0
        co3_status = "PASS"
        co3_metric = f"{junit['passed']}/{junit['total']} ({pass_pct:.0f}%)"
        co3_reason = f"Все тесты ({eff_scope or 'all'}) выполнены успешно за {fmt_duration(junit['time_s'])}"

    # CO-04: Visual verification of form opening
    form_shots = [s for s in screenshots if s["name"].lower().startswith("form-")]
    hang_shots = [s for s in screenshots if "hang" in s["name"].lower()]
    required_starts = ["form-1280x720-start.png", "form-1440x900-start.png"]
    form_names = {s["name"].lower() for s in form_shots if s.get("size_kb", 0) >= 0}
    missing_starts = [nm for nm in required_starts if nm not in form_names]
    has_tabs = any(("-details" in nm or "-files" in nm) for nm in form_names)
    pair_changed = sum(1 for p in (screenshot_pairs or []) if p.get("status") == "changed")

    if not form_shots:
        co4_status = "NOT VERIFIED"
        co4_metric = "0 form PNG"
        co4_reason = "Скриншоты открытия формы (form-*.png) не переданы"
    elif missing_starts:
        co4_status = "FAIL"
        co4_metric = f"{len(required_starts) - len(missing_starts)}/2 start"
        co4_reason = "Отсутствует обязательный скриншот: " + ", ".join(missing_starts)
    elif not has_tabs:
        co4_status = "WARN"
        co4_metric = f"{len(form_shots)} PNG (start)"
        co4_reason = "Оба start-экрана сняты, дополнительные вкладки не найдены"
    else:
        co4_status = "PASS"
        co4_metric = f"{len(form_shots)} PNG"
        co4_reason = (
            f"Открыты 1280×720 и 1440×900 + вкладки · изменилось пар: {pair_changed}"
            if screenshot_pairs
            else "Оба разрешения (1280×720, 1440×900) и вкладки успешно сняты"
        )

    # CO-05: Pipeline stability & efficiency
    total_s = sum(t["seconds"] for t in timings)
    base_total_s = baseline.get("total_step_time_s") if baseline else None
    failed_steps = [t["name"] for t in timings if t["conclusion"] == "failure"]
    cache_mode = (
        "IB hit"
        if meta.get("ib_cache_hit") == "true"
        else ("XML hit" if meta.get("xml_cache_hit") == "true" else "miss")
    )
    delta_s = (total_s - float(base_total_s)) if (base_total_s is not None and timings) else None
    delta_pct = (
        ((total_s - float(base_total_s)) / float(base_total_s)) * 100.0
        if (base_total_s and float(base_total_s) > 0 and timings)
        else None
    )
    if not timings:
        co5_status = "NOT VERIFIED"
        co5_metric = "нет таймингов"
        co5_reason = "timings.json не передан"
    elif failed_steps or hang_shots:
        co5_status = "FAIL"
        co5_metric = f"{fmt_duration(total_s)} · {cache_mode}"
        co5_reason = (
            f"Сбойный шаг: {failed_steps[0]}"
            if failed_steps
            else "Зафиксировано зависание окна 1С (screen-1c-hang.png)"
        )
    elif delta_pct is not None and delta_pct > 20.0:
        co5_status = "WARN"
        co5_metric = f"{fmt_duration(total_s)} (+{delta_pct:.0f}%)"
        co5_reason = f"Замедление vs baseline ({fmt_delta(total_s, base_total_s)}) · кэш: {cache_mode}"
    else:
        co5_status = "PASS"
        co5_metric = f"{fmt_duration(total_s)} · {cache_mode}"
        co5_reason = f"Дельта vs baseline: {fmt_delta(total_s, base_total_s)}" if base_total_s is not None else f"Кэш сборки/ИБ: {cache_mode}"

    # CO-06: Artifact traceability
    trace_parts = [
        bool(meta.get("v8_ver")),
        bool(meta.get("sha")),
        bool(meta.get("run_url")),
        bool(junit["properties"].get("ВерсияТестовогоДвижка") or meta.get("scope")),
    ]
    trace_score = sum(1 for x in trace_parts if x)
    co6_status = "PASS" if trace_score >= 3 else "WARN"
    co6_metric = f"{trace_score}/4 метаданных"
    co6_reason = (
        f"Платформа {meta.get('v8_ver') or '—'} · SHA {(meta.get('sha') or '—')[:8]}"
        if trace_score >= 2
        else "Неполные метаданные прогона (v8_ver / sha / run_url)"
    )

    items = [
        {
            "id": "CO-01",
            "domain": "Целостность кода и метаданных",
            "short": "КОД (EDT)",
            "source": "EDT Validate (2 проекта)",
            "status": co1_status,
            "metric": co1_metric,
            "reason": co1_reason,
            "anchor": "#edt",
        },
        {
            "id": "CO-02",
            "domain": "Компиляция конфигурации",
            "short": "1C DESIGNER",
            "source": "CheckConfig (Client/Server)",
            "status": co2_status,
            "metric": co2_metric,
            "reason": co2_reason,
            "anchor": "#controls",
        },
        {
            "id": "CO-03",
            "domain": "Функциональная корректность",
            "short": "ТЕСТЫ (YAxUnit)",
            "source": f"YAxUnit File IB ({eff_scope or '—'})",
            "status": co3_status,
            "metric": co3_metric,
            "reason": co3_reason,
            "anchor": "#tests",
        },
        {
            "id": "CO-04",
            "domain": "Визуальная верификация формы",
            "short": "ФОРМА UI",
            "source": "Скриншоты 1280×720 / 1440×900",
            "status": co4_status,
            "metric": co4_metric,
            "reason": co4_reason,
            "anchor": "#screens",
        },
        {
            "id": "CO-05",
            "domain": "Стабильность и скорость CI",
            "short": "КОНВЕЙЕР CI",
            "source": "Тайминги шагов и кэш",
            "status": co5_status,
            "metric": co5_metric,
            "reason": co5_reason,
            "anchor": "#timings",
        },
        {
            "id": "CO-06",
            "domain": "Трассируемость артефактов",
            "short": "АУДИТ-СЛЕД",
            "source": "metrics.json · report.html · SHA",
            "status": co6_status,
            "metric": co6_metric,
            "reason": co6_reason,
            "anchor": "#controls",
        },
    ]

    core = items[:5]
    if any(i["status"] == "FAIL" for i in core):
        release_verdict = "BLOCKED"
        verdict_color = "#B91C1C"
        verdict_bg = "#FEF2F2"
        blockers = [f"{i['id']} ({i['short']}): {i['reason']}" for i in core if i["status"] == "FAIL"]
    elif any(i["status"] in ("WARN", "NOT VERIFIED") for i in core):
        release_verdict = "CONDITIONAL"
        verdict_color = "#B45309"
        verdict_bg = "#FFFBEB"
        blockers = [f"{i['id']}: {i['reason']}" for i in core if i["status"] in ("WARN", "NOT VERIFIED")]
    else:
        release_verdict = "READY TO MERGE"
        verdict_color = "#0F766E"
        verdict_bg = "#ECFDF5"
        blockers = []

    counts = {k: sum(1 for i in items if i["status"] == k) for k in ("PASS", "WARN", "FAIL", "SKIP", "NOT VERIFIED")}
    return {
        "release_verdict": release_verdict,
        "verdict_color": verdict_color,
        "verdict_bg": verdict_bg,
        "blockers": blockers,
        "counts": counts,
        "items": items,
        "pipeline": {
            "cache_mode": cache_mode,
            "timings_present": bool(timings),
            "delta_s": round(delta_s, 1) if delta_s is not None else None,
            "delta_pct": round(delta_pct, 1) if delta_pct is not None else None,
            "failed_steps": failed_steps,
        },
        "screenshots_meta": {
            "required_sizes": ["1280x720", "1440x900"],
            "missing_sizes": missing_starts,
            "form_count": len(form_shots),
            "pair_changed": pair_changed,
            "hang_captured": bool(hang_shots),
        },
    }


def _select_ordered_form_previews(
    screenshots: list[dict[str, Any]],
    screenshot_pairs: list[dict[str, Any]] | None,
) -> list[str]:
    """Select form preview PNG names with 1280x720-start and 1440x900-start first."""
    priority = [
        "form-1280x720-start.png",
        "form-1440x900-start.png",
        "form-1440x900-details.png",
        "form-1440x900-files.png",
        "form-1280x720.png",
        "form-1440x900.png",
    ]
    raw_names = [s["name"] for s in screenshots if s["name"].lower().startswith("form-")]
    if not raw_names and screenshot_pairs:
        raw_names = [p["name"] for p in screenshot_pairs if p.get("after")]
    seen: set[str] = set()
    ordered: list[str] = []
    for p in priority:
        for nm in raw_names:
            if nm.lower() == p and nm not in seen:
                seen.add(nm)
                ordered.append(nm)
    for nm in sorted(raw_names):
        if nm not in seen:
            seen.add(nm)
            ordered.append(nm)
    return ordered


def _preview_img_url(preview_base: str, filename: str, v_tag: str) -> str:
    base = preview_base.rstrip("/")
    return f"{base}/{filename}?v={v_tag}" if v_tag else f"{base}/{filename}"


def render_board_scorecard_svg(controls: dict[str, Any], meta: dict[str, str]) -> str:
    """Render 1200x286 executive scorecard SVG in Gartner/Big4 editorial style."""
    font_sans = "-apple-system, 'Segoe UI', 'Liberation Sans', Arial, sans-serif"
    font_serif = "Georgia, Cambria, 'Times New Roman', serif"
    font_mono = "SFMono-Regular, Menlo, Consolas, monospace"

    sha8 = (meta.get("sha") or "local")[:8]
    scope = (meta.get("effective_scope") or meta.get("scope") or "all").upper()
    v8 = meta.get("v8_ver") or "—"
    v_label = controls["release_verdict"]
    v_fg = controls["verdict_color"]
    v_bg = controls["verdict_bg"]
    counts = controls["counts"]

    # 4 executive pillars matching the board layout
    by_id = {it["id"]: it for it in controls["items"]}
    co1, co2, co3, co4, co5 = by_id["CO-01"], by_id["CO-02"], by_id["CO-03"], by_id["CO-04"], by_id["CO-05"]
    pillars = [
        ("CO-01 · КОД (EDT)", co1["status"], _trunc(co1["metric"], 18), _trunc(co1["reason"], 32)),
        ("CO-03 · ТЕСТЫ (YAxUnit)", co3["status"], _trunc(co3["metric"], 18), _trunc(co3["reason"], 32)),
        ("CO-04 · ФОРМА UI", co4["status"], _trunc(co4["metric"], 18), _trunc(co4["reason"], 32)),
        ("CO-05 · КОНВЕЙЕР CI", co5["status"], _trunc(co5["metric"], 18), _trunc(co5["reason"], 32)),
    ]

    cols_svg: list[str] = []
    col_w = 278
    start_x = 44
    for idx, (label, st, metric, note) in enumerate(pillars):
        cx = start_x + idx * col_w
        st_s = AUDIT_STATUS_STYLE.get(st, AUDIT_STATUS_STYLE["NOT VERIFIED"])
        if idx > 0:
            cols_svg.append(f'<line x1="{cx - 12}" y1="118" x2="{cx - 12}" y2="218" stroke="#D6DCE5" stroke-width="1"/>')
        cols_svg.append(
            f'<text x="{cx}" y="136" font-family="{font_sans}" font-size="10.5" font-weight="700" letter-spacing="0.08em" fill="#64748B">{_svg_esc(label)}</text>'
            f'<rect x="{cx + 188}" y="123" width="66" height="20" rx="2" fill="{st_s["bg"]}" stroke="{st_s["border"]}" stroke-width="1"/>'
            f'<text x="{cx + 221}" y="137" text-anchor="middle" font-family="{font_sans}" font-size="9.5" font-weight="700" letter-spacing="0.06em" fill="{st_s["fg"]}">{_svg_esc(st_s["label"])}</text>'
            f'<text x="{cx}" y="180" font-family="{font_serif}" font-size="28" font-weight="700" fill="#071E3D">{_svg_esc(metric)}</text>'
            f'<text x="{cx}" y="206" font-family="{font_sans}" font-size="11.5" fill="#475569">{_svg_esc(note)}</text>'
        )

    exec_note = (
        "Блокирует релиз: " + "; ".join(controls["blockers"][:2])
        if controls["release_verdict"] == "BLOCKED"
        else (
            "Требуется внимание: " + "; ".join(controls["blockers"][:2])
            if controls["blockers"]
            else f"Все контрольные цели выполнены. Компиляция Designer: {co2['metric']}. Платформа: {v8}."
        )
    )
    exec_note = _trunc(exec_note, 118)
    summary_strip = f"PASS {counts['PASS']}  ·  WARN {counts['WARN']}  ·  FAIL {counts['FAIL']}  ·  SKIP {counts['SKIP']}  ·  N/V {counts['NOT VERIFIED']}"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="286" viewBox="0 0 1200 286" role="img" aria-label="1C Benchmark CI Executive Scorecard">
  <rect width="1200" height="286" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="6" fill="#071E3D"/>
  <text x="44" y="38" font-family="{font_sans}" font-size="10.5" font-weight="700" letter-spacing="0.14em" fill="#0055A4">1C BENCHMARK · CONTROL AUDIT SCORECARD</text>
  <text x="44" y="72" font-family="{font_serif}" font-size="26" font-weight="700" fill="#071E3D">Executive Board — Итог проверки CI</text>
  <text x="44" y="94" font-family="{font_mono}" font-size="11" fill="#64748B">SCOPE: {_svg_esc(scope)}   ·   SHA: {_svg_esc(sha8)}   ·   PLATFORM: {_svg_esc(v8)}   ·   DESIGNER: {_svg_esc(co2["status"])}</text>
  <rect x="920" y="34" width="236" height="52" rx="2" fill="{v_bg}" stroke="{v_fg}" stroke-width="1.5"/>
  <text x="1038" y="54" text-anchor="middle" font-family="{font_sans}" font-size="9.5" font-weight="700" letter-spacing="0.12em" fill="#64748B">RELEASE VERDICT</text>
  <text x="1038" y="75" text-anchor="middle" font-family="{font_sans}" font-size="16" font-weight="700" letter-spacing="0.06em" fill="{v_fg}">{_svg_esc(v_label)}</text>
  <line x1="44" y1="108" x2="1156" y2="108" stroke="#071E3D" stroke-width="1"/>
  {"".join(cols_svg)}
  <rect x="44" y="230" width="1112" height="38" fill="#F5F7FA" stroke="#D6DCE5" stroke-width="1"/>
  <rect x="44" y="230" width="4" height="38" fill="{v_fg}"/>
  <text x="60" y="253" font-family="{font_sans}" font-size="12" font-weight="600" fill="#0F172A">{_svg_esc(exec_note)}</text>
  <text x="1142" y="253" text-anchor="end" font-family="{font_mono}" font-size="10.5" fill="#475569">{_svg_esc(summary_strip)}</text>
</svg>
'''


def render_board_matrix_svg(controls: dict[str, Any]) -> str:
    """Render 1200x374 Control Objectives Audit Matrix SVG."""
    font_sans = "-apple-system, 'Segoe UI', 'Liberation Sans', Arial, sans-serif"
    font_serif = "Georgia, Cambria, 'Times New Roman', serif"
    font_mono = "SFMono-Regular, Menlo, Consolas, monospace"

    rows_svg: list[str] = []
    y = 112
    row_h = 40
    for idx, it in enumerate(controls["items"]):
        bg = "#FFFFFF" if idx % 2 == 0 else "#F8FAFC"
        st = AUDIT_STATUS_STYLE.get(it["status"], AUDIT_STATUS_STYLE["NOT VERIFIED"])
        rows_svg.append(
            f'<rect x="44" y="{y}" width="1112" height="{row_h}" fill="{bg}"/>'
            f'<line x1="44" y1="{y + row_h}" x2="1156" y2="{y + row_h}" stroke="#E2E8F0" stroke-width="1"/>'
            f'<text x="58" y="{y + 25}" font-family="{font_mono}" font-size="11.5" font-weight="700" fill="#071E3D">{_svg_esc(it["id"])}</text>'
            f'<text x="128" y="{y + 25}" font-family="{font_sans}" font-size="12" font-weight="600" fill="#0F172A">{_svg_esc(_trunc(it["domain"], 34))}</text>'
            f'<text x="392" y="{y + 25}" font-family="{font_sans}" font-size="11" fill="#64748B">{_svg_esc(_trunc(it["source"], 30))}</text>'
            f'<rect x="614" y="{y + 10}" width="78" height="20" rx="2" fill="{st["bg"]}" stroke="{st["border"]}" stroke-width="1"/>'
            f'<text x="653" y="{y + 24}" text-anchor="middle" font-family="{font_sans}" font-size="9.5" font-weight="700" letter-spacing="0.06em" fill="{st["fg"]}">{_svg_esc(st["label"])}</text>'
            f'<text x="710" y="{y + 25}" font-family="{font_mono}" font-size="11" font-weight="600" fill="#071E3D">{_svg_esc(_trunc(it["metric"], 20))}</text>'
            f'<text x="866" y="{y + 25}" font-family="{font_sans}" font-size="11" fill="#334155">{_svg_esc(_trunc(it["reason"], 42))}</text>'
        )
        y += row_h

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="374" viewBox="0 0 1200 374" role="img" aria-label="Control Objectives Audit Matrix">
  <rect width="1200" height="374" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">EXHIBIT 01 · CONTROL OBJECTIVES MATRIX</text>
  <text x="44" y="62" font-family="{font_serif}" font-size="22" font-weight="700" fill="#071E3D">Матрица целей контроля и доказательств</text>
  <rect x="44" y="80" width="1112" height="32" fill="#071E3D"/>
  <text x="58" y="100" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">ID</text>
  <text x="128" y="100" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">ЦЕЛЬ КОНТРОЛЯ</text>
  <text x="392" y="100" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">ИСТОЧНИК</text>
  <text x="614" y="100" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">СТАТУС</text>
  <text x="710" y="100" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">МЕТРИКА</text>
  <text x="866" y="100" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">ВЫВОД АУДИТОРА</text>
  {"".join(rows_svg)}
  <text x="44" y="362" font-family="{font_sans}" font-size="10" fill="#64748B">Примечание: N/V (NOT VERIFIED) означает отсутствие обязательного файла доказательства; PASS не выставляется без подтверждения.</text>
</svg>
'''


def render_board_timeline_svg(timings: list[dict[str, Any]], history: list[dict[str, Any]] | None, cache_mode: str) -> str:
    """Render 1200x268 CI pipeline waterfall + trend sparkline SVG."""
    font_sans = "-apple-system, 'Segoe UI', 'Liberation Sans', Arial, sans-serif"
    font_serif = "Georgia, Cambria, 'Times New Roman', serif"
    font_mono = "SFMono-Regular, Menlo, Consolas, monospace"

    top = sorted([t for t in timings if t["seconds"] >= 0.5], key=lambda x: -x["seconds"])[:6]
    total_s = sum(t["seconds"] for t in timings) or 1.0
    max_s = max((t["seconds"] for t in top), default=1.0) or 1.0

    bars: list[str] = []
    if top:
        for i, t in enumerate(top):
            ry = 98 + i * 24
            pct = (t["seconds"] / total_s) * 100.0
            bw = max(6, int(round((t["seconds"] / max_s) * 320)))
            color = "#0F766E" if t["conclusion"] == "success" else ("#B91C1C" if t["conclusion"] == "failure" else "#64748B")
            bars.append(
                f'<text x="44" y="{ry + 12}" font-family="{font_sans}" font-size="11" fill="#334155">{_svg_esc(_trunc(t["name"], 34))}</text>'
                f'<rect x="300" y="{ry}" width="320" height="14" fill="#F1F5F9"/>'
                f'<rect x="300" y="{ry}" width="{bw}" height="14" fill="{color}"/>'
                f'<text x="632" y="{ry + 12}" font-family="{font_mono}" font-size="10.5" fill="#071E3D">{t["seconds"]:.0f}s ({pct:.0f}%)</text>'
            )
    else:
        bars.append(f'<text x="44" y="135" font-family="{font_sans}" font-size="12" fill="#64748B">Данные timings.json отсутствуют для этого прогона.</text>')

    # Right pane: Trend sparkline
    trend_svg = ""
    tail = (history or [])[-12:]
    if len(tail) >= 2:
        vals = [float(h.get("total_step_time_s", 0) or 0) for h in tail]
        vmax = max(vals) or 1.0
        tx0, ty0, tw, th = 770, 96, 370, 120
        pts: list[str] = []
        dots: list[str] = []
        for i, v in enumerate(vals):
            px = tx0 + (i / (len(vals) - 1)) * tw
            py = ty0 + th - (v / vmax) * (th - 16)
            pts.append(f"{px:.1f},{py:.1f}")
            dots.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.2" fill="#0055A4"/>')
        trend_svg = (
            f'<line x1="{tx0}" y1="{ty0 + th}" x2="{tx0 + tw}" y2="{ty0 + th}" stroke="#CBD5E1" stroke-width="1"/>'
            f'<polyline fill="none" stroke="#0055A4" stroke-width="2" points="{" ".join(pts)}"/>'
            f'{"".join(dots)}'
            f'<text x="{tx0}" y="{ty0 + th + 18}" font-family="{font_mono}" font-size="10" fill="#64748B">{_svg_esc(_trunc(str(tail[0].get("sha", "")), 8))}</text>'
            f'<text x="{tx0 + tw}" y="{ty0 + th + 18}" text-anchor="end" font-family="{font_mono}" font-size="10" fill="#64748B">{_svg_esc(_trunc(str(tail[-1].get("sha", "")), 8))} · {vals[-1]:.0f}s</text>'
        )
    else:
        trend_svg = f'<text x="770" y="148" font-family="{font_sans}" font-size="11.5" fill="#64748B">Недостаточно истории (нужно ≥ 2 прогонов).</text>'

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="268" viewBox="0 0 1200 268" role="img" aria-label="CI Pipeline Timeline and Trend">
  <rect width="1200" height="268" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">EXHIBIT 02 · PIPELINE EFFICIENCY &amp; TREND</text>
  <text x="44" y="62" font-family="{font_serif}" font-size="22" font-weight="700" fill="#071E3D">Распределение времени CI ({fmt_duration(sum(t["seconds"] for t in timings))})</text>
  <rect x="1030" y="30" width="126" height="24" rx="2" fill="#F5F7FA" stroke="#D6DCE5" stroke-width="1"/>
  <text x="1093" y="46" text-anchor="middle" font-family="{font_mono}" font-size="10.5" font-weight="700" fill="#071E3D">CACHE: {_svg_esc(cache_mode.upper())}</text>
  <line x1="744" y1="86" x2="744" y2="240" stroke="#E2E8F0" stroke-width="1"/>
  <text x="44" y="84" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">ТОП ШАГОВ КОНВЕЙЕРА</text>
  <text x="770" y="84" font-family="{font_sans}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">ТРЕНД ПОСЛЕДНИХ ПРОГОНОВ</text>
  {"".join(bars)}
  {trend_svg}
</svg>
'''


def compute_verdict(edt: dict[str, Any], junit: dict[str, Any], timings: list[dict[str, Any]]) -> dict[str, str]:
    failed_steps = [t for t in timings if t["conclusion"] == "failure"]
    fail_tests = junit["failures"] + junit["errors"]
    reasons: list[str] = []
    if fail_tests > 0:
        reasons.append(f"{fail_tests} тест упал" if fail_tests == 1 else f"{fail_tests} тестов упало")
    if edt["errors"] > 0:
        reasons.append(f"{edt['errors']} ош. EDT")
    if failed_steps:
        reasons.append(f"шаг «{failed_steps[0]['name']}»")

    has_error = bool(reasons)
    has_warning = (edt["warnings"] > 0) or (not junit["present"] and not has_error)
    if has_error:
        detail = ", ".join(reasons[:2])
        return {"code": "fail", "emoji": "❌", "label": f"Есть ошибки: {detail}", "short": "ЕСТЬ ОШИБКИ", "color": "#B91C1C"}
    if has_warning:
        wlabel = f"Предупреждений EDT: {edt['warnings']}" if edt["warnings"] > 0 else "Тесты не запускались"
        return {"code": "warn", "emoji": "⚠️", "label": wlabel, "short": "ПРЕДУПРЕЖДЕНИЯ", "color": "#B45309"}
    return {"code": "pass", "emoji": "✅", "label": "Готово к мержу", "short": "УСПЕШНО", "color": "#0F766E"}


def sanitize_mermaid_label(text: str, max_len: int = 24) -> str:
    cleaned = re.sub(r'["`\[\]\(\)]', "", text).strip()
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1] + "…"
    return cleaned


def build_summary_markdown(
    *,
    verdict: dict[str, str],
    edt: dict[str, Any],
    junit: dict[str, Any],
    timings: list[dict[str, Any]],
    baseline: dict[str, Any] | None,
    meta: dict[str, str],
    log_tail: str,
    screenshots: list[dict[str, Any]],
    screenshot_pairs: list[dict[str, Any]] | None = None,
    changed_forms: list[str] | None = None,
    history: list[dict[str, Any]] | None = None,
    controls: dict[str, Any] | None = None,
    is_pr_comment: bool = False,
) -> str:
    lines: list[str] = []
    if is_pr_comment:
        lines.append(COMMENT_MARKER)

    preview_base = (meta.get("preview_base_url") or "").rstrip("/")
    v_tag = meta["run_id"][:24] if meta.get("run_id") else (meta.get("sha") or "latest")[:8]
    release_label = controls["release_verdict"] if controls else verdict["short"]
    title = (
        f"1C Benchmark CI — Control Audit: **{release_label}**"
        if not is_pr_comment
        else f"1C Benchmark CI — Аудит PR: **{release_label}**"
    )
    lines.append(f"## {title}")
    lines.append("")

    meta_chips: list[str] = []
    eff_scope = meta.get("effective_scope") or meta.get("scope")
    if eff_scope:
        meta_chips.append(f"**Профиль:** `{eff_scope}`")
    if meta.get("v8_ver"):
        meta_chips.append(f"**Платформа:** `{meta['v8_ver']}`")
    if junit["properties"].get("ВерсияТестовогоДвижка"):
        meta_chips.append(f"**YAxUnit:** `{junit['properties']['ВерсияТестовогоДвижка']}`")
    if meta.get("sha"):
        meta_chips.append(f"**SHA:** `{meta['sha'][:8]}`")
    if meta.get("run_url"):
        meta_chips.append(f"[Логи запуска]({meta['run_url']})")
    if meta_chips:
        lines.append(" · ".join(meta_chips))
        lines.append("")

    # Visual Executive Scorecard SVG (when published to ci-previews)
    if preview_base and controls:
        sc_url = _preview_img_url(preview_base, "board-scorecard.svg", v_tag)
        lines.append(f"![1C Benchmark CI Executive Scorecard]({sc_url})")
        lines.append("")

    total_step_time = sum(t["seconds"] for t in timings)
    base_total_time = baseline.get("total_step_time_s") if baseline else None
    cache_text = "miss"
    if meta.get("ib_cache_hit") == "true":
        cache_text = "IB hit"
    elif meta.get("xml_cache_hit") == "true":
        cache_text = "XML hit"

    # Control Objectives Matrix (always visible, goal-driven Big4 layout)
    if controls:
        lines.append("### Матрица целей контроля (`CO-01..CO-06`)")
        lines.append("")
        lines.append("| ID | Цель контроля | Статус | Ключевая метрика | Вывод аудитора |")
        lines.append("|---|---|---|---|---|")
        for it in controls["items"]:
            st = it["status"]
            st_badge = f"**{st}**"
            lines.append(
                f"| `{it['id']}` | {it['domain']} | {st_badge} | `{it['metric']}` | {it['reason']} |"
            )
        lines.append("")
        if controls["blockers"]:
            heading = "**Блокирует релиз:** " if controls["release_verdict"] == "BLOCKED" else "**Примечания к решению:** "
            lines.append("> " + heading + "; ".join(controls["blockers"][:4]))
            lines.append("")
    else:
        # Legacy fallback table
        edt_detail = f"`{edt['errors']}` ошибок · `{edt['warnings']}` warn · `{edt['minor_info']}` minor/info"
        lines.append("| Контур | Статус | Детали | Время |")
        lines.append("|---|---|---|---|")
        lines.append(f"| EDT Validate | `{verdict['short']}` | {edt_detail} | — |")
        lines.append(f"| Кэш сборки / ИБ | `{cache_text}` | Дельта vs baseline: `{fmt_delta(total_step_time, base_total_time)}` | `{fmt_duration(total_step_time)}` |")
        lines.append("")

    # Preserve exact EDT delta wording for quick scanning & test compatibility
    edt_delta_line = f"**EDT:** `{edt['errors']}` ошибок · `{edt['warnings']}` warn · `{edt['minor_info']}` minor/info"
    if edt.get("has_baseline"):
        edt_delta_line += f" (**+{edt['new_count']} новых** / `-{edt['resolved_count']}` закрыто vs `main`)"
    elif edt["in_changed_count"]:
        edt_delta_line += f" (**{edt['in_changed_count']}** в изменённых файлах)"
    lines.append(f"{edt_delta_line} · **Кэш:** `{cache_text}` · **Время:** `{fmt_duration(total_step_time)}` (дельта: `{fmt_delta(total_step_time, base_total_time)}`)")
    lines.append("")

    # Failed tests block (always hoisted immediately after executive matrix!)
    failed_cases = [c for c in junit["cases"] if c["status"] in ("failed", "error")]
    if failed_cases:
        lines.append(f"### CO-03 · Упавшие тесты ({len(failed_cases)})")
        for c in failed_cases[:15]:
            lines.append(f"- **`{c['suite']}` → `{c['name']}`** (`{c['time_s']}s`)")
            snippet = (c["message"] or c["detail"] or "").splitlines()[:3]
            if snippet:
                lines.append("  > " + " / ".join(s.strip() for s in snippet if s.strip()))
        if len(failed_cases) > 15:
            lines.append(f"- …и ещё {len(failed_cases) - 15} (см. артефакт `ci-html-report`).")
        lines.append("")

    # CO-04: Form opening screenshots — ALWAYS VISIBLE (no <details> hiding!) in BOTH summary.md and pr-comment.md
    ordered_previews = _select_ordered_form_previews(screenshots, screenshot_pairs)
    if preview_base and ordered_previews:
        lines.append("### CO-04 · Результаты открытия формы")
        lines.append("")
        primary = ordered_previews[:4]
        if len(primary) == 1:
            nm = primary[0]
            lines.append(f"**`{nm}`**")
            lines.append(f"![{nm}]({_preview_img_url(preview_base, nm, v_tag)})")
        else:
            # 2-column visual gallery directly rendered in GitHub Markdown
            lines.append("| Экран | Экран |")
            lines.append("|---|---|")
            for i in range(0, len(primary), 2):
                left = primary[i]
                left_cell = f"**`{left}`**<br>![{left}]({_preview_img_url(preview_base, left, v_tag)})"
                if i + 1 < len(primary):
                    right = primary[i + 1]
                    right_cell = f"**`{right}`**<br>![{right}]({_preview_img_url(preview_base, right, v_tag)})"
                else:
                    right_cell = "—"
                lines.append(f"| {left_cell} | {right_cell} |")
        lines.append("")
        extra = ordered_previews[4:]
        if extra:
            lines.append(f"<details><summary>Дополнительные кадры формы ({len(extra)})</summary>")
            lines.append("")
            for nm in extra:
                lines.append(f"**`{nm}`**")
                lines.append(f"![{nm}]({_preview_img_url(preview_base, nm, v_tag)})")
                lines.append("")
            lines.append("</details>")
            lines.append("")
    elif screenshots and not is_pr_comment:
        lines.append(f"### CO-04 · Скриншоты формы ({len(screenshots)})")
        names = ", ".join(f"`{s['name']}` ({s['size_kb']} KB)" for s in screenshots)
        lines.append(f"Встроены в интерактивный дашборд `report.html` (артефакт `ci-html-report`): {names}.")
        lines.append("")

    # Before/After visual comparison table (when form or baseline changed)
    if screenshot_pairs or changed_forms:
        lines.append("### Сравнение форм (Было / Стало)")
        if changed_forms:
            forms_txt = ", ".join(f"`{Path(f).name}`" for f in changed_forms[:8])
            lines.append(f"Изменены файлы форм (`{len(changed_forms)}`): {forms_txt}")
        if screenshot_pairs:
            status_map = {"changed": "изменился", "unchanged": "без изменений", "added": "добавлен", "removed": "удалён"}
            lines.append("")
            lines.append("| Экран | Статус | SHA (было → стало) |")
            lines.append("|---|---|---|")
            for p in screenshot_pairs:
                b_sha = f"`{p['before']['sha256']}`" if p.get("before") else "—"
                a_sha = f"`{p['after']['sha256']}`" if p.get("after") else "—"
                lines.append(f"| `{p['name']}` | {status_map.get(p['status'], p['status'])} | {b_sha} → {a_sha} |")
            lines.append("")
            lines.append("*Интерактивный слайдер «Было / Стало» и режим Side-by-side доступны внутри `report.html`.*")
        lines.append("")

    # Hang / error log tail (always open when failure/hang)
    hang_shot = any("hang" in s["name"].lower() for s in screenshots)
    if (log_tail and verdict["code"] == "fail") or hang_shot:
        lines.append("<details open><summary>Диагностика сбоя / зависания</summary>")
        lines.append("")
        if hang_shot:
            lines.append("> Снят скриншот зависшего окна 1С (`screen-1c-hang.png` в артефакте `1c-windows-reports` и внутри `report.html`).")
            lines.append("")
        if log_tail:
            lines.append("```text")
            lines.append(log_tail)
            lines.append("```")
        lines.append("</details>")
        lines.append("")

    # Visual Exhibit Boards (matrix + pipeline waterfall) when published to ci-previews
    if preview_base and not is_pr_comment:
        mx_url = _preview_img_url(preview_base, "board-matrix.svg", v_tag)
        tl_url = _preview_img_url(preview_base, "board-timeline.svg", v_tag)
        lines.append(f"![Control Objectives Audit Matrix]({mx_url})")
        lines.append("")
        lines.append(f"![CI Pipeline Timeline and Trend]({tl_url})")
        lines.append("")

    has_perf_blocks = bool(timings or (history and len(history) >= 2) or junit["cases"])
    if is_pr_comment and has_perf_blocks:
        lines.append("<details><summary>Таймлайн шагов, тренд и медленные тесты (CO-05)</summary>")
        lines.append("")

    if timings:
        top_steps = sorted([t for t in timings if t["seconds"] >= 1], key=lambda x: -x["seconds"])[:8]
        if top_steps:
            total_s = sum(t["seconds"] for t in timings) or 1.0
            max_s = max(t["seconds"] for t in top_steps) or 1.0
            lines.append(f"### CO-05 · Таймлайн шагов ({fmt_duration(total_s)})")
            lines.append("| Шаг | Время | Доля | |")
            lines.append("|---|---:|---:|---|")
            for t in top_steps:
                pct = (t["seconds"] / total_s) * 100.0
                pct_txt = "<1%" if pct < 1.0 else f"{pct:.0f}%"
                blocks = int(round((t["seconds"] / max_s) * 20))
                bar = ("█" * blocks) if blocks > 0 else "▏"
                name = t["name"].replace("|", "\\|")
                lines.append(f"| {name} | `{t['seconds']:.0f}s` | `{pct_txt}` | `{bar}` |")
            lines.append("")

    if history and len(history) >= 2:
        tail_hist = history[-12:]
        h_labels = ", ".join(f'"{sanitize_mermaid_label(str(h.get("sha", "")), 8)}"' for h in tail_hist)
        h_vals = ", ".join(str(int(round(float(h.get("total_step_time_s", 0) or 0)))) for h in tail_hist)
        h_max = max(int(round(float(h.get("total_step_time_s", 0) or 0))) for h in tail_hist) + 10
        lines.append(f"### Тренд времени CI (последние {len(tail_hist)} прогонов)")
        lines.append("```mermaid")
        lines.append("xychart-beta")
        lines.append('    title "Полное время прогона (сек)"')
        lines.append(f"    x-axis [{h_labels}]")
        lines.append(f'    y-axis "сек" 0 --> {h_max}')
        lines.append(f"    line [{h_vals}]")
        lines.append("```")
        lines.append("")

    if junit["cases"]:
        slow = sorted(junit["cases"], key=lambda x: -x["time_s"])[:5]
        base_case_map: dict[str, float] = (baseline or {}).get("case_times", {}) or {}
        lines.append("### Топ-5 самых медленных тестов")
        lines.append("| Тест | Контекст | Время | vs baseline |")
        lines.append("|---|---|---|---|")
        for c in slow:
            key = c["classname"] or c["name"]
            prev = base_case_map.get(key)
            lines.append(
                f"| `{c['name']}` | {c['context'] or '—'} | `{c['time_s']:.2f}s` | {fmt_delta(c['time_s'], prev)} |"
            )
        lines.append("")

    if is_pr_comment and has_perf_blocks:
        lines.append("</details>")
        lines.append("")

    # EDT Diagnostics summary (CO-01 evidence)
    if edt["total"] > 0:
        limit = 10 if is_pr_comment else 25
        lines.append(f"<details><summary>CO-01 · Диагностика EDT ({edt['total']} всего · {edt['errors']} ошибок · {edt['warnings']} warn)</summary>")
        lines.append("")
        lines.append("| Уровень | Проект | Объект | Строка | Правило | Сообщение |")
        lines.append("|---|---|---|---|---|---|")
        for item in edt["items"][:limit]:
            if item.get("diff_status") == "new":
                mark = "[NEW] "
            elif item.get("in_changed"):
                mark = "[CHG] "
            else:
                mark = ""
            msg = item["message"].replace("|", "\\|").replace("\n", " ")
            if len(msg) > 100:
                msg = msg[:99] + "…"
            line_txt = str(item["line"]) if item["line"] is not None else "—"
            lines.append(
                f"| {mark}`{item['severity']}` | `{item['project']}` | `{item['object']}` | {line_txt} | `{item['rule_id']}` | {msg} |"
            )
        if edt["total"] > limit:
            lines.append(f"\n*Показаны первые {limit} из {edt['total']}. Полный интерактивный список — в артефакте `ci-html-report` (`report.html`).*")
        lines.append("")
        lines.append("</details>")
        lines.append("")

    lines.append("---")
    if meta.get("report_url"):
        lines.append(
            f"**Интерактивный дашборд:** [Открыть live-версию `report.html`]({meta['report_url']}) "
            "или скачать артефакт **`ci-html-report`**."
        )
    else:
        lines.append(
            "**Интерактивный дашборд:** скачай артефакт **`ci-html-report`** (`report.html`) — "
            "там матрица контролей, SVG-графики, поиск по тестам, фильтр EDT и галерея скриншотов."
        )
    return "\n".join(lines) + "\n"


def _svg_donut(passed: int, failed: int, errors: int, skipped: int) -> str:
    total = passed + failed + errors + skipped
    r = 52
    cx = cy = 70
    circ = 2 * 3.141592653589793 * r
    if total == 0:
        return (
            f'<svg viewBox="0 0 140 140" class="donut">'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="var(--border)" stroke-width="14"/>'
            f'<text x="{cx}" y="{cy+6}" text-anchor="middle" class="donut-pct">—</text>'
            f'</svg>'
        )

    segments = [
        (passed, "var(--pass)"),
        (failed, "var(--fail)"),
        (errors, "var(--warn)"),
        (skipped, "var(--muted)"),
    ]
    non_zero = sum(1 for c, _ in segments if c > 0)
    gap = 2.0 if non_zero > 1 else 0.0
    offset = 0.0
    circles = [f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="var(--surface-2)" stroke-width="14"/>']
    for count, color in segments:
        if count <= 0:
            continue
        raw_dash = (count / total) * circ
        dash = max(1.0, raw_dash - gap)
        circles.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="14" '
            f'stroke-dasharray="{dash:.2f} {circ:.2f}" stroke-dashoffset="{-offset:.2f}" '
            f'transform="rotate(-90 {cx} {cy})"/>'
        )
        offset += raw_dash
    pct = int(round((passed / total) * 100))
    return (
        f'<svg viewBox="0 0 140 140" class="donut">'
        + "".join(circles)
        + f'<text x="{cx}" y="{cy+4}" text-anchor="middle" class="donut-pct">{pct}%</text>'
        + f'<text x="{cx}" y="{cy+21}" text-anchor="middle" class="donut-sub">{passed} из {total}</text>'
        + "</svg>"
    )


def _svg_bars(rows: list[tuple[str, float, str]], show_share: bool = False) -> str:
    if not rows:
        return '<div class="empty-note">Нет данных для графика</div>'
    max_val = max(v for _, v, _ in rows) or 1.0
    total_val = sum(v for _, v, _ in rows) or 1.0
    items_html = []
    for label, val, color in rows:
        pct = max(1.5, (val / max_val) * 100.0)
        val_txt = f"{val:.2f}с" if val < 1.0 else f"{val:.1f}с"
        share_txt = f'<span class="bar-share">{int(round(val / total_val * 100))}%</span>' if show_share else ""
        items_html.append(
            '<div class="bar-row">'
            f'<div class="bar-label" title="{html.escape(label)}">{html.escape(label)}</div>'
            '<div class="bar-track">'
            f'<div class="bar-fill" style="width:{pct:.1f}%;background:{color}"></div>'
            "</div>"
            f'<div class="bar-val">{val_txt}{share_txt}</div>'
            "</div>"
        )
    return '<div class="bars">' + "".join(items_html) + "</div>"


def _svg_trend(history: list[dict[str, Any]]) -> str:
    if len(history) < 2:
        return '<div class="empty-note">Для графика тренда нужно минимум 2 прогона (история копится в metrics-history.json).</div>'
    pts = history[-20:]
    w, h, pad_l, pad_r, pad_t, pad_b = 860, 186, 48, 92, 26, 30
    vals = [float(x.get("total_step_time_s", 0) or 0) for x in pts]
    vmax = max(vals) or 1.0
    vmax_nice = max(10.0, vmax * 1.18)
    avg_val = sum(vals) / len(vals)
    avg_y = pad_t + (1.0 - (avg_val / vmax_nice)) * (h - pad_t - pad_b)
    mid_val = vmax_nice / 2.0
    mid_y = pad_t + (h - pad_t - pad_b) / 2.0
    x_span = max(1, len(pts) - 1)
    coords = []
    for i, v in enumerate(vals):
        cx = pad_l + (i / x_span) * (w - pad_l - pad_r)
        cy = pad_t + (1.0 - (v / vmax_nice)) * (h - pad_t - pad_b)
        coords.append((cx, cy, v, str(pts[i].get("sha", ""))))
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _, _ in coords)
    area = f"{coords[0][0]:.1f},{h - pad_b} " + poly + f" {coords[-1][0]:.1f},{h - pad_b}"
    dots_list = []
    for idx, (x, y, v, sha) in enumerate(coords):
        is_last = idx == len(coords) - 1
        if is_last:
            dots_list.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="var(--surface)" stroke="var(--accent)" stroke-width="2"/>'
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="var(--accent)"><title>{html.escape(sha)}: {v:.1f}с (текущий)</title></circle>'
                f'<text x="{x:.1f}" y="{max(14, y - 12):.1f}" text-anchor="middle" class="trend-callout">{int(round(v))}с</text>'
            )
        else:
            dots_list.append(
                f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="var(--accent)"><title>{html.escape(sha)}: {v:.1f}с</title></circle>'
            )
    labels = "".join(
        f'<text x="{x:.1f}" y="{h - 8}" text-anchor="middle" class="trend-lbl">{html.escape(sha[:7])}</text>'
        for idx, (x, _, _, sha) in enumerate(coords)
        if idx == 0 or idx == len(coords) - 1 or len(coords) <= 8 or idx % 3 == 0
    )
    return (
        f'<svg viewBox="0 0 {w} {h}" class="trend-svg">'
        '<defs><linearGradient id="trendGrad" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#0055a4" stop-opacity="0.16"/>'
        '<stop offset="100%" stop-color="#0055a4" stop-opacity="0.0"/>'
        '</linearGradient></defs>'
        f'<line x1="{pad_l}" y1="{h - pad_b}" x2="{w - pad_r}" y2="{h - pad_b}" stroke="var(--border)"/>'
        f'<line x1="{pad_l}" y1="{mid_y:.1f}" x2="{w - pad_r}" y2="{mid_y:.1f}" stroke="var(--border)" stroke-dasharray="2 4"/>'
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{w - pad_r}" y2="{pad_t}" stroke="var(--border)" stroke-dasharray="2 4"/>'
        f'<line x1="{pad_l}" y1="{avg_y:.1f}" x2="{w - pad_r}" y2="{avg_y:.1f}" stroke="var(--muted)" stroke-width="1" stroke-dasharray="5 3"/>'
        f'<text x="{w - pad_r + 6}" y="{avg_y + 3:.1f}" class="trend-lbl">средн. {int(round(avg_val))}с</text>'
        f'<text x="{pad_l - 8}" y="{pad_t + 4}" text-anchor="end" class="trend-lbl">{int(round(vmax_nice))}с</text>'
        f'<text x="{pad_l - 8}" y="{mid_y + 4:.1f}" text-anchor="end" class="trend-lbl">{int(round(mid_val))}с</text>'
        f'<text x="{pad_l - 8}" y="{h - pad_b + 3}" text-anchor="end" class="trend-lbl">0с</text>'
        f'<polygon points="{area}" fill="url(#trendGrad)"/>'
        f'<polyline points="{poly}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="miter" stroke-linecap="square"/>'
        + "".join(dots_list) + labels + "</svg>"
    )


def build_html_report(
    *,
    verdict: dict[str, str],
    edt: dict[str, Any],
    junit: dict[str, Any],
    timings: list[dict[str, Any]],
    baseline: dict[str, Any] | None,
    meta: dict[str, str],
    log_tail: str,
    screenshots: list[dict[str, Any]],
    screenshot_pairs: list[dict[str, Any]] | None = None,
    changed_forms: list[str] | None = None,
    history: list[dict[str, Any]] | None = None,
    controls: dict[str, Any] | None = None,
) -> str:
    generated_at = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    controls_html = ""
    if controls:
        c_rows = []
        for it in controls["items"]:
            st = AUDIT_STATUS_STYLE.get(it["status"], AUDIT_STATUS_STYLE["NOT VERIFIED"])
            c_rows.append(
                f"<tr>"
                f"<td class=\"mono\"><b>{html.escape(it['id'])}</b></td>"
                f"<td>{html.escape(it['domain'])}</td>"
                f"<td class=\"muted\">{html.escape(it['source'])}</td>"
                f"<td><span class=\"badge\" style=\"background:{st['bg']};color:{st['fg']};border:1px solid {st['border']}\">{html.escape(st['label'])}</span></td>"
                f"<td class=\"mono\">{html.escape(it['metric'])}</td>"
                f"<td>{html.escape(it['reason'])}</td>"
                f"</tr>"
            )
        controls_html = (
            '<section class="exhibit" id="controls">'
            '<div class="exhibit-head"><div><div class="kicker">EXHIBIT 00 · CONTROL OBJECTIVES MATRIX</div>'
            '<h2>Матрица целей контроля и доказательств</h2></div>'
            f'<div class="badge" style="background:{controls["verdict_bg"]};color:{controls["verdict_color"]};border:1px solid {controls["verdict_color"]}">{html.escape(controls["release_verdict"])}</div></div>'
            '<div class="table-wrap"><table><thead><tr>'
            '<th>ID</th><th>Цель контроля</th><th>Источник</th><th>Статус</th><th>Метрика</th><th>Вывод аудитора</th>'
            '</tr></thead><tbody>' + "".join(c_rows) + '</tbody></table></div>'
            '</section>'
        )
    total_step_time = sum(t["seconds"] for t in timings)
    base_total_time = baseline.get("total_step_time_s") if baseline else None
    cache_label = "IB cache hit" if meta.get("ib_cache_hit") == "true" else ("XML cache hit" if meta.get("xml_cache_hit") == "true" else "Cold run")

    donut_svg = _svg_donut(junit["passed"], junit["failures"], junit["errors"], junit["skipped"])

    step_bar_rows = [
        (
            t["name"],
            float(t["seconds"]),
            "var(--pass)" if t["conclusion"] == "success" else ("var(--fail)" if t["conclusion"] == "failure" else "var(--muted)"),
        )
        for t in timings
        if t["seconds"] >= 0.5
    ][:12]
    step_bars_html = _svg_bars(step_bar_rows, show_share=True)

    slow_cases = sorted(junit["cases"], key=lambda x: -x["time_s"])[:8]
    slow_bar_rows = [
        (
            c["name"],
            float(c["time_s"]),
            "var(--fail)" if c["status"] in ("failed", "error") else ("var(--warn)" if c["time_s"] >= 5 else "var(--accent)"),
        )
        for c in slow_cases
    ]
    slow_bars_html = _svg_bars(slow_bar_rows)

    # Embedded JSON for interactive tables (safely escaped for <script>)
    edt_embedded_limit = 500
    edt_embedded = edt["items"][:edt_embedded_limit]
    edt_truncated_note = (
        f'<div class="empty-note" style="margin-bottom:10px">В таблице показаны первые {edt_embedded_limit} из {edt["total"]} '
        f'(сортировка по критичности и изменённым файлам). Полный список — в TSV-артефактах.</div>'
        if edt["total"] > edt_embedded_limit
        else ""
    )
    payload = {
        "cases": junit["cases"],
        "edt": edt_embedded,
        "screenshots": [
            {"name": s["name"], "label": s["label"], "size_kb": s["size_kb"], "data_uri": s["data_uri"]}
            for s in screenshots
        ],
    }
    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    meta_items: list[str] = []
    prop_labels = [
        ("ВерсияПлатформы", "Платформа"),
        ("ВерсияКонфигурации", "Конфигурация"),
        ("ВерсияТестовогоДвижка", "YAxUnit"),
        ("ОперационнаяСистемаКлиент", "ОС"),
    ]
    for key, label in prop_labels:
        val = junit["properties"].get(key)
        if val:
            meta_items.append(f'{label}: <b>{html.escape(val)}</b>')
    if meta.get("scope"):
        meta_items.append(f'Профиль: <b>{html.escape(meta["scope"])}</b>')
    if meta.get("branch"):
        meta_items.append(f'Ветка: <b>{html.escape(meta["branch"])}</b>')
    if meta.get("sha"):
        meta_items.append(f'Коммит: <b class="mono">{html.escape(meta["sha"][:8])}</b>')
    cache_short = "IB hit" if meta.get("ib_cache_hit") == "true" else ("XML hit" if meta.get("xml_cache_hit") == "true" else "холодный запуск")
    meta_items.append(f'Кэш: <b>{html.escape(cache_short)}</b>')
    meta_line_html = " <span class=\"meta-sep\">·</span> ".join(meta_items)

    # Hoisted failures panel ("Что упало") right under Executive Summary
    failed_cases = [c for c in junit["cases"] if c["status"] in ("failed", "error")]
    failed_steps = [t for t in timings if t["conclusion"] == "failure"]
    fail_panel = ""
    if failed_cases or failed_steps:
        f_items = []
        for fc in failed_cases[:8]:
            msg = html.escape((fc["message"] or fc["detail"] or "").strip()[:260])
            msg_html = f'<div class="fail-msg">{msg}</div>' if msg else ""
            f_items.append(
                f'<li><span class="badge b-failed">УПАЛ</span> '
                f'<span class="mono"><b>{html.escape(fc["name"])}</b></span> '
                f'<span class="fail-suite">({html.escape(fc["suite"])} · {fc["time_s"]:.1f}с)</span>{msg_html}</li>'
            )
        for fs in failed_steps[:5]:
            f_items.append(
                f'<li><span class="badge b-error">ШАГ</span> '
                f'<b>{html.escape(fs["name"])}</b> <span class="fail-suite">({fs["seconds"]:.1f}с)</span></li>'
            )
        fail_panel = (
            '<section class="fail-panel">'
            '<div class="fail-head"><span class="kicker-fail">ТРЕБУЕТ ВНИМАНИЯ</span>'
            '<h2>Что упало в этом прогоне</h2></div>'
            f'<ul class="fail-list">{"".join(f_items)}</ul>'
            '</section>'
        )

    # Executive Summary ("Коротко за 5 секунд")
    summary_bullets = []
    if verdict["code"] == "fail":
        summary_bullets.append(f'<b>Итог:</b> {html.escape(verdict["label"])} — разберите выделенные пункты перед мержем.')
    elif verdict["code"] == "warn":
        summary_bullets.append(f'<b>Итог:</b> критических сбоев нет, есть предупреждения ({html.escape(verdict["label"])}).')
    else:
        summary_bullets.append('<b>Итог:</b> все проверки пройдены успешно, критических замечаний EDT нет.')
    if edt.get("has_baseline"):
        summary_bullets.append(
            f'<b>Изменения к main:</b> EDT <b>+{edt["new_count"]}</b> новых / <b>-{edt["resolved_count"]}</b> закрыто; '
            f'время CI: <b>{html.escape(fmt_delta(total_step_time, base_total_time))}</b>.'
        )
    elif base_total_time is not None:
        summary_bullets.append(f'<b>Динамика времени:</b> {html.escape(fmt_delta(total_step_time, base_total_time))} относительно baseline.')
    if slow_cases:
        top_s = slow_cases[0]
        summary_bullets.append(
            f'<b>Самый долгий тест:</b> <span class="mono">{html.escape(top_s["name"])}</span> ({top_s["time_s"]:.1f}с).'
        )
    exec_summary_html = (
        '<section class="exec-strip">'
        '<div class="exec-title">КОРОТКО ЗА 5 СЕКУНД</div>'
        '<ul>' + "".join(f'<li>{b}</li>' for b in summary_bullets) + '</ul>'
        '</section>'
    )

    # Dynamic Gartner / McKinsey action titles
    total_tests = junit["total"]
    fail_total = junit["failures"] + junit["errors"]
    if total_tests > 0:
        donut_title = f'Прошли {junit["passed"]} из {total_tests} тестов ({int(round(junit["passed"]/total_tests*100))}%)'
        if fail_total:
            donut_title += f' — {fail_total} упало'
    else:
        donut_title = "Тесты YAxUnit не запускались"
    if slow_cases:
        slow_title = f'Медленнее всех: {slow_cases[0]["name"]} ({slow_cases[0]["time_s"]:.1f}с)'
    else:
        slow_title = "Данных по времени тестов нет"
    if step_bar_rows:
        top_st = max(step_bar_rows, key=lambda x: x[1])
        top_st_pct = int(round(top_st[1] / (sum(x[1] for x in step_bar_rows) or 1.0) * 100))
        steps_title = f'Основное время занял шаг «{top_st[0]}» ({top_st_pct}%)'
    else:
        steps_title = "Длительность шагов CI"

    trend_title = "Динамика времени прогона"
    if history and len(history) >= 2:
        first_v = float(history[-min(len(history), 20)].get("total_step_time_s", 0) or 0)
        last_v = float(history[-1].get("total_step_time_s", 0) or 0)
        if first_v > 0:
            dpct = int(round((last_v - first_v) / first_v * 100))
            if abs(dpct) < 5:
                trend_title = f'Время прогона стабильно за последние {min(len(history), 20)} запусков'
            elif dpct > 0:
                trend_title = f'Время прогона выросло на {dpct}% за последние {min(len(history), 20)} запусков'
            else:
                trend_title = f'Время прогона снизилось на {abs(dpct)}% за последние {min(len(history), 20)} запусков'

    log_section = ""
    if log_tail:
        log_section = (
            '<section class="card">'
            '<div class="card-head"><h2>Лог выполнения (последние строки)</h2></div>'
            f'<pre class="log-box">{html.escape(log_tail)}</pre>'
            "</section>"
        )

    compare_section = ""
    if screenshot_pairs:
        pair_cards = []
        status_labels = {
            "changed": ("Изменился", "b-WARNING"),
            "unchanged": ("Без изменений", "b-INFO"),
            "added": ("Добавлен", "b-passed"),
            "removed": ("Удалён", "b-failed"),
        }
        for idx, p in enumerate(screenshot_pairs):
            label_txt, badge_cls = status_labels.get(p["status"], (p["status"], "b-INFO"))
            b = p.get("before")
            a = p.get("after")
            b_uri = b["data_uri"] if b and b.get("data_uri") else ""
            a_uri = a["data_uri"] if a and a.get("data_uri") else ""
            if b_uri and a_uri:
                inner = (
                    f'<div class="ba-slider" data-ba="{idx}">'
                    f'<img class="ba-after" src="{a_uri}" alt="Стало {html.escape(p["name"])}"/>'
                    f'<div class="ba-before-wrap"><img class="ba-before" src="{b_uri}" alt="Было {html.escape(p["name"])}"/></div>'
                    '<div class="ba-handle" aria-hidden="true"><span>⇄</span></div>'
                    '<input class="ba-range" type="range" min="0" max="100" value="50" aria-label="Сравнение Было и Стало"/>'
                    '<span class="ba-tag ba-tag-l">БЫЛО</span><span class="ba-tag ba-tag-r">СТАЛО</span>'
                    "</div>"
                    '<div class="ba-sbs" hidden>'
                    f'<figure><img src="{b_uri}" alt="Было"/><figcaption>Было ({b["sha256"]})</figcaption></figure>'
                    f'<figure><img src="{a_uri}" alt="Стало"/><figcaption>Стало ({a["sha256"]})</figcaption></figure>'
                    "</div>"
                )
            elif a_uri:
                inner = f'<div class="ba-single"><img src="{a_uri}" alt="Добавлен {html.escape(p["name"])}"/></div>'
            elif b_uri:
                inner = f'<div class="ba-single"><img src="{b_uri}" alt="Удалён {html.escape(p["name"])}"/></div>'
            else:
                inner = '<div class="empty-note">Изображение превышает лимит встраивания</div>'
            pair_cards.append(
                '<div class="pair-card">'
                f'<div class="pair-head"><span class="mono">{html.escape(p["name"])}</span>'
                f'<span class="badge {badge_cls}">{label_txt}</span></div>'
                f"{inner}"
                "</div>"
            )
        forms_note = ""
        if changed_forms:
            forms_note = f'<div class="empty-note" style="margin-bottom:10px">Затронуто форм в PR: <b>{len(changed_forms)}</b> ({html.escape(", ".join(Path(f).name for f in changed_forms[:5]))})</div>'
        compare_section = (
            '<section class="card">'
            '<div class="card-head"><h2>Сравнение форм: Было / Стало</h2>'
            '<div class="toolbar">'
            '<button class="pill active" data-bamode="slider">Слайдер</button>'
            '<button class="pill" data-bamode="sbs">Рядом</button>'
            "</div></div>"
            f"{forms_note}"
            f'<div class="pairs-grid">{"".join(pair_cards)}</div>'
            "</section>"
        )

    trend_section = ""
    if history:
        trend_svg = _svg_trend(history)
        trend_section = (
            '<section class="exhibit">'
            '<div class="exhibit-head"><div><div class="kicker">СХЕМА 04 · ИСТОРИЯ ПРОГОНОВ</div>'
            f'<h2>{html.escape(trend_title)}</h2></div></div>'
            f"{trend_svg}"
            "</section>"
        )

    shots_section = ""
    if screenshots:
        cards = []
        for s in screenshots:
            if s["data_uri"]:
                cards.append(
                    '<figure class="shot-card">'
                    f'<img src="{s["data_uri"]}" alt="{html.escape(s["name"])}" loading="lazy"/>'
                    f'<figcaption>{html.escape(s["label"])} <span>{s["size_kb"]} KB</span></figcaption>'
                    "</figure>"
                )
        if cards:
            shots_section = (
                '<section class="exhibit">'
                '<div class="exhibit-head"><div><div class="kicker">ПРИЛОЖЕНИЕ · ЭКРАНЫ</div>'
                '<h2>Скриншоты интерфейса</h2></div></div>'
                f'<div class="shots-grid">{"".join(cards)}</div>'
                "</section>"
            )

    pass_rate = f'{(junit["passed"] / junit["total"] * 100):.0f}%' if junit["total"] else "—"
    if edt.get("has_baseline"):
        kpi4_label = "Изменения vs main"
        kpi4_val = f'+{edt["new_count"]} / -{edt["resolved_count"]}'
        kpi4_note = "новые / закрытые замечания EDT"
    elif changed_forms:
        kpi4_label = "Затронуто форм"
        kpi4_val = str(len(changed_forms))
        kpi4_note = "форм изменено в этом PR"
    else:
        kpi4_label = "Время YAxUnit"
        kpi4_val = fmt_duration(junit["time_s"])
        kpi4_note = f'кэш: {cache_short}'

    # Breakdown rows for donut (FT/McKinsey style)
    def _share(n: int) -> str:
        return f"{int(round(n / total_tests * 100))}%" if total_tests else "0%"

    donut_legend_html = (
        '<div class="ft-legend">'
        f'<div class="ft-row"><span class="ft-bar" style="background:var(--pass)"></span><span class="ft-lbl">Прошли</span><span class="ft-num">{junit["passed"]}</span><span class="ft-pct">{_share(junit["passed"])}</span></div>'
        f'<div class="ft-row"><span class="ft-bar" style="background:var(--fail)"></span><span class="ft-lbl">Упали</span><span class="ft-num">{junit["failures"]}</span><span class="ft-pct">{_share(junit["failures"])}</span></div>'
        f'<div class="ft-row"><span class="ft-bar" style="background:var(--warn)"></span><span class="ft-lbl">Ошибки</span><span class="ft-num">{junit["errors"]}</span><span class="ft-pct">{_share(junit["errors"])}</span></div>'
        f'<div class="ft-row"><span class="ft-bar" style="background:var(--muted)"></span><span class="ft-lbl">Пропущены</span><span class="ft-num">{junit["skipped"]}</span><span class="ft-pct">{_share(junit["skipped"])}</span></div>'
        '</div>'
    )

    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>1C Benchmark CI Report</title>
<style>
:root {{
  --bg: #ffffff;
  --surface: #ffffff;
  --surface-2: #f6f8fa;
  --border: #d6dce5;
  --border-strong: #071e3d;
  --navy: #071e3d;
  --text: #0f172a;
  --body: #334155;
  --muted: #64748b;
  --accent: #0055a4;
  --pass: #0f766e;
  --warn: #b45309;
  --fail: #b91c1c;
  --fail-bg: #fef2f2;
}}
:root[data-theme="dark"] {{
  --bg: #071426;
  --surface: #0b1e36;
  --surface-2: #0f2744;
  --border: #1e3a5f;
  --border-strong: #7fb3e0;
  --navy: #e2ecf7;
  --text: #f1f5f9;
  --body: #cbd5e1;
  --muted: #8aa3be;
  --accent: #38bdf8;
  --pass: #2dd4bf;
  --warn: #fbbf24;
  --fail: #f87171;
  --fail-bg: #2a1215;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; padding: 0 28px 64px;
  font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: var(--bg); color: var(--text);
  border-top: 5px solid var(--border-strong);
  -webkit-font-smoothing: antialiased;
}}
.wrap {{ max-width: 1180px; margin: 0 auto; display: flex; flex-direction: column; gap: 28px; padding-top: 30px; }}
.hero {{
  border-bottom: 2px solid var(--border-strong);
  padding: 0 0 20px;
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 18px;
}}
.hero > div:first-child {{ flex: 1 1 560px; min-width: 0; }}
.eyebrow {{
  font-size: 10px; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase;
  color: var(--accent);
}}
.eyebrow-rule {{ width: 64px; height: 2.5px; background: var(--navy); margin: 8px 0 14px; }}
.hero h1 {{
  margin: 0 0 8px; font-size: 34px; line-height: 1.12; letter-spacing: -0.02em;
  font-family: Georgia, "Times New Roman", Cambria, serif; color: var(--navy);
}}
.hero-meta {{ font-size: 12px; color: var(--muted); line-height: 1.6; }}
.hero-meta b {{ color: var(--body); font-weight: 600; }}
.meta-sep {{ margin: 0 5px; color: var(--border); }}
.hero-actions {{ display: flex; align-items: center; gap: 10px; flex-shrink: 0; }}
.theme-btn {{
  background: var(--surface-2); color: var(--body); border: 1px solid var(--border);
  padding: 7px 11px; font-size: 11px; font-weight: 600; cursor: pointer; border-radius: 2px;
  letter-spacing: 0.03em;
}}
.theme-btn:hover {{ border-color: var(--navy); color: var(--navy); }}
.verdict {{
  display: inline-flex; align-items: center; gap: 8px; white-space: nowrap;
  padding: 7px 14px; border-radius: 2px; font-weight: 700; font-size: 11px;
  letter-spacing: 0.08em; text-transform: uppercase;
  border: 1.5px solid var(--vcol); color: var(--vcol); background: var(--surface);
}}
.verdict-dot {{ width: 8px; height: 8px; background: var(--vcol); display: inline-block; }}
.verdict.v-fail {{ --vcol: var(--fail); background: var(--fail-bg); }}
.verdict.v-warn {{ --vcol: var(--warn); }}
.verdict.v-pass {{ --vcol: var(--pass); }}
.kpis {{
  display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
  border-bottom: 1px solid var(--border); padding-bottom: 22px; gap: 0;
}}
@media (max-width: 820px) {{
  .kpis {{ grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }}
  .kpi + .kpi {{ border-left: none; padding-left: 0; }}
}}
.kpi {{ padding: 2px 24px 2px 0; }}
.kpi + .kpi {{ border-left: 1px solid var(--border); padding-left: 24px; }}
.kpi-label {{
  font-size: 10px; font-weight: 700; color: var(--muted);
  text-transform: uppercase; letter-spacing: 0.1em;
}}
.kpi-val {{
  font-size: 36px; line-height: 1.08; font-weight: 700; margin: 8px 0 4px;
  font-family: Georgia, "Times New Roman", Cambria, serif; color: var(--navy);
  font-variant-numeric: tabular-nums;
}}
.kpi-note {{ font-size: 12px; color: var(--muted); }}
.exec-strip {{
  background: var(--surface-2); border-left: 4px solid var(--navy);
  padding: 14px 20px;
}}
.exec-title {{
  font-size: 10px; font-weight: 700; letter-spacing: 0.12em; color: var(--navy);
  text-transform: uppercase; margin-bottom: 8px;
}}
.exec-strip ul {{ margin: 0; padding-left: 18px; display: flex; flex-direction: column; gap: 5px; font-size: 13px; color: var(--body); }}
.fail-panel {{
  background: var(--fail-bg); border: 1px solid var(--fail); border-left: 5px solid var(--fail);
  padding: 16px 20px;
}}
.kicker-fail {{ font-size: 9.5px; font-weight: 700; letter-spacing: 0.14em; color: var(--fail); }}
.fail-head h2 {{
  margin: 4px 0 10px; font-size: 18px; font-family: Georgia, "Times New Roman", Cambria, serif;
  color: var(--fail);
}}
.fail-list {{ list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 9px; font-size: 13px; }}
.fail-suite {{ color: var(--muted); font-size: 12px; }}
.fail-msg {{ margin: 3px 0 0 56px; font-size: 12px; color: var(--body); }}
.grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 28px; }}
.exhibit, .card {{
  background: transparent; border-top: 2px solid var(--navy); padding: 14px 0 4px;
}}
.kicker {{
  font-size: 9.5px; font-weight: 700; letter-spacing: 0.13em; text-transform: uppercase;
  color: var(--accent); margin-bottom: 4px;
}}
.exhibit-head, .card-head {{
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 12px;
  margin-bottom: 16px; padding-bottom: 10px; border-bottom: 1px solid var(--border);
}}
.exhibit-head h2, .card-head h2 {{
  margin: 0; font-size: 18px; font-family: Georgia, "Times New Roman", Cambria, serif;
  color: var(--navy); letter-spacing: -0.01em;
}}
.donut-wrap {{ display: flex; align-items: center; gap: 28px; flex-wrap: wrap; padding-top: 4px; }}
.donut {{ width: 142px; height: 142px; flex-shrink: 0; }}
.donut-pct {{ fill: var(--navy); font-size: 25px; font-weight: 700; font-family: Georgia, serif; }}
.donut-sub {{ fill: var(--muted); font-size: 10.5px; }}
.ft-legend {{ flex: 1 1 180px; display: flex; flex-direction: column; }}
.ft-row {{
  display: grid; grid-template-columns: 4px 1fr auto 42px; align-items: center; gap: 10px;
  padding: 8px 0; border-bottom: 1px solid var(--border); font-size: 13px;
}}
.ft-row:last-child {{ border-bottom: none; }}
.ft-bar {{ width: 4px; height: 16px; display: block; }}
.ft-lbl {{ color: var(--body); }}
.ft-num {{ font-weight: 700; color: var(--navy); font-variant-numeric: tabular-nums; text-align: right; }}
.ft-pct {{ font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; text-align: right; }}
.bars {{ display: flex; flex-direction: column; gap: 11px; padding-top: 4px; }}
.bar-row {{ display: grid; grid-template-columns: minmax(150px, 240px) 1fr 92px; align-items: center; gap: 12px; font-size: 12px; }}
.bar-label {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--body); }}
.bar-track {{ height: 12px; background: var(--surface-2); overflow: hidden; }}
.bar-fill {{ height: 100%; }}
.bar-val {{ text-align: right; font-variant-numeric: tabular-nums; font-weight: 700; color: var(--navy); }}
.bar-share {{ margin-left: 6px; font-weight: 400; color: var(--muted); font-size: 11px; }}
.toolbar {{ display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }}
.count-note {{ font-size: 11px; color: var(--muted); margin-right: 4px; }}
input[type="search"] {{
  background: var(--surface-2); color: var(--text); border: 1px solid var(--border);
  border-radius: 2px; padding: 6px 10px; font-size: 12px; min-width: 210px;
}}
input[type="search"]:focus-visible, .pill:focus-visible, .theme-btn:focus-visible {{
  outline: 2px solid var(--accent); outline-offset: 1px;
}}
.pill {{
  background: var(--surface); color: var(--body); border: 1px solid var(--border);
  border-radius: 2px; padding: 5px 10px; font-size: 10.5px; cursor: pointer; font-weight: 700;
  text-transform: uppercase; letter-spacing: 0.05em;
}}
.pill.active {{ background: var(--navy); border-color: var(--navy); color: var(--bg); }}
table {{ width: 100%; border-collapse: collapse; font-size: 12.5px; table-layout: fixed; }}
th, td {{ text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); vertical-align: top; overflow-wrap: anywhere; }}
tbody tr:hover {{ background: var(--surface-2); }}
tr.row-fail td:first-child {{ border-left: 3px solid var(--fail); padding-left: 7px; }}
th.num, td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
table.edt-table th:nth-child(1), table.edt-table td:nth-child(1) {{ width: 92px; }}
table.edt-table th:nth-child(2), table.edt-table td:nth-child(2) {{ width: 122px; }}
table.edt-table th:nth-child(3), table.edt-table td:nth-child(3) {{ width: 282px; }}
table.edt-table th:nth-child(4), table.edt-table td:nth-child(4) {{ width: 76px; }}
table.edt-table th:nth-child(5), table.edt-table td:nth-child(5) {{ width: 162px; }}
table.tests-table th:nth-child(1), table.tests-table td:nth-child(1) {{ width: 100px; }}
table.tests-table th:nth-child(2), table.tests-table td:nth-child(2) {{ width: 220px; }}
table.tests-table th:nth-child(4), table.tests-table td:nth-child(4) {{ width: 92px; }}
table.tests-table th:nth-child(5), table.tests-table td:nth-child(5) {{ width: 82px; }}
th {{
  font-size: 10px; font-weight: 700; text-transform: uppercase; color: var(--navy);
  letter-spacing: 0.08em; border-bottom: 1.5px solid var(--border-strong); background: var(--surface-2);
  white-space: nowrap;
}}
tr:last-child td {{ border-bottom: none; }}
.badge {{
  display: inline-block; padding: 2px 6px; border-radius: 2px; font-size: 9.5px; font-weight: 700;
  text-transform: uppercase; letter-spacing: 0.04em; white-space: nowrap;
}}
.tag-new, .tag-chg {{
  display: inline-block; padding: 1px 5px; font-size: 9px; font-weight: 700; letter-spacing: 0.05em;
  border: 1px solid; margin-right: 5px; vertical-align: middle;
}}
.tag-new {{ color: var(--fail); border-color: var(--fail); background: var(--fail-bg); }}
.tag-chg {{ color: var(--warn); border-color: var(--warn); }}
.b-passed {{ background: #0f766e14; color: var(--pass); border: 1px solid #0f766e44; }}
.b-failed, .b-error, .b-BLOCKER, .b-CRITICAL, .b-ERROR {{ background: #b91c1c12; color: var(--fail); border: 1px solid #b91c1c44; }}
.b-skipped, .b-TRIVIAL, .b-INFO {{ background: #64748b12; color: var(--muted); border: 1px solid #64748b33; }}
.b-MAJOR, .b-WARNING, .b-MINOR {{ background: #b4530912; color: var(--warn); border: 1px solid #b4530944; }}
.msg-detail {{ margin-top: 4px; font-size: 12px; color: var(--muted); white-space: pre-wrap; }}
.mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11.5px; }}
.log-box {{
  background: var(--surface-2); border: 1px solid var(--border);
  padding: 14px; overflow-x: auto; font-size: 11.5px; line-height: 1.5; margin: 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}}
.trend-svg {{ width: 100%; height: auto; display: block; }}
.trend-lbl {{ fill: var(--muted); font-size: 10.5px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
.trend-callout {{ fill: var(--navy); font-size: 11px; font-weight: 700; font-family: Inter, sans-serif; }}
.shots-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }}
.pairs-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 16px; }}
.pair-card {{ background: var(--surface-2); border: 1px solid var(--border); padding: 12px; }}
.pair-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; gap: 8px; }}
.ba-slider {{ position: relative; overflow: hidden; line-height: 0; user-select: none; border: 1px solid var(--border); }}
.ba-slider img {{ width: 100%; display: block; }}
.ba-before-wrap {{ position: absolute; inset: 0; width: 50%; overflow: hidden; }}
.ba-before-wrap img {{ width: 100%; height: 100%; object-fit: cover; object-position: left top; }}
.ba-handle {{ position: absolute; top: 0; bottom: 0; left: 50%; width: 2px; background: var(--navy); pointer-events: none; transform: translateX(-50%); }}
.ba-handle span {{ position: absolute; top: 50%; left: 50%; transform: translate(-50%,-50%); width: 28px; height: 28px; background: var(--navy); color: var(--bg); display: flex; align-items: center; justify-content: center; font-size: 13px; }}
.ba-range {{ position: absolute; inset: 0; width: 100%; height: 100%; opacity: 0; cursor: ew-resize; margin: 0; }}
.ba-tag {{ position: absolute; bottom: 8px; font-size: 10px; font-weight: 700; letter-spacing: .06em; padding: 3px 8px; background: rgba(7,30,61,.88); color: #fff; pointer-events: none; }}
.ba-tag-l {{ left: 8px; }}
.ba-tag-r {{ right: 8px; }}
.ba-sbs {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
.ba-sbs figure {{ margin: 0; }}
.ba-sbs img, .ba-single img {{ width: 100%; display: block; border: 1px solid var(--border); }}
.ba-sbs figcaption {{ font-size: 11px; color: var(--muted); margin-top: 6px; text-align: center; }}
.shot-card {{ margin: 0; background: var(--surface-2); border: 1px solid var(--border); overflow: hidden; }}
.shot-card img {{ width: 100%; display: block; }}
.shot-card figcaption {{
  display: flex; justify-content: space-between; padding: 8px 12px; font-size: 11.5px;
  color: var(--muted); border-top: 1px solid var(--border);
}}
.empty-note {{ color: var(--muted); font-size: 13px; padding: 8px 0; }}
footer {{
  display: flex; flex-wrap: wrap; justify-content: space-between; gap: 10px;
  border-top: 1px solid var(--border); padding-top: 14px; margin-top: 10px;
  color: var(--muted); font-size: 11px;
}}
footer b {{ color: var(--navy); }}
@media print {{
  :root {{
    --bg: #fff; --surface: #fff; --surface-2: #f6f8fa; --border: #d6dce5;
    --border-strong: #071e3d; --navy: #071e3d; --text: #0f172a; --body: #334155;
    --muted: #64748b; --accent: #0055a4; --pass: #0f766e; --warn: #b45309; --fail: #b91c1c;
  }}
  body {{ padding: 0 12px; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .toolbar, .theme-btn, .ba-range, .ba-handle {{ display: none !important; }}
  .exhibit, .card, .kpi, .pair-card, .shot-card, .fail-panel {{ break-inside: avoid; }}
  thead {{ display: table-header-group; }}
}}
</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <div>
      <div class="eyebrow">Автоматическая проверка качества · 1С:Предприятие · Отчёт CI</div>
      <div class="eyebrow-rule"></div>
      <h1>Отчёт проверки 1C Bottleneck Benchmark</h1>
      <div class="hero-meta">{meta_line_html} <span class="meta-sep">·</span> {generated_at}</div>
    </div>
    <div class="hero-actions">
      <button class="theme-btn" id="themeToggle" type="button" title="Переключить тему">Тёмная тема</button>
      <div class="verdict v-{verdict['code']}"><span class="verdict-dot"></span>{html.escape(verdict.get('short', verdict['label']))}</div>
    </div>
  </header>

  <section class="kpis">
    <div class="kpi">
      <div class="kpi-label">Тесты YAxUnit</div>
      <div class="kpi-val">{pass_rate}</div>
      <div class="kpi-note">{(f'{junit["passed"]} из {junit["total"]} пройдено · {fail_total} упало') if junit["present"] else 'не запускались'}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Ошибки EDT</div>
      <div class="kpi-val">{edt['errors']}</div>
      <div class="kpi-note">{edt['warnings']} предупрежд. · {edt['total']} всего ({edt['in_changed_count']} в изм.)</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Время шагов CI</div>
      <div class="kpi-val">{fmt_duration(total_step_time)}</div>
      <div class="kpi-note">к baseline: {html.escape(fmt_delta(total_step_time, base_total_time))}</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">{html.escape(kpi4_label)}</div>
      <div class="kpi-val">{html.escape(kpi4_val)}</div>
      <div class="kpi-note">{html.escape(kpi4_note)}</div>
    </div>
  </section>

  {exec_summary_html}
  {controls_html}
  {fail_panel}

  <section class="grid-2">
    <div class="exhibit">
      <div class="exhibit-head"><div><div class="kicker">СХЕМА 01 · ИТОГИ ТЕСТОВ</div><h2>{html.escape(donut_title)}</h2></div></div>
      <div class="donut-wrap">
        {donut_svg}
        {donut_legend_html}
      </div>
    </div>
    <div class="exhibit">
      <div class="exhibit-head"><div><div class="kicker">СХЕМА 02 · САМЫЕ ДОЛГИЕ ТЕСТЫ</div><h2>{html.escape(slow_title)}</h2></div></div>
      {slow_bars_html}
    </div>
  </section>

  <section class="exhibit">
    <div class="exhibit-head"><div><div class="kicker">СХЕМА 03 · ДЛИТЕЛЬНОСТЬ ШАГОВ</div><h2>{html.escape(steps_title)}</h2></div></div>
    {step_bars_html}
  </section>

  {trend_section}

  <section class="exhibit">
    <div class="exhibit-head">
      <div><div class="kicker">ТАБЛИЦА 01 · АВТОТЕСТЫ</div><h2>Тесты YAxUnit ({junit['total']})</h2></div>
      <div class="toolbar">
        <span class="count-note" id="testsCount"></span>
        <input id="testSearch" type="search" placeholder="Поиск по имени или набору…"/>
        <button class="pill active" data-tfilter="all">Все</button>
        <button class="pill" data-tfilter="failed">Упавшие</button>
        <button class="pill" data-tfilter="slow">Медленные (&ge;1с)</button>
        <button class="pill" data-tfilter="passed">Успешные</button>
      </div>
    </div>
    <div style="overflow-x:auto">
      <table class="tests-table">
        <thead><tr><th>Статус</th><th>Набор</th><th>Тест</th><th>Контекст</th><th class="num">Время</th></tr></thead>
        <tbody id="testsBody"></tbody>
      </table>
    </div>
  </section>

  <section class="exhibit">
    <div class="exhibit-head">
      <div><div class="kicker">ТАБЛИЦА 02 · СТАТИЧЕСКИЙ АНАЛИЗ</div><h2>Диагностика EDT ({edt['total']})</h2></div>
      <div class="toolbar">
        <span class="count-note" id="edtCount"></span>
        <input id="edtSearch" type="search" placeholder="Поиск по объекту, правилу…"/>
        <button class="pill active" data-efilter="all">Все</button>
        <button class="pill" data-efilter="new">Новые</button>
        <button class="pill" data-efilter="ERROR">Ошибки</button>
        <button class="pill" data-efilter="WARNING">Важные</button>
        <button class="pill" data-efilter="changed">Изменённые</button>
      </div>
    </div>
    {edt_truncated_note}
    <div style="overflow-x:auto">
      <table class="edt-table">
        <thead><tr><th>Уровень</th><th>Проект</th><th>Объект</th><th class="num">Строка</th><th>Правило</th><th>Сообщение</th></tr></thead>
        <tbody id="edtBody"></tbody>
      </table>
    </div>
  </section>

  {compare_section}
  {shots_section}
  {log_section}

  <footer>
    <span>Источник: YAxUnit JUnit XML · EDT Validate TSV · GitHub Actions timings · автономный отчёт (работает офлайн)</span>
    <span><b>1C Bottleneck Benchmark</b></span>
  </footer>
</div>

<script>
const DATA = {payload_json};
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
const TEST_LABELS = {{ passed: "ПРОШЁЛ", failed: "УПАЛ", error: "ОШИБКА", skipped: "ПРОПУЩЕН" }};
const EDT_LABELS = {{ BLOCKER: "БЛОКЕР", CRITICAL: "КРИТИЧ.", ERROR: "ОШИБКА", MAJOR: "ВАЖНОЕ", WARNING: "ПРЕДУПР.", MINOR: "МЕЛКОЕ", TRIVIAL: "ИНФО", INFO: "ИНФО" }};

let tFilter = "all";
function renderTests() {{
  const q = document.getElementById("testSearch").value.trim().toLowerCase();
  const rows = DATA.cases.filter(c => {{
    if (tFilter === "failed" && !["failed","error"].includes(c.status)) return false;
    if (tFilter === "slow" && c.time_s < 1.0) return false;
    if (tFilter === "passed" && c.status !== "passed") return false;
    if (q && !(c.name + " " + c.suite + " " + c.classname + " " + c.message).toLowerCase().includes(q)) return false;
    return true;
  }}).sort((a,b) => {{
    const af = ["failed","error"].includes(a.status) ? 1 : 0;
    const bf = ["failed","error"].includes(b.status) ? 1 : 0;
    return bf - af || b.time_s - a.time_s;
  }});
  document.getElementById("testsCount").textContent = `${{rows.length}} из ${{DATA.cases.length}}`;
  const body = document.getElementById("testsBody");
  if (!rows.length) {{
    body.innerHTML = '<tr><td colspan="5" class="empty-note">Ничего не найдено</td></tr>';
    return;
  }}
  body.innerHTML = rows.slice(0, 200).map(c => {{
    const isFail = ["failed","error"].includes(c.status);
    const detail = (c.message || c.detail) ? `<div class="msg-detail">${{esc((c.message || c.detail).slice(0, 320))}}</div>` : "";
    const lbl = TEST_LABELS[c.status] || c.status;
    return `<tr class="${{isFail ? "row-fail" : ""}}">
      <td><span class="badge b-${{esc(c.status)}}">${{esc(lbl)}}</span></td>
      <td>${{esc(c.suite)}}</td>
      <td class="mono">${{esc(c.name)}}${{detail}}</td>
      <td>${{esc(c.context || "—")}}</td>
      <td class="mono num">${{c.time_s.toFixed(2)}}с</td>
    </tr>`;
  }}).join("");
}}

let eFilter = "all";
function renderEdt() {{
  const q = document.getElementById("edtSearch").value.trim().toLowerCase();
  const rows = DATA.edt.filter(x => {{
    if (eFilter === "new" && x.diff_status !== "new") return false;
    if (eFilter === "ERROR" && !["BLOCKER","CRITICAL","ERROR"].includes(x.severity)) return false;
    if (eFilter === "WARNING" && !["MAJOR","WARNING"].includes(x.severity)) return false;
    if (eFilter === "changed" && !x.in_changed) return false;
    if (q && !(x.object + " " + x.rule_id + " " + x.message + " " + x.project).toLowerCase().includes(q)) return false;
    return true;
  }});
  document.getElementById("edtCount").textContent = `${{rows.length}} из ${{DATA.edt.length}}`;
  const body = document.getElementById("edtBody");
  if (!rows.length) {{
    body.innerHTML = '<tr><td colspan="6" class="empty-note">Замечаний нет</td></tr>';
    return;
  }}
  body.innerHTML = rows.slice(0, 250).map(x => {{
    const tag = x.diff_status === "new" ? '<span class="tag-new">НОВАЯ</span>' : (x.in_changed ? '<span class="tag-chg">ИЗМ.</span>' : "");
    const lbl = EDT_LABELS[x.severity] || x.severity;
    return `<tr>
      <td><span class="badge b-${{esc(x.severity)}}">${{esc(lbl)}}</span></td>
      <td class="mono">${{esc(x.project)}}</td>
      <td class="mono">${{tag}}${{esc(x.object)}}</td>
      <td class="mono num">${{x.line ?? "—"}}</td>
      <td class="mono">${{esc(x.rule_id)}}</td>
      <td>${{esc(x.message)}}</td>
    </tr>`;
  }}).join("");
}}

const themeBtn = document.getElementById("themeToggle");
themeBtn.addEventListener("click", () => {{
  const isDark = document.documentElement.getAttribute("data-theme") === "dark";
  document.documentElement.setAttribute("data-theme", isDark ? "light" : "dark");
  themeBtn.textContent = isDark ? "Тёмная тема" : "Светлая тема";
}});

document.querySelectorAll("[data-tfilter]").forEach(btn => btn.addEventListener("click", () => {{
  document.querySelectorAll("[data-tfilter]").forEach(b => b.classList.remove("active"));
  btn.classList.add("active"); tFilter = btn.dataset.tfilter; renderTests();
}}));
document.querySelectorAll("[data-efilter]").forEach(btn => btn.addEventListener("click", () => {{
  document.querySelectorAll("[data-efilter]").forEach(b => b.classList.remove("active"));
  btn.classList.add("active"); eFilter = btn.dataset.efilter; renderEdt();
}}));
document.getElementById("testSearch").addEventListener("input", renderTests);
document.getElementById("edtSearch").addEventListener("input", renderEdt);
document.querySelectorAll(".ba-slider").forEach(box => {{
  const range = box.querySelector(".ba-range");
  const wrap = box.querySelector(".ba-before-wrap");
  const handle = box.querySelector(".ba-handle");
  const sync = () => {{
    const v = range.value + "%";
    wrap.style.clipPath = `inset(0 ${{100 - range.value}}% 0 0)`;
    wrap.style.width = "100%";
    handle.style.left = v;
  }};
  range.addEventListener("input", sync);
  sync();
}});
document.querySelectorAll("[data-bamode]").forEach(btn => btn.addEventListener("click", () => {{
  document.querySelectorAll("[data-bamode]").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  const isSbs = btn.dataset.bamode === "sbs";
  document.querySelectorAll(".ba-slider").forEach(el => {{ el.hidden = isSbs; }});
  document.querySelectorAll(".ba-sbs").forEach(el => {{ el.hidden = !isSbs; }});
}}));
renderTests();
renderEdt();
</script>
</body>
</html>
"""


def build_metrics(
    edt: dict[str, Any],
    junit: dict[str, Any],
    timings: list[dict[str, Any]],
    meta: dict[str, str],
    designer: dict[str, Any] | None = None,
    controls: dict[str, Any] | None = None,
    yaxunit_exit_code: str | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "total_step_time_s": round(sum(t["seconds"] for t in timings), 1),
        "edt": {
            "total": edt["total"],
            "errors": edt["errors"],
            "warnings": edt["warnings"],
            "minor_info": edt["minor_info"],
            "new_count": edt.get("new_count", 0),
            "resolved_count": edt.get("resolved_count", 0),
            "files_read": edt.get("files_read", []),
            "has_baseline": bool(edt.get("has_baseline")),
        },
        "junit": {
            "present": junit["present"],
            "total": junit["total"],
            "passed": junit["passed"],
            "failures": junit["failures"],
            "errors": junit["errors"],
            "skipped": junit["skipped"],
            "pass_rate": round((junit["passed"] / junit["total"]) * 100.0, 1) if junit["total"] else None,
            "time_s": junit["time_s"],
            "effective_scope": meta.get("effective_scope") or meta.get("scope") or "",
            "exit_code": yaxunit_exit_code,
        },
        "case_times": {
            (c["classname"] or c["name"]): c["time_s"]
            for c in junit["cases"]
        },
        "meta": meta,
    }
    if designer is not None:
        out["designer"] = {
            "present": designer["present"],
            "exit_code": designer["exit_code"],
            "ok": designer["ok"],
        }
    if controls is not None:
        out["checks"] = {
            "release_verdict": controls["release_verdict"],
            "counts": controls["counts"],
            "blockers": controls["blockers"],
            "items": controls["items"],
        }
        out["pipeline"] = controls["pipeline"]
        out["screenshots"] = controls["screenshots_meta"]
    return out


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="Generate rich GitHub Actions CI reports for 1C Benchmark")
    parser.add_argument("--junit", type=Path, default=None, help="Path to YAxUnit JUnit XML")
    parser.add_argument("--edt-tsv", type=Path, action="append", default=[], help="Path(s) to EDT validate TSV")
    parser.add_argument("--baseline-edt-tsv", type=Path, action="append", default=[], help="Optional baseline EDT TSV(s) from main for exact diff")
    parser.add_argument("--timings-json", type=Path, default=None, help="Path to step timings JSON")
    parser.add_argument("--baseline-json", type=Path, default=None, help="Optional previous metrics.json for delta")
    parser.add_argument("--history-json", type=Path, default=None, help="Optional metrics-history.json for trend chart")
    parser.add_argument("--log-file", type=Path, default=None, help="Optional yaxunit.log/platform.log for tail")
    parser.add_argument("--screenshots-dir", type=Path, action="append", default=[], help="Optional dir/file with PNG screenshots")
    parser.add_argument("--baseline-screenshots-dir", type=Path, default=None, help="Optional dir with baseline (before) form screenshots")
    parser.add_argument("--current-screenshots-dir", type=Path, default=None, help="Optional dir with current (after) form screenshots")
    parser.add_argument("--changed-files", type=Path, default=None, help="Optional text file with changed repo paths")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for report artifacts")
    parser.add_argument("--summary-file", type=Path, default=None, help="Optional file to append summary.md (e.g. GITHUB_STEP_SUMMARY)")
    parser.add_argument("--emit-annotations", action="store_true", help="Emit GitHub ::error/::warning annotations")
    parser.add_argument("--scope", default="", help="Test scope label (e.g. all, smoke)")
    parser.add_argument("--v8-ver", default="", help="1C platform version")
    parser.add_argument("--xml-cache-hit", default="false")
    parser.add_argument("--ib-cache-hit", default="false")
    parser.add_argument("--branch", default=os.environ.get("GITHUB_REF_NAME", ""))
    parser.add_argument("--sha", default=os.environ.get("GITHUB_SHA", ""))
    parser.add_argument("--run-url", default="")
    parser.add_argument("--report-url", default="", help="Optional published URL for live report.html (e.g. GitHub Pages)")
    parser.add_argument("--preview-base-url", default="", help="Optional raw URL prefix for inline PR screenshot previews")
    parser.add_argument("--designer-exit-file", type=Path, default=None, help="Optional path to designer-check-exit.txt")
    parser.add_argument("--designer-log", type=Path, default=None, help="Optional path to designer-check.log")
    parser.add_argument("--yaxunit-exit-file", type=Path, default=None, help="Optional path to yaxunit-exit.txt")
    parser.add_argument("--effective-scope", default="", help="Actual computed YAxUnit scope (skip/smoke/all)")
    parser.add_argument("--run-id", default="", help="Optional unique run tag for cache-busting preview URLs")
    args = parser.parse_args(argv)

    changed_files: set[str] | None = None
    if args.changed_files and args.changed_files.is_file():
        changed_files = {
            ln.strip().replace("\\", "/")
            for ln in args.changed_files.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln.strip()
        }

    edt = parse_edt_tsv(args.edt_tsv, changed_files=changed_files, baseline_paths=args.baseline_edt_tsv or None)
    designer = parse_designer_check(args.designer_exit_file, args.designer_log)
    yaxunit_exit_code = parse_exit_code(args.yaxunit_exit_file)
    junit = parse_junit_xml(args.junit)
    timings = parse_timings(args.timings_json)
    baseline = parse_baseline(args.baseline_json)
    prev_history = parse_history(args.history_json)
    log_tail = read_tail(args.log_file, lines=30)
    screenshots = collect_screenshots(args.screenshots_dir)
    screenshot_pairs = collect_screenshot_pairs(args.baseline_screenshots_dir, args.current_screenshots_dir)
    changed_forms = sorted(f for f in (changed_files or set()) if f.lower().endswith(".form"))

    meta = {
        "scope": args.scope,
        "effective_scope": args.effective_scope or args.scope,
        "v8_ver": args.v8_ver,
        "xml_cache_hit": str(args.xml_cache_hit).lower(),
        "ib_cache_hit": str(args.ib_cache_hit).lower(),
        "branch": args.branch,
        "sha": args.sha,
        "run_id": args.run_id,
        "run_url": args.run_url,
        "report_url": args.report_url,
        "preview_base_url": args.preview_base_url,
    }
    verdict = compute_verdict(edt, junit, timings)
    controls = evaluate_control_objectives(
        edt=edt,
        designer=designer,
        junit=junit,
        yaxunit_exit_code=yaxunit_exit_code,
        screenshots=screenshots,
        screenshot_pairs=screenshot_pairs,
        timings=timings,
        baseline=baseline,
        meta=meta,
    )
    metrics = build_metrics(edt, junit, timings, meta, designer=designer, controls=controls, yaxunit_exit_code=yaxunit_exit_code)
    history = append_history(prev_history, metrics, max_points=20)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    # Render Gartner/Big4 standalone SVG boards (published to ci-previews & uploaded in artifacts)
    (args.out_dir / "board-scorecard.svg").write_text(render_board_scorecard_svg(controls, meta), encoding="utf-8")
    (args.out_dir / "board-matrix.svg").write_text(render_board_matrix_svg(controls), encoding="utf-8")
    (args.out_dir / "board-timeline.svg").write_text(
        render_board_timeline_svg(timings, history, controls["pipeline"]["cache_mode"]),
        encoding="utf-8",
    )

    summary_md = build_summary_markdown(
        verdict=verdict,
        edt=edt,
        junit=junit,
        timings=timings,
        baseline=baseline,
        meta=meta,
        log_tail=log_tail,
        screenshots=screenshots,
        screenshot_pairs=screenshot_pairs,
        changed_forms=changed_forms,
        history=history,
        controls=controls,
        is_pr_comment=False,
    )
    pr_comment_md = build_summary_markdown(
        verdict=verdict,
        edt=edt,
        junit=junit,
        timings=timings,
        baseline=baseline,
        meta=meta,
        log_tail=log_tail,
        screenshots=screenshots,
        screenshot_pairs=screenshot_pairs,
        changed_forms=changed_forms,
        history=history,
        controls=controls,
        is_pr_comment=True,
    )
    report_html = build_html_report(
        verdict=verdict,
        edt=edt,
        junit=junit,
        timings=timings,
        baseline=baseline,
        meta=meta,
        log_tail=log_tail,
        screenshots=screenshots,
        screenshot_pairs=screenshot_pairs,
        changed_forms=changed_forms,
        history=history,
        controls=controls,
    )

    (args.out_dir / "summary.md").write_text(summary_md, encoding="utf-8")
    (args.out_dir / "pr-comment.md").write_text(pr_comment_md, encoding="utf-8")
    (args.out_dir / "report.html").write_text(report_html, encoding="utf-8")
    (args.out_dir / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.out_dir / "history.json").write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.summary_file:
        with args.summary_file.open("a", encoding="utf-8") as f:
            f.write(summary_md)

    if args.emit_annotations:
        emit_github_annotations(edt, junit)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
