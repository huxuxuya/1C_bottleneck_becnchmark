#!/usr/bin/env python3
"""Unified Gartner / Big4 editorial SVG audit board renderer for all GitHub Actions.

Produces crisp, zero-dependency standalone SVG boards (1200px wide, clean white
paper, #071E3D navy header bar, #0055A4 analytical accent, tabular numbers) and
clean Markdown wrappers with NO legacy ASCII bars, NO ugly duplicate tables, and
NO Mermaid xychart clutter.

Also provides a CLI (`python3 tools/scripts/ci_audit_boards.py`) so every workflow
(baseline-ci-file, sonar, release, ci-windows-probe, ci-1c) renders consistent
executive boards into GITHUB_STEP_SUMMARY.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import sys
from pathlib import Path
from typing import Any

FONT_SANS = "-apple-system, 'Segoe UI', 'Liberation Sans', Arial, sans-serif"
FONT_SERIF = "Georgia, Cambria, 'Times New Roman', serif"
FONT_MONO = "SFMono-Regular, Menlo, Consolas, monospace"

STATUS_STYLE: dict[str, dict[str, str]] = {
    "PASS": {"fg": "#0F766E", "bg": "#ECFDF5", "border": "#0F766E", "label": "PASS"},
    "WARN": {"fg": "#B45309", "bg": "#FFFBEB", "border": "#B45309", "label": "WARN"},
    "FAIL": {"fg": "#B91C1C", "bg": "#FEF2F2", "border": "#B91C1C", "label": "FAIL"},
    "SKIP": {"fg": "#64748B", "bg": "#F1F5F9", "border": "#94A3B8", "label": "SKIP"},
    "NOT VERIFIED": {"fg": "#475569", "bg": "#F8FAFC", "border": "#94A3B8", "label": "N/V"},
}


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def trunc(text: str, max_len: int) -> str:
    s = " ".join((text or "").split())
    if len(s) <= max_len:
        return s
    return s[: max_len - 1].rstrip() + "…"


def fmt_dur(seconds: float) -> str:
    sec = max(0.0, float(seconds or 0))
    if sec < 60:
        return f"{sec:.0f}s"
    m = int(sec // 60)
    s = int(round(sec - m * 60))
    if s == 60:
        m += 1
        s = 0
    return f"{m}m {s:02d}s"


def _wrap_two_lines(text: str, limit: int = 28) -> tuple[str, str]:
    s = " ".join((text or "").split())
    if len(s) <= limit:
        return s, ""
    words = s.split(" ")
    line1 = ""
    rest: list[str] = []
    for i, w in enumerate(words):
        cand = f"{line1} {w}".strip()
        if len(cand) <= limit or not line1:
            line1 = cand
        else:
            rest = words[i:]
            break
    line2 = trunc(" ".join(rest), limit) if rest else ""
    return line1, line2


def _metric_font_size(text: str) -> int:
    n = len(text)
    if n <= 9:
        return 26
    if n <= 13:
        return 22
    if n <= 17:
        return 19
    return 16


def render_scorecard_svg(
    *,
    kicker: str,
    title: str,
    meta_line: str,
    verdict_label: str,
    verdict_color: str,
    verdict_bg: str,
    pillars: list[dict[str, str]],
    exec_note: str,
    summary_strip: str,
    aria_label: str = "Executive Audit Scorecard",
) -> str:
    """Render 1200x298 Executive Scorecard SVG with auto-sized KPI typography."""
    shown = pillars[:4]
    count = max(1, len(shown))
    inner_w = 1112
    col_w = inner_w / count
    start_x = 44

    cols_svg: list[str] = []
    for idx, p in enumerate(shown):
        cx = start_x + idx * col_w
        pad_l = 0 if idx == 0 else 18
        x = cx + pad_l
        cw = col_w - pad_l - (16 if idx < count - 1 else 0)
        st = STATUS_STYLE.get(p.get("status", "NOT VERIFIED"), STATUS_STYLE["NOT VERIFIED"])
        badge_w = 60
        bx = x + cw - badge_w
        metric = trunc(p.get("metric", "—"), 20)
        m_size = _metric_font_size(metric)
        n1, n2 = _wrap_two_lines(p.get("note", ""), max(24, int(cw / 6.8)))

        if idx > 0:
            cols_svg.append(
                f'<line x1="{cx:.1f}" y1="120" x2="{cx:.1f}" y2="220" stroke="#D6DCE5" stroke-width="1"/>'
            )
        cols_svg.append(
            f'<text x="{x:.1f}" y="138" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">{esc(trunc(p.get("label", ""), 22))}</text>'
            f'<rect x="{bx:.1f}" y="124" width="{badge_w}" height="20" rx="2" fill="{st["bg"]}" stroke="{st["border"]}" stroke-width="1"/>'
            f'<text x="{bx + badge_w / 2:.1f}" y="138" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" font-weight="700" letter-spacing="0.06em" fill="{st["fg"]}">{esc(st["label"])}</text>'
            f'<text x="{x:.1f}" y="178" font-family="{FONT_SERIF}" font-size="{m_size}" font-weight="700" fill="#071E3D">{esc(metric)}</text>'
            f'<text x="{x:.1f}" y="200" font-family="{FONT_SANS}" font-size="11" fill="#475569">{esc(n1)}</text>'
            + (
                f'<text x="{x:.1f}" y="215" font-family="{FONT_SANS}" font-size="11" fill="#64748B">{esc(n2)}</text>'
                if n2
                else ""
            )
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="298" viewBox="0 0 1200 298" role="img" aria-label="{esc(aria_label)}">
  <rect width="1200" height="298" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="6" fill="#071E3D"/>
  <text x="44" y="38" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">{esc(kicker)}</text>
  <text x="44" y="72" font-family="{FONT_SERIF}" font-size="25" font-weight="700" fill="#071E3D">{esc(title)}</text>
  <text x="44" y="94" font-family="{FONT_MONO}" font-size="10.5" fill="#64748B">{esc(trunc(meta_line, 110))}</text>
  <rect x="920" y="34" width="236" height="54" rx="2" fill="{verdict_bg}" stroke="{verdict_color}" stroke-width="1.5"/>
  <text x="1038" y="54" text-anchor="middle" font-family="{FONT_SANS}" font-size="9" font-weight="700" letter-spacing="0.12em" fill="#64748B">AUDIT VERDICT</text>
  <text x="1038" y="76" text-anchor="middle" font-family="{FONT_SANS}" font-size="16" font-weight="700" letter-spacing="0.06em" fill="{verdict_color}">{esc(verdict_label)}</text>
  <line x1="44" y1="108" x2="1156" y2="108" stroke="#071E3D" stroke-width="1"/>
  {"".join(cols_svg)}
  <rect x="44" y="236" width="1112" height="40" fill="#F5F7FA" stroke="#D6DCE5" stroke-width="1"/>
  <rect x="44" y="236" width="4" height="40" fill="{verdict_color}"/>
  <text x="60" y="260" font-family="{FONT_SANS}" font-size="11.5" font-weight="600" fill="#0F172A">{esc(trunc(exec_note, 98))}</text>
  <text x="1142" y="260" text-anchor="end" font-family="{FONT_MONO}" font-size="10" fill="#475569">{esc(summary_strip)}</text>
</svg>
'''


def render_matrix_svg(
    items: list[dict[str, Any]],
    *,
    kicker: str = "EXHIBIT 01 · CONTROL OBJECTIVES MATRIX",
    title: str = "Матрица целей контроля и доказательств",
    footnote: str = "Примечание: N/V (NOT VERIFIED) означает отсутствие обязательного файла доказательства; PASS не выставляется без подтверждения.",
) -> str:
    """Render dynamic-height 1200px Control Objectives Audit Matrix SVG."""
    row_h = 40
    header_y = 80
    body_y = header_y + 32
    height = body_y + max(1, len(items)) * row_h + 34

    rows_svg: list[str] = []
    y = body_y
    for idx, it in enumerate(items):
        bg = "#FFFFFF" if idx % 2 == 0 else "#F8FAFC"
        st = STATUS_STYLE.get(it.get("status", "NOT VERIFIED"), STATUS_STYLE["NOT VERIFIED"])
        rows_svg.append(
            f'<rect x="44" y="{y}" width="1112" height="{row_h}" fill="{bg}"/>'
            f'<line x1="44" y1="{y + row_h}" x2="1156" y2="{y + row_h}" stroke="#E2E8F0" stroke-width="1"/>'
            f'<text x="58" y="{y + 25}" font-family="{FONT_MONO}" font-size="11.5" font-weight="700" fill="#071E3D">{esc(it.get("id", ""))}</text>'
            f'<text x="128" y="{y + 25}" font-family="{FONT_SANS}" font-size="12" font-weight="600" fill="#0F172A">{esc(trunc(it.get("domain", ""), 34))}</text>'
            f'<text x="392" y="{y + 25}" font-family="{FONT_SANS}" font-size="10.5" fill="#64748B">{esc(trunc(it.get("source", ""), 36))}</text>'
            f'<rect x="614" y="{y + 10}" width="78" height="20" rx="2" fill="{st["bg"]}" stroke="{st["border"]}" stroke-width="1"/>'
            f'<text x="653" y="{y + 24}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" font-weight="700" letter-spacing="0.06em" fill="{st["fg"]}">{esc(st["label"])}</text>'
            f'<text x="710" y="{y + 25}" font-family="{FONT_MONO}" font-size="11" font-weight="600" fill="#071E3D">{esc(trunc(it.get("metric", ""), 20))}</text>'
            f'<text x="866" y="{y + 25}" font-family="{FONT_SANS}" font-size="10.5" fill="#334155">{esc(trunc(it.get("reason", ""), 50))}</text>'
        )
        y += row_h

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{height}" viewBox="0 0 1200 {height}" role="img" aria-label="{esc(title)}">
  <rect width="1200" height="{height}" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">{esc(kicker)}</text>
  <text x="44" y="62" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">{esc(title)}</text>
  <rect x="44" y="{header_y}" width="1112" height="32" fill="#071E3D"/>
  <text x="58" y="{header_y + 20}" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">ID</text>
  <text x="128" y="{header_y + 20}" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">ЦЕЛЬ КОНТРОЛЯ</text>
  <text x="392" y="{header_y + 20}" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">ИСТОЧНИК</text>
  <text x="614" y="{header_y + 20}" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">СТАТУС</text>
  <text x="710" y="{header_y + 20}" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">МЕТРИКА</text>
  <text x="866" y="{header_y + 20}" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#FFFFFF">ВЫВОД АУДИТОРА</text>
  {"".join(rows_svg)}
  <text x="44" y="{height - 12}" font-family="{FONT_SANS}" font-size="10" fill="#64748B">{esc(footnote)}</text>
</svg>
'''


def render_timeline_svg(
    timings: list[dict[str, Any]],
    history: list[dict[str, Any]] | None = None,
    badge_text: str = "CACHE: MISS",
    kicker: str = "EXHIBIT 04 · PIPELINE EFFICIENCY & TREND",
) -> str:
    """Render 1200x268 CI pipeline waterfall + trend sparkline SVG."""
    top = sorted([t for t in timings if float(t.get("seconds", 0)) >= 0.5], key=lambda x: -float(x["seconds"]))[:6]
    total_s = sum(float(t.get("seconds", 0)) for t in timings) or 1.0
    max_s = max((float(t["seconds"]) for t in top), default=1.0) or 1.0

    bars: list[str] = []
    if top:
        for i, t in enumerate(top):
            ry = 98 + i * 24
            sec = float(t["seconds"])
            pct = (sec / total_s) * 100.0
            bw = max(6, int(round((sec / max_s) * 320)))
            conc = str(t.get("conclusion", "success"))
            color = "#0F766E" if conc == "success" else ("#B91C1C" if conc == "failure" else "#64748B")
            bars.append(
                f'<text x="44" y="{ry + 12}" font-family="{FONT_SANS}" font-size="10.5" fill="#334155">{esc(trunc(str(t.get("name", "")), 38))}</text>'
                f'<rect x="300" y="{ry}" width="320" height="14" fill="#F1F5F9"/>'
                f'<rect x="300" y="{ry}" width="{bw}" height="14" fill="{color}"/>'
                f'<text x="632" y="{ry + 12}" font-family="{FONT_MONO}" font-size="10.5" fill="#071E3D">{sec:.0f}s ({pct:.0f}%)</text>'
            )
    else:
        bars.append(f'<text x="44" y="148" font-family="{FONT_SANS}" font-size="12" fill="#64748B">Тайминги шагов не переданы для этого запуска.</text>')

    tail = (history or [])[-12:]
    if len(tail) >= 2:
        vals = [float(h.get("total_step_time_s", 0) or 0) for h in tail]
        vmax = max(vals) or 1.0
        vmin = min(vals)
        tx0, ty0, tw, th = 770, 96, 370, 118
        pts: list[str] = []
        dots: list[str] = []
        for i, v in enumerate(vals):
            px = tx0 + (i / (len(vals) - 1)) * tw
            py = ty0 + th - (v / vmax) * (th - 18)
            pts.append(f"{px:.1f},{py:.1f}")
            dots.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.4" fill="#0055A4"/>')
        area_pts = f"{tx0},{ty0 + th} " + " ".join(pts) + f" {tx0 + tw},{ty0 + th}"
        trend_svg = (
            f'<polygon points="{area_pts}" fill="#0055A4" fill-opacity="0.08"/>'
            f'<line x1="{tx0}" y1="{ty0 + th}" x2="{tx0 + tw}" y2="{ty0 + th}" stroke="#CBD5E1" stroke-width="1"/>'
            f'<polyline fill="none" stroke="#0055A4" stroke-width="2" points="{" ".join(pts)}"/>'
            f'{"".join(dots)}'
            f'<text x="{tx0}" y="{ty0 + th + 18}" font-family="{FONT_MONO}" font-size="10" fill="#64748B">{esc(trunc(str(tail[0].get("sha", "")), 8))} · min {vmin:.0f}s</text>'
            f'<text x="{tx0 + tw}" y="{ty0 + th + 18}" text-anchor="end" font-family="{FONT_MONO}" font-size="10" fill="#071E3D" font-weight="600">{esc(trunc(str(tail[-1].get("sha", "")), 8))} · {vals[-1]:.0f}s</text>'
        )
    else:
        trend_svg = f'<text x="770" y="148" font-family="{FONT_sans_safe()}" font-size="11.5" fill="#64748B">Недостаточно истории (нужно ≥ 2 прогонов).</text>'

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="268" viewBox="0 0 1200 268" role="img" aria-label="CI Pipeline Timeline and Trend">
  <rect width="1200" height="268" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">{esc(kicker)}</text>
  <text x="44" y="62" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">Распределение времени CI ({fmt_dur(sum(float(t.get("seconds", 0)) for t in timings))})</text>
  <rect x="1008" y="30" width="148" height="24" rx="2" fill="#F5F7FA" stroke="#D6DCE5" stroke-width="1"/>
  <text x="1082" y="46" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" fill="#071E3D">{esc(trunc(badge_text, 20))}</text>
  <line x1="744" y1="86" x2="744" y2="240" stroke="#E2E8F0" stroke-width="1"/>
  <text x="44" y="84" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">ТОП ШАГОВ КОНВЕЙЕРА</text>
  <text x="770" y="84" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">ТРЕНД ПОСЛЕДНИХ ПРОГОНОВ</text>
  {"".join(bars)}
  {trend_svg}
</svg>
'''


def FONT_sans_safe() -> str:
    return FONT_SANS


def render_edt_svg(edt: dict[str, Any]) -> str:
    """Render 1200x268 EDT Static Code Quality Board (replaces ugly raw diagnostics table)."""
    by_sev = edt.get("by_severity") or {}
    sev_rows = [
        ("BLOCKER / CRITICAL / ERROR", int(edt.get("errors", 0)), "#B91C1C"),
        ("MAJOR / WARNING", int(edt.get("warnings", 0)), "#B45309"),
        ("MINOR", int(by_sev.get("MINOR", 0)), "#0055A4"),
        ("TRIVIAL / INFO", int(by_sev.get("TRIVIAL", 0)) + int(by_sev.get("INFO", 0)), "#64748B"),
    ]
    max_v = max((v for _, v, _ in sev_rows), default=1) or 1
    total = int(edt.get("total", 0))

    left_svg: list[str] = []
    for i, (label, val, color) in enumerate(sev_rows):
        ry = 110 + i * 32
        bw = 0 if val == 0 else max(6, int(round((val / max_v) * 280)))
        pct = (val / total * 100.0) if total else 0.0
        left_svg.append(
            f'<text x="44" y="{ry + 12}" font-family="{FONT_SANS}" font-size="11" font-weight="600" fill="#334155">{esc(label)}</text>'
            f'<rect x="242" y="{ry}" width="280" height="14" fill="#F1F5F9"/>'
            f'<rect x="242" y="{ry}" width="{bw}" height="14" fill="{color}"/>'
            f'<text x="534" y="{ry + 12}" font-family="{FONT_MONO}" font-size="11" font-weight="600" fill="#071E3D">{val} ({pct:.0f}%)</text>'
        )

    # Top offending objects (right side)
    obj_counts: dict[str, int] = {}
    for item in edt.get("items") or []:
        obj = str(item.get("object") or item.get("project") or "—")
        if obj.endswith(".Модуль"):
            obj = obj[: -len(".Модуль")]
        obj_counts[obj] = obj_counts.get(obj, 0) + 1
    top_objs = sorted(obj_counts.items(), key=lambda x: -x[1])[:5]

    right_svg: list[str] = []
    if top_objs:
        for i, (obj, cnt) in enumerate(top_objs):
            ry = 112 + i * 26
            bg = "#F8FAFC" if i % 2 == 1 else "#FFFFFF"
            right_svg.append(
                f'<rect x="668" y="{ry - 14}" width="488" height="24" fill="{bg}"/>'
                f'<text x="678" y="{ry + 2}" font-family="{FONT_MONO}" font-size="10" fill="#0F172A">{esc(trunc(obj, 58))}</text>'
                f'<text x="1146" y="{ry + 2}" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" fill="#071E3D">{cnt}</text>'
            )
    else:
        right_svg.append(f'<text x="678" y="146" font-family="{FONT_SANS}" font-size="12" fill="#0F766E">Замечаний в EDT не обнаружено.</text>')

    if edt.get("has_baseline"):
        badge = f"+{edt.get('new_count', 0)} NEW / -{edt.get('resolved_count', 0)} FIXED"
    else:
        badge = f"TOTAL: {total}"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="268" viewBox="0 0 1200 268" role="img" aria-label="EDT Static Code Quality Board">
  <rect width="1200" height="268" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">EXHIBIT 02 · STATIC CODE QUALITY (EDT)</text>
  <text x="44" y="62" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">Диагностика метаданных и BSL ({total} записей)</text>
  <rect x="962" y="30" width="194" height="24" rx="2" fill="#F5F7FA" stroke="#D6DCE5" stroke-width="1"/>
  <text x="1059" y="46" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" fill="#071E3D">{esc(badge)}</text>
  <line x1="642" y1="86" x2="642" y2="244" stroke="#E2E8F0" stroke-width="1"/>
  <text x="44" y="88" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">РАСПРЕДЕЛЕНИЕ ПО УРОВНЮ КРИТИЧНОСТИ</text>
  <text x="668" y="88" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">ТОП ОБЪЕКТОВ ПО ЧИСЛУ ЗАМЕЧАНИЙ</text>
  {"".join(left_svg)}
  {"".join(right_svg)}
</svg>
'''


def _donut_arc(cx: float, cy: float, r: float, start_deg: float, end_deg: float, color: str) -> str:
    if end_deg - start_deg >= 359.9:
        return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="20"/>'
    rad1 = math.radians(start_deg - 90)
    rad2 = math.radians(end_deg - 90)
    x1, y1 = cx + r * math.cos(rad1), cy + r * math.sin(rad1)
    x2, y2 = cx + r * math.cos(rad2), cy + r * math.sin(rad2)
    large = 1 if (end_deg - start_deg) > 180 else 0
    return f'<path d="M {x1:.2f} {y1:.2f} A {r} {r} 0 {large} 1 {x2:.2f} {y2:.2f}" fill="none" stroke="{color}" stroke-width="20"/>'


def render_tests_svg(junit: dict[str, Any], effective_scope: str = "") -> str:
    """Render 1200x268 YAxUnit Execution & Slowest Tests Board."""
    total = int(junit.get("total", 0))
    passed = int(junit.get("passed", 0))
    failed = int(junit.get("failures", 0)) + int(junit.get("errors", 0))
    skipped = int(junit.get("skipped", 0))
    scope_lbl = (effective_scope or "all").upper()

    if total > 0:
        cx, cy, r = 136, 162, 54
        segs = [(passed, "#0F766E"), (failed, "#B91C1C"), (skipped, "#94A3B8")]
        cur = 0.0
        arcs: list[str] = []
        for val, col in segs:
            if val <= 0:
                continue
            deg = (val / total) * 360.0
            arcs.append(_donut_arc(cx, cy, r, cur, cur + deg, col))
            cur += deg
        pct = passed / total * 100.0
        donut = (
            "".join(arcs)
            + f'<text x="{cx}" y="{cy + 4}" text-anchor="middle" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">{pct:.0f}%</text>'
            + f'<text x="{cx}" y="{cy + 20}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" fill="#64748B">{passed}/{total}</text>'
        )
    else:
        donut = (
            '<circle cx="136" cy="162" r="54" fill="none" stroke="#E2E8F0" stroke-width="20"/>'
            f'<text x="136" y="162" text-anchor="middle" font-family="{FONT_SANS}" font-size="13" font-weight="700" fill="#64748B">{esc("SKIP" if scope_lbl == "SKIP" else "N/V")}</text>'
            f'<text x="136" y="180" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" fill="#94A3B8">0 tests</text>'
        )

    legend = (
        f'<rect x="228" y="128" width="10" height="10" fill="#0F766E"/><text x="246" y="138" font-family="{FONT_SANS}" font-size="12" fill="#334155">Passed: <tspan font-weight="700" fill="#071E3D">{passed}</tspan></text>'
        f'<rect x="228" y="156" width="10" height="10" fill="#B91C1C"/><text x="246" y="166" font-family="{FONT_SANS}" font-size="12" fill="#334155">Failed: <tspan font-weight="700" fill="#071E3D">{failed}</tspan></text>'
        f'<rect x="228" y="184" width="10" height="10" fill="#94A3B8"/><text x="246" y="194" font-family="{FONT_SANS}" font-size="12" fill="#334155">Skipped: <tspan font-weight="700" fill="#071E3D">{skipped}</tspan></text>'
    )

    slow = sorted(junit.get("cases") or [], key=lambda c: -float(c.get("time_s", 0)))[:5]
    max_t = max((float(c.get("time_s", 0)) for c in slow), default=1.0) or 1.0
    right_svg: list[str] = []
    if slow:
        for i, c in enumerate(slow):
            ry = 108 + i * 28
            sec = float(c.get("time_s", 0))
            bw = max(6, int(round((sec / max_t) * 230)))
            col = "#B91C1C" if c.get("status") in ("failed", "error") else "#0055A4"
            right_svg.append(
                f'<text x="456" y="{ry + 12}" font-family="{FONT_MONO}" font-size="10" fill="#0F172A">{esc(trunc(str(c.get("name", "")), 52))}</text>'
                f'<rect x="850" y="{ry}" width="230" height="14" fill="#F1F5F9"/>'
                f'<rect x="850" y="{ry}" width="{bw}" height="14" fill="{col}"/>'
                f'<text x="1092" y="{ry + 12}" font-family="{FONT_MONO}" font-size="10.5" font-weight="600" fill="#071E3D">{sec:.2f}s</text>'
            )
    else:
        msg = "Тесты пропущены политикой scope=skip для изменений только разметки/CI." if scope_lbl == "SKIP" else "В этом прогоне данные YAxUnit JUnit не формировались."
        right_svg.append(f'<text x="456" y="158" font-family="{FONT_SANS}" font-size="12" fill="#64748B">{esc(msg)}</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="268" viewBox="0 0 1200 268" role="img" aria-label="YAxUnit Functional Tests Board">
  <rect width="1200" height="268" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">EXHIBIT 03 · FUNCTIONAL VERIFICATION (YAXUNIT)</text>
  <text x="44" y="62" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">Результаты тестов и самые медленные кейсы</text>
  <rect x="1008" y="30" width="148" height="24" rx="2" fill="#F5F7FA" stroke="#D6DCE5" stroke-width="1"/>
  <text x="1082" y="46" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" fill="#071E3D">SCOPE: {esc(scope_lbl)}</text>
  <line x1="428" y1="86" x2="428" y2="244" stroke="#E2E8F0" stroke-width="1"/>
  <text x="44" y="88" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">СВОДКА ВЫПОЛНЕНИЯ</text>
  <text x="456" y="88" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">ТОП-5 САМЫХ МЕДЛЕННЫХ ТЕСТОВ</text>
  {donut}
  {legend}
  {"".join(right_svg)}
</svg>
'''


WORKFLOW_PRESETS: dict[str, dict[str, str]] = {
    "baseline": {
        "kicker": "1C BENCHMARK · BASELINE COLLECTION AUDIT",
        "title": "Эталон производительности (ci-file.json)",
        "timeline_badge": "FILE IB",
    },
    "sonar": {
        "kicker": "1C BENCHMARK · SONARQUBE & BSL AUDIT",
        "title": "Статический анализ качества кода",
        "timeline_badge": "SONARQUBE",
    },
    "release": {
        "kicker": "1C BENCHMARK · RELEASE AUDIT",
        "title": "Сборка и публикация релиза (.cf)",
        "timeline_badge": "RELEASE",
    },
    "probe": {
        "kicker": "1C BENCHMARK · RUNNER CAPABILITY AUDIT",
        "title": "Диагностика Windows-раннера",
        "timeline_badge": "RUNNER PROBE",
    },
}


def _short_module_path(path: str, max_len: int = 58) -> str:
    s = (path or "").replace("\\", "/")
    for prefix in ("edt/benchmark/src/", "edt/BenchmarkTests/src/"):
        if s.startswith(prefix):
            s = s[len(prefix) :]
    if s.endswith("/Module.bsl"):
        s = s[: -len("/Module.bsl")]
    return trunc(s, max_len)


def _fmt_debt_minutes(minutes: int | float | None) -> str:
    if minutes is None:
        return "—"
    m = int(round(float(minutes)))
    if m <= 0:
        return "0m"
    d = m // 480
    rem = m % 480
    h = rem // 60
    mm = rem % 60
    if d > 0:
        return f"{d}d {h}h"
    if h > 0:
        return f"{h}h {mm}m"
    return f"{mm}m"


def _fmt_signed(delta: int | None, suffix: str = "") -> tuple[str, str, str]:
    """Return (label, fg_color, bg_color) where negative issue delta = improvement."""
    if delta is None:
        return "baseline", "#64748B", "#F1F5F9"
    if delta < 0:
        return f"{delta}{suffix} ▼ улучшение", "#0F766E", "#ECFDF5"
    if delta > 0:
        return f"+{delta}{suffix} ▲ ухудшение", "#B91C1C", "#FEF2F2"
    return f"0{suffix} = без изм.", "#475569", "#F8FAFC"


def render_sonar_modules_svg(data: dict[str, Any]) -> str:
    """Render 1200x326 board showing modules/files with the highest Sonar issue counts."""
    top_files = list(data.get("top_files") or [])[:8]
    total = int(data.get("total_issues", 0) or 0)
    max_cnt = max((int(f.get("count", 0)) for f in top_files), default=1) or 1
    row_h = 26
    height = 104 + max(1, len(top_files)) * row_h + 24

    rows: list[str] = []
    if top_files:
        for i, f in enumerate(top_files):
            ry = 98 + i * row_h
            cnt = int(f.get("count", 0))
            pct = (cnt / total * 100.0) if total else 0.0
            bw = max(6, int(round((cnt / max_cnt) * 340)))
            color = "#B91C1C" if i == 0 and cnt >= 20 else ("#B45309" if i < 3 else "#0055A4")
            name = _short_module_path(str(f.get("val", f.get("name", "—"))), 62)
            bg = "#F8FAFC" if i % 2 == 1 else "#FFFFFF"
            rows.append(
                f'<rect x="44" y="{ry - 3}" width="1112" height="{row_h - 2}" fill="{bg}"/>'
                f'<text x="54" y="{ry + 13}" font-family="{FONT_MONO}" font-size="10.5" fill="#0F172A">{esc(name)}</text>'
                f'<rect x="640" y="{ry + 2}" width="340" height="14" fill="#F1F5F9"/>'
                f'<rect x="640" y="{ry + 2}" width="{bw}" height="14" fill="{color}"/>'
                f'<text x="996" y="{ry + 13}" font-family="{FONT_MONO}" font-size="11" font-weight="700" fill="#071E3D">{cnt}</text>'
                f'<text x="1142" y="{ry + 13}" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" fill="#64748B">{pct:.1f}%</text>'
            )
    else:
        rows.append(f'<text x="54" y="124" font-family="{FONT_SANS}" font-size="12" fill="#0F766E">Замечаний по модулям не обнаружено.</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{height}" viewBox="0 0 1200 {height}" role="img" aria-label="SonarQube Top Modules with Issues">
  <rect width="1200" height="{height}" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">EXHIBIT 02 · ISSUE HOTSPOTS BY MODULE</text>
  <text x="44" y="62" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">Где больше всего ошибок и замечаний (топ модулей)</text>
  <rect x="976" y="30" width="180" height="24" rx="2" fill="#F5F7FA" stroke="#D6DCE5" stroke-width="1"/>
  <text x="1066" y="46" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" fill="#071E3D">TOTAL: {total} ISSUES</text>
  <line x1="44" y1="84" x2="1156" y2="84" stroke="#071E3D" stroke-width="1"/>
  <text x="54" y="79" font-family="{FONT_SANS}" font-size="9.5" font-weight="700" letter-spacing="0.08em" fill="#64748B">МОДУЛЬ / ФАЙЛ</text>
  <text x="640" y="79" font-family="{FONT_SANS}" font-size="9.5" font-weight="700" letter-spacing="0.08em" fill="#64748B">КОЛИЧЕСТВО</text>
  <text x="1142" y="79" text-anchor="end" font-family="{FONT_SANS}" font-size="9.5" font-weight="700" letter-spacing="0.08em" fill="#64748B">ДОЛЯ</text>
  {"".join(rows)}
</svg>
'''


def render_sonar_rules_svg(data: dict[str, Any]) -> str:
    """Render 1200x316 board showing issue types (donut) + severities + top rules."""
    types = data.get("types") or {}
    sevs = data.get("severities") or {}
    top_rules = list(data.get("top_rules") or [])[:7]
    bugs = int(types.get("BUG", 0))
    vulns = int(types.get("VULNERABILITY", 0))
    smells = int(types.get("CODE_SMELL", 0))
    total = bugs + vulns + smells

    if total > 0:
        cx, cy, r = 122, 166, 50
        cur = 0.0
        arcs: list[str] = []
        for val, col in ((bugs, "#B91C1C"), (vulns, "#B45309"), (smells, "#0055A4")):
            if val <= 0:
                continue
            deg = (val / total) * 360.0
            arcs.append(_donut_arc(cx, cy, r, cur, cur + deg, col))
            cur += deg
        donut = (
            "".join(arcs)
            + f'<text x="{cx}" y="{cy + 5}" text-anchor="middle" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">{total}</text>'
            + f'<text x="{cx}" y="{cy + 20}" text-anchor="middle" font-family="{FONT_SANS}" font-size="9.5" fill="#64748B">issues</text>'
        )
    else:
        donut = (
            '<circle cx="122" cy="166" r="50" fill="none" stroke="#E2E8F0" stroke-width="18"/>'
            f'<text x="122" y="170" text-anchor="middle" font-family="{FONT_SANS}" font-size="13" font-weight="700" fill="#0F766E">0</text>'
        )

    sev_rows = [
        ("BLOCKER", int(sevs.get("BLOCKER", 0)), "#7F1D1D"),
        ("CRITICAL", int(sevs.get("CRITICAL", 0)), "#B91C1C"),
        ("MAJOR", int(sevs.get("MAJOR", 0)), "#B45309"),
        ("MINOR", int(sevs.get("MINOR", 0)), "#0055A4"),
        ("INFO", int(sevs.get("INFO", 0)), "#64748B"),
    ]
    sev_svg: list[str] = []
    for i, (sl, sv, sc) in enumerate(sev_rows):
        sy = 198 + i * 19
        sev_svg.append(
            f'<rect x="206" y="{sy - 8}" width="8" height="8" fill="{sc}"/>'
            f'<text x="220" y="{sy}" font-family="{FONT_MONO}" font-size="10" fill="#334155">{sl}</text>'
            f'<text x="358" y="{sy}" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" fill="#071E3D">{sv}</text>'
        )

    legend = (
        f'<rect x="206" y="114" width="10" height="10" fill="#B91C1C"/><text x="224" y="123" font-family="{FONT_SANS}" font-size="11.5" fill="#334155">BUG: <tspan font-weight="700" fill="#071E3D">{bugs}</tspan></text>'
        f'<rect x="206" y="136" width="10" height="10" fill="#B45309"/><text x="224" y="145" font-family="{FONT_SANS}" font-size="11.5" fill="#334155">VULN: <tspan font-weight="700" fill="#071E3D">{vulns}</tspan></text>'
        f'<rect x="206" y="158" width="10" height="10" fill="#0055A4"/><text x="224" y="167" font-family="{FONT_SANS}" font-size="11.5" fill="#334155">SMELL: <tspan font-weight="700" fill="#071E3D">{smells}</tspan></text>'
        f'<line x1="206" y1="180" x2="358" y2="180" stroke="#E2E8F0" stroke-width="1"/>'
        + "".join(sev_svg)
    )

    max_r = max((int(r.get("count", 0)) for r in top_rules), default=1) or 1
    rules_svg: list[str] = []
    if top_rules:
        for i, r in enumerate(top_rules):
            ry = 112 + i * 26
            cnt = int(r.get("count", 0))
            bw = max(6, int(round((cnt / max_r) * 200)))
            rn = str(r.get("val", r.get("rule", "—")))
            rn = rn.replace("bsl-language-server:", "bsl:")
            rules_svg.append(
                f'<text x="418" y="{ry + 12}" font-family="{FONT_MONO}" font-size="10.5" fill="#0F172A">{esc(trunc(rn, 46))}</text>'
                f'<rect x="880" y="{ry}" width="200" height="14" fill="#F1F5F9"/>'
                f'<rect x="880" y="{ry}" width="{bw}" height="14" fill="#0055A4"/>'
                f'<text x="1142" y="{ry + 12}" text-anchor="end" font-family="{FONT_MONO}" font-size="11" font-weight="700" fill="#071E3D">{cnt}</text>'
            )
    else:
        rules_svg.append(f'<text x="418" y="156" font-family="{FONT_SANS}" font-size="12" fill="#0F766E">Сработавших правил не обнаружено.</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="316" viewBox="0 0 1200 316" role="img" aria-label="SonarQube Issue Types and Top Rules">
  <rect width="1200" height="316" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">EXHIBIT 03 · ISSUE TYPES &amp; RULES BREAKDOWN</text>
  <text x="44" y="62" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">Типы ошибок, критичность и топ правил</text>
  <line x1="390" y1="86" x2="390" y2="292" stroke="#E2E8F0" stroke-width="1"/>
  <text x="44" y="88" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">ТИПЫ И УРОВНИ КРИТИЧНОСТИ</text>
  <text x="418" y="88" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.08em" fill="#64748B">ТОП ПРАВИЛ (КОЛИЧЕСТВО СРАБАТЫВАНИЙ)</text>
  {donut}
  {legend}
  {"".join(rules_svg)}
</svg>
'''


def render_sonar_delta_svg(data: dict[str, Any]) -> str:
    """Render 1200x316 board comparing current scan vs main baseline (errors, smells, debt)."""
    delta = data.get("delta_vs_main") or {}
    has_base = bool(delta.get("has_baseline"))
    base_label = str(delta.get("baseline_label") or "main")
    types = data.get("types") or {}

    def _d_int(key: str) -> int | None:
        v = delta.get(key)
        return int(v) if (has_base and v is not None) else None

    cards = [
        ("ВСЕГО ISSUES", str(int(data.get("total_issues", 0))), _d_int("total_issues"), ""),
        ("ОШИБКИ (BUGS)", str(int(types.get("BUG", 0))), _d_int("bugs"), ""),
        ("ЗАМЕЧАНИЯ (SMELLS)", str(int(types.get("CODE_SMELL", 0))), _d_int("code_smells"), ""),
        ("ТЕХДОЛГ (SQALE)", _fmt_debt_minutes(data.get("sqale_index")), _d_int("sqale_index"), "m"),
    ]

    cards_svg: list[str] = []
    cw = 262
    gap = 21
    for i, (lbl, val, dval, suf) in enumerate(cards):
        cx = 44 + i * (cw + gap)
        d_txt, d_fg, d_bg = _fmt_signed(dval, suf)
        cards_svg.append(
            f'<rect x="{cx}" y="94" width="{cw}" height="88" fill="#F8FAFC" stroke="#D6DCE5" stroke-width="1"/>'
            f'<rect x="{cx}" y="94" width="{cw}" height="3" fill="{d_fg}"/>'
            f'<text x="{cx + 16}" y="116" font-family="{FONT_SANS}" font-size="9.5" font-weight="700" letter-spacing="0.08em" fill="#64748B">{esc(lbl)}</text>'
            f'<text x="{cx + 16}" y="148" font-family="{FONT_SERIF}" font-size="25" font-weight="700" fill="#071E3D">{esc(val)}</text>'
            f'<rect x="{cx + 16}" y="156" width="160" height="18" rx="2" fill="{d_bg}" stroke="{d_fg}" stroke-width="0.8"/>'
            f'<text x="{cx + 24}" y="169" font-family="{FONT_MONO}" font-size="10" font-weight="700" fill="{d_fg}">{esc(d_txt)}</text>'
        )

    changes = list(delta.get("rule_changes") or [])[:4]
    chg_svg: list[str] = []
    if changes:
        for i, rc in enumerate(changes):
            ry = 222 + i * 20
            d = int(rc.get("delta", 0))
            col = "#0F766E" if d < 0 else "#B91C1C"
            sign = f"{d}" if d < 0 else f"+{d}"
            rn = str(rc.get("rule", "")).replace("bsl-language-server:", "bsl:")
            chg_svg.append(
                f'<text x="56" y="{ry}" font-family="{FONT_MONO}" font-size="10.5" fill="#0F172A">{esc(trunc(rn, 58))}</text>'
                f'<text x="720" y="{ry}" font-family="{FONT_MONO}" font-size="10.5" fill="#64748B">{rc.get("prev", 0)} → {rc.get("curr", 0)}</text>'
                f'<text x="1142" y="{ry}" text-anchor="end" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" fill="{col}">{sign}</text>'
            )
    else:
        msg = (
            f"Изменений по отдельным правилам относительно {base_label} не зафиксировано."
            if has_base
            else f"Базовый снимок {base_label} ещё не сохранён — текущий прогон зафиксирован как точка отсчёта."
        )
        chg_svg.append(f'<text x="56" y="246" font-family="{FONT_SANS}" font-size="11.5" fill="#64748B">{esc(msg)}</text>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="316" viewBox="0 0 1200 316" role="img" aria-label="SonarQube Delta vs main">
  <rect width="1200" height="316" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="0.14em" fill="#0055A4">EXHIBIT 04 · DELTA VS {esc(base_label.upper())}</text>
  <text x="44" y="62" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">Динамика ошибок, замечаний и техдолга vs {esc(base_label)}</text>
  {"".join(cards_svg)}
  <line x1="44" y1="202" x2="1156" y2="202" stroke="#E2E8F0" stroke-width="1"/>
  <text x="56" y="200" font-family="{FONT_SANS}" font-size="9.5" font-weight="700" letter-spacing="0.08em" fill="#64748B">КЛЮЧЕВЫЕ ИЗМЕНЕНИЯ ПО ПРАВИЛАМ</text>
  {"".join(chg_svg)}
</svg>
'''


def render_sonar_top_issues_svg(sonar_data: dict[str, Any]) -> str:
    """Render Exhibit 05: Top actionable errors & findings (max 8 rows, Big4/Gartner editorial style)."""
    items = list(sonar_data.get("top_issues") or [])[:8]
    w = 1200
    if not items:
        h = 200
        return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Top Errors and Findings">
  <rect width="{w}" height="{h}" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="{w}" height="4" fill="#071E3D"/>
  <text x="44" y="34" font-family="{FONT_SANS}" font-size="11" font-weight="700" letter-spacing="1.5" fill="#64748B">EXHIBIT 05 · TOP FINDINGS</text>
  <text x="44" y="62" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">Топ ошибок и замечаний</text>
  <line x1="44" y1="80" x2="1156" y2="80" stroke="#E2E8F0" stroke-width="1"/>
  <rect x="44" y="102" width="1112" height="62" rx="3" fill="#ECFDF5" stroke="#0F766E" stroke-width="1"/>
  <text x="64" y="138" font-family="{FONT_SANS}" font-size="14" font-weight="600" fill="#0F766E">0 ошибок и замечаний в текущем скоупе — код чистый.</text>
</svg>"""

    row_h = 38
    header_y = 104
    h = header_y + 26 + len(items) * row_h + 26

    def _sev_badge(sev: str) -> tuple[str, str, str]:
        s = (sev or "").upper()
        if s in ("BLOCKER", "CRITICAL", "ERROR"):
            return "#B91C1C", "#FEF2F2", s[:8]
        if s in ("MAJOR", "WARNING"):
            return "#B45309", "#FFFBEB", s[:8]
        return "#475569", "#F1F5F9", (s or "INFO")[:8]

    rows_svg: list[str] = []
    y = header_y + 26
    for idx, it in enumerate(items):
        bg = "#FFFFFF" if idx % 2 == 0 else "#F8FAFC"
        fg, sbg, slbl = _sev_badge(str(it.get("severity", "INFO")))
        rule = trunc(str(it.get("rule", "—")).replace("bsl-language-server:", ""), 24)
        loc_raw = str(it.get("location", "—")).replace("\\", "/")
        parts = loc_raw.split("/")
        loc = trunc("/".join(parts[-2:]) if len(parts) >= 2 else loc_raw, 34)
        msg = trunc(str(it.get("message", "")), 58)
        rows_svg.append(f"""  <rect x="44" y="{y}" width="1112" height="{row_h}" fill="{bg}"/>
  <line x1="44" y1="{y + row_h}" x2="1156" y2="{y + row_h}" stroke="#E2E8F0" stroke-width="1"/>
  <rect x="54" y="{y + 8}" width="84" height="22" rx="3" fill="{sbg}" stroke="{fg}" stroke-width="0.9"/>
  <text x="96" y="{y + 23}" text-anchor="middle" font-family="{FONT_MONO}" font-size="10.5" font-weight="700" fill="{fg}">{esc(slbl)}</text>
  <text x="156" y="{y + 23}" font-family="{FONT_MONO}" font-size="11.5" fill="#071E3D">{esc(rule)}</text>
  <text x="380" y="{y + 23}" font-family="{FONT_MONO}" font-size="11.5" fill="#334155">{esc(loc)}</text>
  <text x="690" y="{y + 23}" font-family="{FONT_SANS}" font-size="12" fill="#0F172A">{esc(msg)}</text>""")
        y += row_h

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Top Errors and Findings">
  <rect width="{w}" height="{h}" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="{w}" height="4" fill="#071E3D"/>
  <text x="44" y="34" font-family="{FONT_SANS}" font-size="11" font-weight="700" letter-spacing="1.5" fill="#64748B">EXHIBIT 05 · TOP FINDINGS (MAX 8)</text>
  <text x="44" y="62" font-family="{FONT_SERIF}" font-size="22" font-weight="700" fill="#071E3D">Топ ошибок и замечаний</text>
  <text x="1156" y="58" text-anchor="end" font-family="{FONT_MONO}" font-size="11.5" fill="#64748B">Показано: {len(items)} · Всего: {int(sonar_data.get('total_issues', len(items)))}</text>
  <line x1="44" y1="80" x2="1156" y2="80" stroke="#CBD5E1" stroke-width="1.2"/>
  <rect x="44" y="{header_y}" width="1112" height="26" fill="#071E3D"/>
  <text x="96" y="{header_y + 17}" text-anchor="middle" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="1" fill="#FFFFFF">SEVERITY</text>
  <text x="156" y="{header_y + 17}" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="1" fill="#FFFFFF">RULE</text>
  <text x="380" y="{header_y + 17}" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="1" fill="#FFFFFF">MODULE:LINE</text>
  <text x="690" y="{header_y + 17}" font-family="{FONT_SANS}" font-size="10" font-weight="700" letter-spacing="1" fill="#FFFFFF">MESSAGE</text>
{chr(10).join(rows_svg)}
</svg>"""


def _generate_sonar_boards(sonar_data: dict[str, Any], out_dir: Path) -> None:
    """Write all 5 SonarQube Big4/Gartner SVG boards from sonar-audit-data.json."""
    qg_ok = str(sonar_data.get("quality_gate", "")).upper() == "OK"
    types = sonar_data.get("types") or {}
    sevs = sonar_data.get("severities") or {}
    bugs = int(types.get("BUG", 0))
    vulns = int(types.get("VULNERABILITY", 0))
    smells = int(types.get("CODE_SMELL", 0))
    bc = int(sevs.get("BLOCKER", 0)) + int(sevs.get("CRITICAL", 0))
    total = int(sonar_data.get("total_issues", 0))
    debt_txt = _fmt_debt_minutes(sonar_data.get("sqale_index"))
    dup = sonar_data.get("duplicated_lines_density")
    dup_txt = f"{float(dup):.1f}%" if dup is not None else "—"
    hotspots = int(sonar_data.get("security_hotspots", 0) or 0)
    delta = sonar_data.get("delta_vs_main") or {}
    has_base = bool(delta.get("has_baseline"))
    base_lbl = str(delta.get("baseline_label") or "main")
    tot_d = int(delta.get("total_issues", 0)) if (has_base and delta.get("total_issues") is not None) else None

    if not qg_ok or bugs > 0 or vulns > 0 or bc > 0:
        verdict, v_fg, v_bg = "BLOCKED", "#B91C1C", "#FEF2F2"
    elif total > 0:
        verdict, v_fg, v_bg = "CONDITIONAL", "#B45309", "#FFFBEB"
    else:
        verdict, v_fg, v_bg = "READY TO MERGE", "#0F766E", "#ECFDF5"

    pillars = [
        {"label": "QUALITY GATE", "status": "PASS" if qg_ok else "FAIL", "metric": "PASSED" if qg_ok else "FAILED", "note": f"New issues: {int(sonar_data.get('new_issues', 0))}"},
        {"label": "BUGS / VULN", "status": "FAIL" if (bugs + vulns + bc) > 0 else "PASS", "metric": f"{bugs} / {vulns}", "note": f"Blocker/Critical: {bc}"},
        {"label": "SMELLS & DEBT", "status": "WARN" if smells > 0 else "PASS", "metric": debt_txt, "note": f"Code smells: {smells}"},
        {"label": f"VS {base_lbl.upper()}", "status": ("PASS" if (tot_d is not None and tot_d <= 0) else ("WARN" if tot_d and tot_d > 0 else "SKIP")), "metric": (f"{tot_d:+d}" if tot_d is not None else "baseline"), "note": f"Total issues: {total}"},
    ]
    controls = [
        {"id": "CO-01", "domain": "Quality Gate (SonarQube)", "source": "project_status API", "status": "PASS" if qg_ok else "FAIL", "metric": "OK" if qg_ok else "ERROR", "reason": "Гейт пройден" if qg_ok else "Есть блокирующие нарушения"},
        {"id": "CO-02", "domain": "Ошибки и уязвимости", "source": "types=BUG,VULNERABILITY", "status": "FAIL" if (bugs + vulns) > 0 else "PASS", "metric": f"{bugs} bug / {vulns} vuln", "reason": "Критичных дефектов нет" if (bugs + vulns) == 0 else "Требуется исправление"},
        {"id": "CO-03", "domain": "Замечания и техдолг", "source": "CODE_SMELL / sqale_index", "status": "WARN" if smells > 0 else "PASS", "metric": f"{smells} / {debt_txt}", "reason": f"Оценка сопровождаемости: {sonar_data.get('sqale_rating', '—')}"},
        {"id": "CO-04", "domain": "Дублирование кода", "source": "duplicated_lines_density", "status": "WARN" if (dup is not None and float(dup) > 3.0) else "PASS", "metric": dup_txt, "reason": "Порог: <= 3.0%"},
        {"id": "CO-05", "domain": "Security Hotspots", "source": "security_hotspots", "status": "WARN" if hotspots > 0 else "PASS", "metric": str(hotspots), "reason": "Точек безопасности для ревью"},
        {"id": "CO-06", "domain": f"Динамика vs {base_lbl}", "source": "snapshot-main.json", "status": ("PASS" if (tot_d is not None and tot_d <= 0) else ("WARN" if tot_d and tot_d > 0 else "NOT VERIFIED")), "metric": (f"{tot_d:+d} issues" if tot_d is not None else "baseline"), "reason": ("Улучшение / без роста долга" if (tot_d is not None and tot_d <= 0) else ("Рост числа замечаний" if tot_d and tot_d > 0 else "Нет базового снимка main"))},
    ]
    counts = {k: sum(1 for c in controls if c["status"] == k) for k in ("PASS", "WARN", "FAIL", "SKIP", "NOT VERIFIED")}
    strip = f"PASS {counts['PASS']}  ·  WARN {counts['WARN']}  ·  FAIL {counts['FAIL']}  ·  SKIP {counts['SKIP']}  ·  N/V {counts['NOT VERIFIED']}"
    sha8 = str(sonar_data.get("sha") or "local")[:8]
    scan_mode = str(sonar_data.get("scan_mode") or "full").upper()
    exec_note = (
        f"Quality Gate: {'OK' if qg_ok else 'ERROR'} · Bugs: {bugs} · Smells: {smells} · Debt: {debt_txt} · Duplications: {dup_txt}"
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "board-scorecard.svg").write_text(
        render_scorecard_svg(
            kicker="1C BENCHMARK · SONARQUBE & BSL AUDIT",
            title="Статический анализ качества кода",
            meta_line=f"MODE: {scan_mode}   ·   SHA: {sha8}   ·   LOC: {sonar_data.get('ncloc', '—')}   ·   RELIABILITY: {sonar_data.get('reliability_rating', '—')}   ·   SECURITY: {sonar_data.get('security_rating', '—')}",
            verdict_label=verdict,
            verdict_color=v_fg,
            verdict_bg=v_bg,
            pillars=pillars,
            exec_note=exec_note,
            summary_strip=strip,
            aria_label="SonarQube Executive Audit Scorecard",
        ),
        encoding="utf-8",
    )
    (out_dir / "board-matrix.svg").write_text(
        render_matrix_svg(controls, title="Матрица целей контроля SonarQube"),
        encoding="utf-8",
    )
    (out_dir / "board-sonar-modules.svg").write_text(render_sonar_modules_svg(sonar_data), encoding="utf-8")
    (out_dir / "board-sonar-rules.svg").write_text(render_sonar_rules_svg(sonar_data), encoding="utf-8")
    (out_dir / "board-sonar-delta.svg").write_text(render_sonar_delta_svg(sonar_data), encoding="utf-8")
    (out_dir / "board-sonar-top-issues.svg").write_text(render_sonar_top_issues_svg(sonar_data), encoding="utf-8")
    (out_dir / "board-title.txt").write_text("Статический анализ качества кода", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate unified Big4/Gartner SVG audit boards for any GitHub Action")
    parser.add_argument("--sonar-json", type=Path, default=None, help="Generate full 5-board SonarQube audit pack from JSON")
    parser.add_argument("--workflow-key", default="", help="Optional preset key (baseline, sonar, release, probe)")
    parser.add_argument("--kicker", default="")
    parser.add_argument("--title", default="")
    parser.add_argument("--meta-line", default="")
    parser.add_argument("--verdict", default="PASS", help="PASS / WARN / FAIL / READY TO MERGE / BLOCKED / CONDITIONAL")
    parser.add_argument("--exec-note", default="")
    parser.add_argument("--pillars-json", type=Path, default=None, help="JSON list of {label,status,metric,note}")
    parser.add_argument("--controls-json", type=Path, default=None, help="JSON list of {id,domain,source,status,metric,reason}")
    parser.add_argument("--timings-json", type=Path, default=None)
    parser.add_argument("--timeline-badge", default="")
    parser.add_argument("--matrix-title", default="Матрица целей контроля и доказательств")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.sonar_json and args.sonar_json.is_file():
        sonar_data = json.loads(args.sonar_json.read_text(encoding="utf-8-sig"))
        _generate_sonar_boards(sonar_data, args.out_dir)
        return 0

    if not args.pillars_json or not args.controls_json:
        parser.error("--pillars-json and --controls-json are required unless --sonar-json is passed")

    preset = WORKFLOW_PRESETS.get(args.workflow_key.strip().lower(), {})
    kicker = args.kicker or preset.get("kicker") or "1C BENCHMARK · AUDIT REPORT"
    title = args.title or preset.get("title") or "Итог проверки CI"
    timeline_badge = args.timeline_badge or preset.get("timeline_badge") or "GITHUB ACTIONS"

    pillars = json.loads(args.pillars_json.read_text(encoding="utf-8-sig"))
    controls = json.loads(args.controls_json.read_text(encoding="utf-8-sig"))
    timings: list[dict[str, Any]] = []
    if args.timings_json and args.timings_json.is_file():
        timings = json.loads(args.timings_json.read_text(encoding="utf-8-sig"))

    v_up = args.verdict.strip().upper()
    if v_up in ("FAIL", "BLOCKED", "ERROR"):
        v_fg, v_bg = "#B91C1C", "#FEF2F2"
    elif v_up in ("WARN", "CONDITIONAL"):
        v_fg, v_bg = "#B45309", "#FFFBEB"
    else:
        v_fg, v_bg = "#0F766E", "#ECFDF5"

    counts = {k: sum(1 for c in controls if str(c.get("status", "")).upper() == k) for k in ("PASS", "WARN", "FAIL", "SKIP", "NOT VERIFIED")}
    strip = f"PASS {counts['PASS']}  ·  WARN {counts['WARN']}  ·  FAIL {counts['FAIL']}  ·  SKIP {counts['SKIP']}  ·  N/V {counts['NOT VERIFIED']}"

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "board-scorecard.svg").write_text(
        render_scorecard_svg(
            kicker=kicker,
            title=title,
            meta_line=args.meta_line,
            verdict_label=v_up,
            verdict_color=v_fg,
            verdict_bg=v_bg,
            pillars=pillars,
            exec_note=args.exec_note or f"Статус выполнения: {v_up}",
            summary_strip=strip,
        ),
        encoding="utf-8",
    )
    (args.out_dir / "board-matrix.svg").write_text(
        render_matrix_svg(controls, title=args.matrix_title),
        encoding="utf-8",
    )
    (args.out_dir / "board-timeline.svg").write_text(
        render_timeline_svg(timings, None, badge_text=timeline_badge, kicker="EXHIBIT 02 · PIPELINE TIMING"),
        encoding="utf-8",
    )
    # Write resolved UTF-8 title for summary markdown wrapper
    (args.out_dir / "board-title.txt").write_text(title, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
