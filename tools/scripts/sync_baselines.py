#!/usr/bin/env python3
"""Единый источник встроенных эталонов: проверка CommonTemplates/Эталон*/Template.txt и экспорт копий."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = ROOT / "edt/benchmark/src/CommonTemplates"

BASELINE_MAP = {
    "ЭталонCIFile": "ci-file.json",
    "ЭталонMacFile": "mac-file.json",
    "ЭталонMacDockerPG": "mac-docker-pg.json",
    "ЭталонMacHostDockerPG": "mac-host-docker-pg.json",
}


def check_baselines() -> int:
    errors: list[str] = []
    for template_name, out_name in BASELINE_MAP.items():
        path = TEMPLATES_DIR / template_name / "Template.txt"
        if not path.is_file():
            errors.append(f"Отсутствует макет эталона: {path.relative_to(ROOT)}")
            continue
        text = path.read_text(encoding="utf-8-sig")
        if "/Users/" in text or "C:\\Users\\" in text:
            errors.append(f"Локальный путь разработчика в {path.relative_to(ROOT)}")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            errors.append(f"Невалидный JSON в {path.relative_to(ROOT)}: {exc}")
            continue
        if not isinstance(data, dict) or not data.get("СхемаОбмена"):
            errors.append(f"Нет поля СхемаОбмена в {path.relative_to(ROOT)} ({out_name})")
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print(f"Эталоны проверены ({len(BASELINE_MAP)} шт., единый источник CommonTemplates).")
    return 0


def export_baselines(out_dir: Path) -> int:
    rc = check_baselines()
    if rc != 0:
        return rc
    out_dir.mkdir(parents=True, exist_ok=True)
    for template_name, out_name in BASELINE_MAP.items():
        src = TEMPLATES_DIR / template_name / "Template.txt"
        dst = out_dir / out_name
        dst.write_bytes(src.read_bytes())
    print(f"Эталоны выгружены в {out_dir}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Проверка и экспорт встроенных эталонов.")
    ap.add_argument("--check", action="store_true", help="Проверить эталоны в CommonTemplates.")
    ap.add_argument("--export", metavar="DIR", help="Экспортировать JSON-копии в каталог.")
    args = ap.parse_args(argv)
    if args.export:
        return export_baselines(Path(args.export))
    return check_baselines()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
