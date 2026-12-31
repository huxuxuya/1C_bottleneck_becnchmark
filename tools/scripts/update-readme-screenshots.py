#!/usr/bin/env python3
"""Update docs/images/ and the screenshot gallery in README.md from a UI run."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
README_PATH = ROOT / "README.md"
DOCS_IMAGES = ROOT / "docs/images"

START_MARKER = "<!-- SCREENSHOTS:START -->"
END_MARKER = "<!-- SCREENSHOTS:END -->"

# Mapping: (candidate filenames in priority order, target in docs/images, title)
SCREENSHOT_MAP = [
    (("01-initial.png", "form-1440x900-start.png"), "ui-diagnosis.png", "Вкладка «Стенд»"),
    (
        ("02-after-run.png", "form-1440x900-measurements.png"),
        "ui-after-run.png",
        "Вкладка «Общие замеры»",
    ),
]


def git_short_rev() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return out.strip()
    except Exception:
        return "unknown"


def update_readme(copied: list[tuple[str, str]]) -> None:
    text = README_PATH.read_text(encoding="utf-8")
    if START_MARKER not in text or END_MARKER not in text:
        raise SystemExit(
            f"Markers {START_MARKER} / {END_MARKER} not found in {README_PATH}"
        )

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rev = git_short_rev()

    lines = [
        START_MARKER,
        f"*Актуальные скриншоты интерфейса (ревизия `{rev}`, обновлено {stamp}):*",
        "",
        "| Экран | Снимок |",
        "|---|---|",
    ]
    for target_name, title in copied:
        lines.append(f"| **{title}** | ![{title}](docs/images/{target_name}) |")
    lines.append(END_MARKER)

    before, rest = text.split(START_MARKER, 1)
    _, after = rest.split(END_MARKER, 1)
    README_PATH.write_text(before + "\n".join(lines) + after, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "dirs",
        nargs="+",
        help="One or more UI run directories containing 01-initial.png, 02-after-run.png, etc.",
    )
    args = parser.parse_args()

    DOCS_IMAGES.mkdir(parents=True, exist_ok=True)
    copied: list[tuple[str, str]] = []

    def find_source(*src_names: str) -> Path | None:
        found: Path | None = None
        for src_name in src_names:
            for d in args.dirs:
                candidate = Path(d) / src_name
                if candidate.is_file() and candidate.stat().st_size > 0:
                    found = candidate
            if found is not None:
                return found
        return None

    after_run = find_source(
        "02-after-run.png", "form-1440x900-measurements.png"
    )
    if after_run is None:
        print(
            "Предупреждение: верифицированный кадр второй вкладки "
            "(02-after-run.png / form-1440x900-measurements.png) не найден; "
            "обновление README пропущено.",
            file=sys.stderr,
        )
        return 0

    for candidates, dst_name, title in SCREENSHOT_MAP:
        found = find_source(*candidates)
        if found is not None:
            shutil.copyfile(found, DOCS_IMAGES / dst_name)
            copied.append((dst_name, title))

    if not copied:
        print("Не найдено ни одного скриншота для обновления.", file=sys.stderr)
        return 1

    # Issue #32: кадр после прогона обязан отличаться от стартового экрана;
    # байт-идентичная пара означает, что прогон не изменил форму (старый
    # прогон, сработавший не тот клик) — публикацию такой пары запрещаем.
    #PAIR: 01-initial и 02-after-run сравниваем в одном каталоге прогона,
    # чтобы не смешивать кадры разных прогонов (tabs-каталог и run-каталог).
    initial: Path | None = None
    if after_run is not None:
        for init_name in ("01-initial.png", "form-1440x900-start.png"):
            same_dir_candidate = Path(after_run.parent) / init_name
            if same_dir_candidate.is_file():
                initial = same_dir_candidate
                break
    if initial is None:
        initial = find_source("01-initial.png", "form-1440x900-start.png")
    if initial is not None and after_run is not None:
        if initial.read_bytes() == after_run.read_bytes():
            print(
                f"Ошибка: {initial.name} и {after_run.name} байт-идентичны — "
                "прогон не изменил экран. Проверьте запуск прогона и повторите съёмку.",
                file=sys.stderr,
            )
            return 1

    update_readme(copied)
    print(f"Обновлено скриншотов: {len(copied)} -> {DOCS_IMAGES} и {README_PATH.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
