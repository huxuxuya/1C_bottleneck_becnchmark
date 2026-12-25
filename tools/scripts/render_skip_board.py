#!/usr/bin/env python3
"""Render a clean Big4/Gartner-style SVG board when a CI workflow fast-skips."""

from __future__ import annotations

import argparse
import html
from pathlib import Path


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def render_skip_svg(title: str, subtitle: str, badge: str, reason: str, details: str) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="236" viewBox="0 0 1200 236" role="img" aria-label="{_esc(title)}">
  <rect width="1200" height="236" fill="#FFFFFF" stroke="#D6DCE5" stroke-width="1"/>
  <rect width="1200" height="5" fill="#071E3D"/>
  <text x="44" y="34" font-family="Segoe UI, Arial, sans-serif" font-size="11" font-weight="700" letter-spacing="1.6" fill="#64748B">FAST PATH · NO FULL SCAN NEEDED</text>
  <text x="44" y="64" font-family="Georgia, Cambria, serif" font-size="24" font-weight="700" fill="#071E3D">{_esc(title)}</text>
  <text x="44" y="88" font-family="Segoe UI, Arial, sans-serif" font-size="12.5" fill="#475569">{_esc(subtitle)}</text>

  <rect x="980" y="32" width="176" height="32" rx="3" fill="#EEF6FF" stroke="#93C5FD" stroke-width="1"/>
  <text x="1068" y="52" text-anchor="middle" font-family="Consolas, Menlo, monospace" font-size="12" font-weight="700" fill="#1D4ED8">{_esc(badge)}</text>

  <line x1="44" y1="108" x2="1156" y2="108" stroke="#E2E8F0" stroke-width="1"/>

  <rect x="44" y="126" width="540" height="82" rx="3" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="1"/>
  <text x="64" y="150" font-family="Segoe UI, Arial, sans-serif" font-size="10.5" font-weight="700" letter-spacing="1.2" fill="#64748B">ЧТО ПРОИЗОШЛО</text>
  <text x="64" y="176" font-family="Segoe UI, Arial, sans-serif" font-size="14" font-weight="600" fill="#0F172A">{_esc(reason)}</text>

  <rect x="616" y="126" width="540" height="82" rx="3" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="1"/>
  <text x="636" y="150" font-family="Segoe UI, Arial, sans-serif" font-size="10.5" font-weight="700" letter-spacing="1.2" fill="#64748B">ПОЧЕМУ НЕТ ДРУГИХ БОРДОВ</text>
  <text x="636" y="176" font-family="Segoe UI, Arial, sans-serif" font-size="13.5" font-weight="500" fill="#334155">{_esc(details)}</text>
</svg>
'''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--preset", default="", choices=["", "sonar-no-bsl"])
    ap.add_argument("--title", default="")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--badge", default="SKIPPED")
    ap.add_argument("--reason", default="")
    ap.add_argument("--details", default="")
    args = ap.parse_args()

    if args.preset == "sonar-no-bsl":
        title = args.title or "SonarQube / BSL Audit — пропущен"
        badge = "FAST SKIP · 0 BSL"
        reason = args.reason or "В этом PR не изменены файлы .bsl / .os"
        details = args.details or "Полные борды строятся при правке кода 1С или на main"
    else:
        title = args.title or "Audit Board — skipped"
        badge = args.badge
        reason = args.reason or "Проверка пропущена"
        details = args.details or "Нет данных для полных бордов"

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        render_skip_svg(title, args.subtitle, badge, reason, details),
        encoding="utf-8",
    )
    print(f"Wrote skip board: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
