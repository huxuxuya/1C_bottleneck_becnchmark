#!/usr/bin/env python3
"""Conservative YAxUnit Test Impact Analysis for PR affected mode (#241)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

ALWAYS_ALL_PATTERNS = (
    "Configuration.mdo",
    "БенчмаркЗапуск",
    "БенчмаркЯдро",
    "БенчмаркХранилищеПрогонов",
    "БенчмаркИсторияНагрузки",
    "БенчмаркГенераторДанных",
    "БенчмаркТестыПодсистем",
    "tools/config/yaxunit",
    "tools/scripts/ci-run-yaxunit.ps1",
    "tools/scripts/yaxunit_shards.py",
)

IGNORED_NON_CODE = re.compile(
    r"(^docs/|\.md$|\.png$|\.svg$|^\.github/|Form\.form$|^tools/tests/test_ci_)"
)
PROBE_RE = re.compile(r"БенчмаркПроба(\d{3})")
SUBSYSTEM_TEST_TO_PROBE_NUM = {
    "БенчмаркТестПроцессораКод1С": "026",
    "БенчмаркТестСетиВызовСервера": "027",
    "БенчмаркТестСервераПроцессы": "029",
    "БенчмаркТестСервераФоновыеЗадания": "034",
    "БенчмаркТестСервераСменаПроцесса": "035",
    "БенчмаркТестСервераСменаПроцессаКлиентСервер": "035",
    "БенчмаркТестСервераСменаПроцессаВызовСервера": "035",
    "БенчмаркТестДискаФайлы": "042",
    "БенчмаркТестСУБДБлокировкаПоКлючу": "062",
    "БенчмаркТестСУБДШиринаБлокировок": "063",
    "БенчмаркТестСетиСерияВызововВызовСервера": "078",
    "БенчмаркТестСетиСерияВызововКлиентСервер": "078",
    "БенчмаркТестСУБДКонкуренцияЗаИтоги": "081",
    "БенчмаркТестПлатформыПраваДоступа": "083",
    "БенчмаркТестПлатформыРасширения": "084",
    "БенчмаркТестПлатформыПодписка": "084",
    "БенчмаркТестКлиентаФормаКлиент": "087",
    "БенчмаркТестСетиВебПубликацияКлиентСервер": "089",
    "БенчмаркТестСетиВебПубликацияВызовСервера": "089",
}
GUEST_RE = re.compile(r"Бенчмарк(Гость\d{2}|ОбменJSON)")
TEST_MOD_RE = re.compile(r"^edt/BenchmarkTests/src/CommonModules/([^/]+)/Module\.bsl$")
BM_MOD_RE = re.compile(r"^edt/benchmark/src/CommonModules/([^/]+)/Module\.bsl$")


def select_affected(
    changed_files: list[str],
    all_modules: list[str],
    smoke_modules: list[str],
) -> dict[str, Any]:
    norm_files = [c.replace("\\", "/").lstrip("./") for c in changed_files if c.strip()]
    if not norm_files:
        return {"scope": "all", "reason": "no-changed-files", "modules": all_modules}

    code_files = [f for f in norm_files if not IGNORED_NON_CODE.search(f)]
    if not code_files:
        return {"scope": "smoke", "reason": "no-bsl-code-changes", "modules": smoke_modules}

    for f in code_files:
        if any(pat in f for pat in ALWAYS_ALL_PATTERNS):
            return {"scope": "all", "reason": f"core-file:{f}", "modules": all_modules}

    selected = set(smoke_modules)
    matched_any = False

    for f in code_files:
        m_test = TEST_MOD_RE.match(f)
        if m_test:
            mod_name = m_test.group(1)
            if mod_name in all_modules:
                selected.add(mod_name)
                matched_any = True
                continue
            return {"scope": "all", "reason": f"unlisted-test-module:{mod_name}", "modules": all_modules}

        probe_num = None
        m_probe = PROBE_RE.search(f)
        if m_probe and f.endswith(".bsl"):
            probe_num = m_probe.group(1)
        else:
            m_bm = BM_MOD_RE.match(f)
            if m_bm and m_bm.group(1) in SUBSYSTEM_TEST_TO_PROBE_NUM:
                probe_num = SUBSYSTEM_TEST_TO_PROBE_NUM[m_bm.group(1)]
        if probe_num:
            hits = [m for m in all_modules if f"Проба{probe_num}" in m or probe_num in m]
            if hits:
                selected.update(hits)
                matched_any = True
                continue

        m_guest = GUEST_RE.search(f)
        if m_guest and f.endswith(".bsl"):
            token = m_guest.group(1)
            hits = [m for m in all_modules if token in m]
            if hits:
                selected.update(hits)
                matched_any = True
                continue

        return {"scope": "all", "reason": f"unmapped-file:{f}", "modules": all_modules}

    if not matched_any or len(selected) >= 15:
        return {"scope": "all", "reason": "broad-or-empty-selection", "modules": all_modules}

    ordered = [m for m in all_modules if m in selected]
    return {"scope": "affected", "reason": "ok", "modules": ordered}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--changed-files", required=True)
    ap.add_argument("--all-config", default="tools/config/yaxunit.json")
    ap.add_argument("--smoke-config", default="tools/config/yaxunit-smoke.json")
    ap.add_argument("--out-config", default="")
    args = ap.parse_args(argv)

    all_cfg = json.loads(Path(args.all_config).read_text(encoding="utf-8-sig"))
    smoke_cfg = json.loads(Path(args.smoke_config).read_text(encoding="utf-8-sig"))
    all_mods = list(all_cfg.get("filter", {}).get("modules", []))
    smoke_mods = list(smoke_cfg.get("filter", {}).get("modules", []))
    changed = Path(args.changed_files).read_text(encoding="utf-8-sig").splitlines()

    res = select_affected(changed, all_mods, smoke_mods)
    if args.out_config and res["scope"] == "affected":
        out_cfg = json.loads(json.dumps(all_cfg))
        out_cfg["filter"]["modules"] = res["modules"]
        Path(args.out_config).write_text(json.dumps(out_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
