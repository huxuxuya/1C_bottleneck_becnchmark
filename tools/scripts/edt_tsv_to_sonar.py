#!/usr/bin/env python3
"""Convert 1C:EDT validation TSV reports to SonarQube Generic Issue Import JSON."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT_TO_DIR = {
    "ОбщийМодуль": "CommonModules",
    "Обработка": "DataProcessors",
    "Документ": "Documents",
    "Справочник": "Catalogs",
    "РегистрСведений": "InformationRegisters",
    "РегистрНакопления": "AccumulationRegisters",
    "ОбщаяФорма": "CommonForms",
    "ОбщаяКоманда": "CommonCommands",
    "Роль": "Roles",
    "Подсистема": "Subsystems",
    "HTTPСервис": "HTTPServices",
    "WebСервис": "WebServices",
    "Отчет": "Reports",
}

SEVERITY_MAP = {
    "БЛОКИРУЮЩАЯ": "BLOCKER",
    "BLOCKER": "BLOCKER",
    "КРИТИЧЕСКАЯ": "CRITICAL",
    "CRITICAL": "CRITICAL",
    "ЗНАЧИТЕЛЬНАЯ": "MAJOR",
    "MAJOR": "MAJOR",
    "НЕЗНАЧИТЕЛЬНАЯ": "MINOR",
    "MINOR": "MINOR",
    "ТРИВИАЛЬНАЯ": "INFO",
    "TRIVIAL": "INFO",
    "INFO": "INFO",
    "ERROR": "BLOCKER",
    "ОШИБКА КОНФИГУРАЦИИ": "BLOCKER",
    "WARNING": "MAJOR",
}

LINE_RE = re.compile(r"(\d+)")


def map_type(category: str) -> str:
    cat = category.upper()
    if "ОШИБКА" in cat or "ERROR" in cat:
        return "BUG"
    if "БЕЗОПАСНОСТЬ" in cat or "SECURITY" in cat:
        return "VULNERABILITY"
    return "CODE_SMELL"


def resolve_bsl_path(repo_root: Path, project: str, obj_path: str) -> str | None:
    """Map an EDT Russian object path like ОбщийМодуль.Имя.Модуль to a repo-relative file path."""
    parts = [p for p in obj_path.strip().split(".") if p]
    if len(parts) < 2:
        return None

    base = repo_root / "edt" / project / "src"
    if not base.is_dir():
        return None

    root_dir = ROOT_TO_DIR.get(parts[0])
    if not root_dir:
        return None

    obj_name = parts[1]
    obj_dir = base / root_dir / obj_name

    # CommonModule: ОбщийМодуль.<Name>.Модуль
    if parts[0] == "ОбщийМодуль":
        candidate = obj_dir / "Module.bsl"
        return candidate.relative_to(repo_root).as_posix() if candidate.is_file() else None

    # Form module: Обработка.<Name>.Форма.<FormName>.Форма.Модуль
    if "Форма" in parts and parts[-1] == "Модуль":
        form_idx = parts.index("Форма")
        if form_idx + 1 < len(parts):
            form_name = parts[form_idx + 1]
            candidate = obj_dir / "Forms" / form_name / "Module.bsl"
            if candidate.is_file():
                return candidate.relative_to(repo_root).as_posix()

    # Object / Manager / Command module fallback
    if parts[-1] == "Модуль":
        for name in ("ObjectModule.bsl", "ManagerModule.bsl", "Module.bsl"):
            candidate = obj_dir / name
            if candidate.is_file():
                return candidate.relative_to(repo_root).as_posix()

    return None


def convert_tsv(tsv_path: Path, repo_root: Path) -> tuple[list[dict], int]:
    issues: list[dict] = []
    skipped = 0

    for raw_line in tsv_path.read_text(encoding="utf-8-sig").splitlines():
        if not raw_line.strip():
            continue
        cols = raw_line.split("\t")
        if len(cols) < 8:
            skipped += 1
            continue

        _ts, severity_raw, category, project, rule_id, obj_path, loc_raw, message = cols[:8]
        rel_path = resolve_bsl_path(repo_root, project.strip(), obj_path)
        if not rel_path:
            skipped += 1
            continue

        m = LINE_RE.search(loc_raw)
        line_num = int(m.group(1)) if m else 1
        if line_num < 1:
            line_num = 1

        issues.append(
            {
                "engineId": "1c-edt",
                "ruleId": rule_id.strip() or "edt-issue",
                "severity": SEVERITY_MAP.get(severity_raw.strip().upper(), "MINOR"),
                "type": map_type(category),
                "primaryLocation": {
                    "message": message.strip() or rule_id.strip(),
                    "filePath": rel_path,
                    "textRange": {"startLine": line_num},
                },
            }
        )

    return issues, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tsv", nargs="+", type=Path, help="Input EDT validation TSV file(s)")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("build/sonar/edt-issues.json"),
        help="Output SonarQube Generic Issue Import JSON path",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path.cwd(),
        help="Repository root used to resolve relative file paths",
    )
    args = parser.parse_args(argv)

    repo_root = args.repo_root.resolve()
    all_issues: list[dict] = []
    total_skipped = 0

    for tsv in args.tsv:
        if not tsv.is_file():
            print(f"WARN: TSV not found, skipping: {tsv}", file=sys.stderr)
            continue
        issues, skipped = convert_tsv(tsv, repo_root)
        all_issues.extend(issues)
        total_skipped += skipped
        print(f"{tsv.name}: {len(issues)} issues mapped, {skipped} skipped (non-BSL or unresolved)")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps({"issues": all_issues}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Wrote {len(all_issues)} issues to {args.output} (skipped {total_skipped})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
