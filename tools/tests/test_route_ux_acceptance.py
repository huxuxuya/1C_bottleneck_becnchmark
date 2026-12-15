"""U1-acceptance: independent data etalons for route UX release (R01-R09).

Expected results derive from ux-release.md (U0-U5, R01-R09), acceptance.md,
first-screen.md (V01), tree-rework.md (H01-H06), minimal.md (M01-M08) and --
since reconciliation -- the probes contract on disk:
БенчмаркКаталогДиагностики.КаталогПоПрофилю (nodes carry UI02 fields verbatim
plus Этап/ДоступноПоПрофилю/ВПрофиле/КодТочки) and its mirror
tools/tests/test_route_ux_catalog.py. This file imports NO product code and
starts no live client; fixtures are synthetic data. Live frames belong to
U5; synthetic_proves_*=false pins in fixture 05 forbid false-green upgrades.

Reconciliation decisions (lead): roots = 7 T1 sections node-section-*
(Сеть and Хранилище separate); entries node-<slug>, operations .operation;
stages Базовая (main+L2) / Уточнение (L3) / Углубление (rest); 081 primary
in locks + reference under doc-posting (B01: one measurement_id, two
node_ids, counted once); plan nodes carry no Значение/Бюджет (pin kept);
start label «Запустить быструю диагностику» for both profiles (ux-release
priority). Expectations are NOT weakened to match implementation.
"""

import ast
import copy
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks" / "fixtures" / "route-ux"
STDLIB = {"ast", "copy", "hashlib", "json", "unittest", "pathlib", "re", "decimal"}

START_LABEL = "Запустить быструю диагностику"
EXPECTED_ROOT_KEYS = [
    "node-section-server-1c", "node-section-database", "node-section-storage",
    "node-section-network", "node-section-client",
    "node-section-app-operations", "node-section-load-tests",
]
EXPECTED_ROOT_TITLES = [
    "Сервер 1С", "База данных", "Хранилище", "Сеть",
    "Клиент", "Прикладные операции", "Нагрузочные испытания",
]
EXPECTED_PRIMARIES = {
    "node-doc-posting.operation": ("DOC_POSTING", "080"),
    "node-bsl-adaptive-speed.operation": ("BSL_ADAPTIVE_SPEED", "026"),
    "node-mem-collection.operation": ("MEM_COLLECTION", "033"),
    "node-db-point-query.operation": ("DB_POINT_QUERY", "047"),
    "node-db-join-sort.operation": ("DB_JOIN_SORT", "054"),
    "node-tx-split-commit.operation": ("TX_SPLIT_COMMIT", "059"),
    "node-tx-batch-commit.operation": ("TX_BATCH_COMMIT", "060"),
}
EXPECTED_AVAILABILITY = {
    "guest-fast-single": {"node-bsl-adaptive-speed.operation"},
    "guest-posting": {"node-tx-split-commit.operation", "node-tx-batch-commit.operation"},
}
GROUP_STAGES = {"", "Уточнение"}  # "" everywhere except stability/load-impact subgroups
OPERATION_STAGES = {"Базовая", "Уточнение", "Углубление"}
BSL_OP_KEY = "node-bsl-adaptive-speed.operation"
BSL_PATH_KEYS = ["node-section-server-1c", "node-section-server-1c.processor",
                 "node-bsl-adaptive-speed", BSL_OP_KEY]
BSL_PATH_TITLES = ["Сервер 1С", "Процессор", "Вычисления BSL"]
BSL_EXPANDED_KEYS = [["node-section-server-1c"],
                     ["node-section-server-1c", "node-section-server-1c.processor"],
                     ["node-section-server-1c", "node-section-server-1c.processor",
                      "node-bsl-adaptive-speed"]]
PRIMARY_081 = "node-tx-batch-commit.register-contention"
REFERENCE_081 = "node-doc-posting.register-contention-reference"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def flatten(tree, keys=()):
    for node in tree:
        path = keys + (node["node_key"],)
        yield path, node
        yield from flatten(node.get("children", []), path)


def catalog_digest(tree):
    canon = json.dumps(tree, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canon).hexdigest()


def find_by_key(tree, key):
    for path, node in flatten(tree):
        if node.get("node_key") == key:
            return path, node
    return None, None


def _require(cond, msg):
    if not cond:
        raise AssertionError(msg)


def validate_catalog(tree):
    """Probes contract + ux-release U2: node-section-* roots, node-<slug>
    entries, .operation primaries, 3 stages, plan carries no facts/budget."""
    _require(bool(tree), "catalog tree is empty")
    _require([n["node_key"] for n in tree] == EXPECTED_ROOT_KEYS,
             f"root keys drifted from probes contract: {[n['node_key'] for n in tree]}")
    _require([n["title"] for n in tree] == EXPECTED_ROOT_TITLES, "root titles drifted")
    keys = [n["node_key"] for _, n in flatten(tree)]
    _require(len(keys) == len(set(keys)), f"duplicate node_key in catalog: {keys}")
    primaries = {}
    base_leaves = []
    for path, node in flatten(tree):
        where = node["node_key"]
        _require(node.get("kind") in ("Группа", "Операция"),
                 f"{where}: kind must be verbatim Группа/Операция, got {node.get('kind')!r}")
        _require(node.get("state_code") == "НеЗапускалось",
                 f"{where}: plan state_code must be verbatim НеЗапускалось")
        _require(node.get("measurement_id") is None and node.get("fact_value") is None
                 and node.get("fact_unit") is None, f"{where}: plan node carries a fact")
        _require("budget_value" not in node and "Значение" not in node and "Бюджет" not in node,
                 f"{where}: plan node must carry no budget/value fields (probes pin kept)")
        if node["kind"] == "Группа":
            _require(node.get("stage") in GROUP_STAGES,
                     f"{where}: group stage {node.get('stage')!r}")
        else:
            _require(node.get("stage") in OPERATION_STAGES,
                     f"{where}: operation stage must be Базовая/Уточнение/Углубление")
        if node.get("category") == "ОсновнаяОперация":
            primaries[where] = (node.get("point_code"), node.get("probe_code"))
            _require(node.get("stage") == "Базовая", f"{where}: primary must be Базовая")
            _require(where.endswith(".operation"), f"{where}: primary key must end .operation")
        elif node["kind"] == "Операция" and node.get("stage") == "Базовая":
            base_leaves.append(where)
        if node.get("reference_only"):
            _require(node.get("primary_node_key") == PRIMARY_081
                     and node.get("point_code") == "REGISTER_CONTENTION"
                     and node.get("probe_code") == "081" and node.get("stage") == "Уточнение",
                     f"{where}: 081 reference must mirror primary point/stage")
    _require(primaries == EXPECTED_PRIMARIES, f"seven primaries drifted: {primaries}")
    _require(base_leaves == ["node-db-point-query.db-index-cover-proxy"],
             f"L2 base leaf (053) drifted: {base_leaves}")
    # Parent links verbatim: nesting parent == parent_key; roots -> route-root.
    for node in tree:
        _require(node.get("parent_key") == "route-root", f"{node['node_key']}: root parent")
    for _path, node in flatten(tree):
        for child in node.get("children", []):
            _require(child.get("parent_key") == node["node_key"],
                     f"{child['node_key']}: parent_key != nesting parent")
    # 081 primary in locks, reference under doc-posting (lead decision 2).
    ppath, primary = find_by_key(tree, PRIMARY_081)
    _require(primary is not None and primary["parent_key"] == "node-section-database.writing.locks"
             and primary["category"] == "Блокировка" and primary["point_code"] == "REGISTER_CONTENTION"
             and primary["probe_code"] == "081" and primary["stage"] == "Уточнение",
             "081 primary must live in locks per probes contract")
    _require("node-section-database.writing.locks" in ppath, "081 primary path via locks")
    rpath, ref = find_by_key(tree, REFERENCE_081)
    _require(ref is not None and ref["parent_key"] == "node-doc-posting"
             and ref["node_key"] != PRIMARY_081, "081 reference under doc-posting, distinct node_id")
    _require("node-section-app-operations" in rpath, "081 reference path via app-operations")
    # At least one real path to an operation before any run (R01).
    path, node = find_by_key(tree, BSL_OP_KEY)
    _require(node is not None and list(path) == BSL_PATH_KEYS, f"BSL operation path drifted: {path}")
    return keys


def validate_no_history_case(case, tree):
    exp, inp = case["expected"], case["input"]
    where = case["case_id"]
    validate_catalog(tree)
    _require(exp.get("catalog_visible") is True and exp.get("empty_frame") is False, where)
    _require(exp.get("selected_node_key") == BSL_OP_KEY, f"{where}: selected operation key")
    _require(exp.get("selected_path_keys") == BSL_PATH_KEYS, f"{where}: selected path keys")
    _require(exp.get("selected_path_titles_presentation") == BSL_PATH_TITLES,
             f"{where}: presentation path (entry+.operation collapsed)")
    _require(exp.get("expanded_path_keys") == BSL_EXPANDED_KEYS, f"{where}: expanded keys")
    _require(exp.get("expanded_before_any_user_action") is True, where)
    _require(exp.get("primary_commands") == [START_LABEL],
             f"{where}: exactly one start command {START_LABEL!r} required")
    _require(exp.get("primary_command_profile_code") == inp.get("profile_code"),
             f"{where}: command profile must equal input profile")
    _require(inp.get("profile_code") in EXPECTED_AVAILABILITY, where)
    avail = {k for k, v in exp.get("primary_availability_by_profile", {}).items() if v}
    _require(set(exp.get("primary_availability_by_profile", {})) == set(EXPECTED_PRIMARIES),
             f"{where}: availability must pin all 7 primaries")
    _require(avail == EXPECTED_AVAILABILITY[inp["profile_code"]],
             f"{where}: ДоступноПоПрофилю primaries {avail} != probes snapshot "
             f"{EXPECTED_AVAILABILITY[inp['profile_code']]}")
    _require(inp.get("run_id") is None and inp.get("measurements") == [], where)
    for flag in ("calls_on_open", "jobs_started_on_open", "fictional_results",
                 "plan_nodes_counted_as_measurements"):
        _require(exp.get(flag) == 0, f"{where}: {flag} must be 0")
    _require(exp.get("fake_run_created") is False, where)
    _, node = find_by_key(tree, exp["selected_node_key"])
    card = exp["card"]
    _require(card["title"] == node["title"] and card["stage"] == node["stage"] == "Базовая"
             and card["state_code"] == "НеЗапускалось" and card["fact_value"] is None
             and card["fact_unit"] is None, f"{where}: card must mirror unrun BSL operation")


def _structure(node):
    return (node["node_key"], node.get("parent_key"), node["title"], node.get("kind"),
            node.get("category"), node.get("stage"), node.get("point_code"),
            node.get("probe_code"), node.get("entry_id"),
            node.get("reference_to") or node.get("primary_node_key"),
            tuple(_structure(c) for c in node.get("children", [])))


def validate_merged(fx, catalog):
    exp, inp = fx["expected"], fx["input"]
    merged = exp["merged_tree"]
    _require([_structure(n) for n in merged] == [_structure(n) for n in catalog],
             "merged tree must have exactly the catalog structure/keys/stages/parents")
    by_point = {m["point_code"]: m for m in inp["measurements"]}
    measured_keys = set()
    for m in inp["measurements"]:
        measured_keys.add(m["node_key"])
        if m.get("also_node_key"):
            measured_keys.add(m["also_node_key"])
    seen_ids, counted = [], []
    for _path, node in flatten(merged):
        if node["node_key"] in measured_keys:
            m = next(mm for mm in inp["measurements"]
                     if mm["node_key"] == node["node_key"] or mm.get("also_node_key") == node["node_key"])
            _require(node["measurement_id"] == m["measurement_id"]
                     and node["fact_value"] == m["value"] and node["fact_unit"] == m["unit"]
                     and node["point_code"] == m["point_code"],
                     f"fact mismatch at {node['node_key']}")
            seen_ids.append(node["measurement_id"])
            if node.get("category") == "ОсновнаяОперация":
                counted.append((node["point_code"], node["measurement_id"]))
        else:
            _require(node.get("measurement_id") is None and node.get("fact_value") is None
                     and node.get("state_code") == "НеЗапускалось",
                     f"unmeasured node {node['node_key']} gained a fact")
    _require(len(set(seen_ids)) == len(set(seen_ids)) == 5,
             f"unique measurement ids drifted: {seen_ids}")
    _require(seen_ids.count(by_point["REGISTER_CONTENTION"]["measurement_id"]) == 2,
             "081 must appear on exactly primary+reference nodes with one id (B01)")
    cov = exp["coverage"]
    _require(cov["denominator"] == 7 and cov["numerator"] == len(counted) == 3,
             f"coverage must count only 3 measured primaries of 7, got {cov}")
    _require(cov["counted_point_codes"] == [c for c, _ in counted], "coverage counted codes")
    _require(cov["counted_measurement_ids"] == [i for _, i in counted], "coverage counted ids")
    _require(cov["plan_nodes_counted"] == 0 and cov["refinement_facts_counted"] == 0, "coverage leaks")
    shared = exp["shared_081"]
    _require(shared["primary_node_key"] == PRIMARY_081
             and shared["reference_node_key"] == REFERENCE_081
             and shared["node_occurrences"] == 2 and shared["unique_measurement_count"] == 1
             and shared["coverage7_contribution"] == 0
             and shared["measurement_id"] == by_point["REGISTER_CONTENTION"]["measurement_id"],
             "B01 081 pin: one id, two node_ids, no second coverage contribution")
    _require(exp.get("duplicate_nodes_added") == 0 and exp.get("duplicate_measurements") == 0
             and exp.get("launched_during_viewing") == 0, "R03 duplicates/launches")
    _require(exp.get("selected_node_key") == BSL_OP_KEY
             and exp.get("selected_path_keys") == BSL_PATH_KEYS
             and exp.get("expanded_path_keys") == BSL_EXPANDED_KEYS
             and exp.get("parents_visible") is True and exp.get("catalog_visible") is True, "R03 visibility")
    card = exp["card"]
    main = by_point["BSL_ADAPTIVE_SPEED"]
    _require(card["node_key"] == BSL_OP_KEY and card["stage"] == "Базовая",
             "stage must remain in the card after measurement")
    _require(card["fact_value"] == main["value"] == 630
             and card["budget_value"] == main["budget"] == 500
             and card["fact_unit"] == "нс/итерацию", "R03 card numbers")
    _require(card["deviation_text"] == "Время выше цели на 26%", "R03 deviation text (630 vs 500)")
    _require(START_LABEL not in card["primary_commands"]
             and card["primary_commands"] == ["Повторить расчёт в покое"],
             "R03: stale start action must not remain as card primary")
    _require(exp["evidence"]["run_id"] == inp["run_id"]
             and exp["evidence"]["run_date"] == inp["run_date"]
             and exp["evidence"]["methodology_version"] == inp["methodology_version"],
             "R03 evidence id/date/version")


def validate_case(case, catalog, digest):
    exp, where = case["expected"], case["case_id"]
    if where == "reopen-same-state":
        a, b = exp["snapshots"]
        _require(a == b, "R01 reopen: snapshots must be identical")
        _require(a["catalog_digest_sha256_canonical"] == digest == b["catalog_digest_sha256_canonical"],
                 "R01 reopen: digest must equal fixture01 catalog digest")
        _require(a["selected_node_key"] == BSL_OP_KEY
                 and a["expanded_path_keys"] == BSL_EXPANDED_KEYS, "R01 reopen selection")
        _require(exp["catalog_identical_on_reopen"] is True
                 and exp["calls_on_open"] == 0 and exp["jobs_started_on_open"] == 0
                 and exp["fictional_results"] == 0, "R01 reopen flags")
    elif where == "navigation-r02":
        keys = {n["node_key"] for _, n in flatten(catalog)}
        _require(set(exp["stages_reachable"]) == {"Базовая", "Уточнение", "Углубление"},
                 "R02 must reach all three probes stages")
        for step in exp["steps"]:
            _require(step["node_key"] in keys and step["launched"] is False,
                     f"R02 step {step['action']} launches or unknown key")
        _require(exp["launched_total"] == 0 and exp["card_node_key_matches_selection"] is True
                 and exp["nodes_collapsible"] is True, "R02 flags")
        _require([s["action"] for s in exp["steps"]] ==
                 ["expand_neighbour_group", "select_leaf_by_mouse", "select_leaf_by_keyboard",
                  "select_refinement_leaf", "select_deepening_leaf", "return_to_basic_leaf"],
                 "R02 step sequence")
    elif where == "history-read-error":
        _require(exp["catalog_available"] is True and exp["catalog_visible"] is True
                 and exp["history_available"] is False, "R06 history-error availability split")
        _require(exp["error_reason_code"] == "history_read_failed"
                 and exp["error_reason_visible"] is True
                 and exp["retry_action"] == "Повторить чтение истории", "R06 history-error retry")
        _require(exp["claims_no_history"] is False and exp["empty_frame"] is False
                 and exp["false_norm"] is False and exp["foreign_data_mixed"] is False,
                 "R06 history-error must not claim empty history")
        _require(len(EXPECTED_ROOT_KEYS) >= exp["tree_titles_visible_count_min"], "R06 roots visible")
    elif where == "catalog-unavailable":
        _require(exp["catalog_available"] is False and exp["catalog_visible"] is False
                 and exp["error_visible"] is True, "R06 catalog-unavailable visibility")
        _require(exp["error_reason_code"] == "catalog_unavailable"
                 and exp["error_reason_code"] != "history_read_failed"
                 and exp["retry_action"] == "Повторить загрузку каталога", "R06 catalog retry")
        _require(exp["presentation"] == "explicit_error_with_retry"
                 and exp["silent_empty_frame"] is False and exp["claims_no_history"] is False
                 and exp["false_norm"] is False, "R06 catalog-unavailable presentation")
    elif where == "old-history-outside-catalog":
        old = case["input"]["old_measurements"][0]
        catalog_points = {n.get("point_code") for _, n in flatten(catalog)}
        catalog_keys = {n["node_key"] for _, n in flatten(catalog)}
        _require(old["point_code"] not in catalog_points and old["point_code"] not in catalog_keys,
                 "old key must really be outside the catalog")
        _require(exp["catalog_digest_sha256_canonical"] == digest
                 and exp["catalog_unchanged"] is True and exp["old_key_in_catalog"] is False,
                 "R06 old history must not alter catalog")
        _require(exp["preserve_location"] == "Прочие наблюдения (детали)"
                 and exp["fact_preserved_verbatim"] is True
                 and exp["merged_into_catalog_node"] is False
                 and exp["counted_in_coverage_7"] is False
                 and exp["duplicate_nodes_added"] == 0, "R06 old history preserved separately")
    elif where == "run-without-data":
        _require(case["input"]["measurements"] == [], "R06 empty run input")
        _require(exp["catalog_digest_sha256_canonical"] == digest
                 and exp["catalog_visible"] is True and exp["empty_frame"] is False, "R06 empty run catalog")
        _require(exp["selected_measurement_id"] is None and exp["main_deviation"] is None
                 and exp["fabricated_deviation"] is False and exp["false_norm"] is False,
                 "R06 empty run: no fabricated deviation/norm")
        _require(exp["coverage"] == {"numerator": 0, "denominator": 7, "counted_measurement_ids": []},
                 "R06 empty run coverage")
    else:
        raise AssertionError(f"unknown case {where}")


def validate_executor(fx):
    exp, inp = fx["expected"], fx["input"]
    _require(exp["single_call"] == {"command": START_LABEL,
                                     "profile_code": inp["profile_code"], "call_count_total": 1},
             "R04: exactly one call with the input profile")
    _require([s["step_id"] for s in exp["steps"]] ==
             ["plan-known", "waiting-no-lines", "partial", "completed"], "R04 step sequence")
    plan = set(inp["plan_step_point_codes"])
    for step in exp["steps"]:
        where = step["step_id"]
        _require(step["catalog_visible"] is True, f"R04 {where}: tree must not disappear")
        _require(step["false_norm"] is False, f"R04 {where}: false norm")
        _require(len(step["primary_commands"]) <= 1, f"R04 {where}: competing primaries")
        expected_calls = 0 if step["phase"] == "plan" else 1
        _require(step["call_count"] == expected_calls, f"R04 {where}: call count drifted")
        _require({line["point_code"] for line in step["lines_received"]} <= plan,
                 f"R04 {where}: lines outside known plan")
        if step["phase"] in ("waiting", "partial", "completed"):
            _require(step["start_allowed"] is False and step["repeat_start_forbidden"] is True,
                     f"R04 {where}: restart must be forbidden")
    _require(exp["steps"][1]["lines_received"] == [], "R04 waiting step must have zero lines")
    _require(exp["steps"][3]["all_plan_steps_received"] is True
             and {l["point_code"] for l in exp["steps"][3]["lines_received"]} == plan,
             "R04 completed step must contain every plan step")
    lost = exp["connection_lost"]
    _require(lost["catalog_visible"] is True and lost["restart_forbidden"] is True
             and lost["start_allowed"] is False and lost["call_count"] == 1
             and lost["primary_commands"] == ["Проверить состояние"]
             and lost["uncertainty_visible"] is True and lost["false_norm"] is False,
             "R04/A11: lost connection forbids restart, forces state check")


def validate_r05_r07_r08_r09(fx, catalog_case, merged_card):
    tokens = fx["forbidden_external_cause_tokens"]
    for case in fx["r05_cases"]:
        exp, where = case["expected"], case["case_id"]
        _require(len(exp["primary_commands"]) == 1, f"{where}: one primary")
        _require(exp.get("external_cause_claim") is None, f"{where}: external cause claimed")
        for tok in tokens:
            _require(tok not in json.dumps(exp, ensure_ascii=False), f"{where}: token {tok}")
        if where == "r05-deviation-control-unavailable":
            _require(case["input"]["control_available"] is False
                     and case["input"]["missing_condition_confirmed"] is True
                     and exp["missing_condition_named"] is True
                     and exp["claims_control_executed"] is False
                     and exp["outcome_visible"] is None, where)
        if where == "r05-deviation-control-available":
            _require(exp["primary_commands"] == ["Повторить расчёт в покое"]
                     and exp["claims_control_executed"] is False
                     and exp["outcome_visible"] is None, where)
        if where == "r05-norm":
            _require(exp["main_deviation"] is None and exp["fabricated_bottleneck"] is False, where)
    comp, incompat, pkg = fx["r07_cases"]
    _require(comp["expected"]["comparable"] is True
             and comp["expected"]["percent_time_higher"] == 20
             and round((600 - 500) / 500 * 100) == 20
             and comp["expected"]["direction_word"] == "выше", "R07/B03 arithmetic 600 vs 500")
    _require(incompat["expected"]["comparable"] is False
             and incompat["expected"]["percent_time_higher"] is None
             and "разный объём" in incompat["expected"]["refusal_reason_contains"], "R07/B04 refusal")
    ids = pkg["input"]["measurement_ids"]
    _require(pkg["expected"]["package_measurement_ids_unique_sorted"] == sorted(set(ids)),
             "R07 package ids must be unique+sorted")
    _require(pkg["expected"]["second_open_same_ids"] == pkg["expected"]["package_measurement_ids_unique_sorted"],
             "R07 package reopen stability")
    _require(pkg["expected"]["sent_outside"] is False
             and pkg["expected"]["synthetic_proves_live_open"] is False
             and "ПолучитьБайт" in pkg["expected"]["live_check_required"],
             "R07: synthetic must not masquerade as live preview proof")
    r08 = fx["r08_case"]["expected"]
    _require(r08["tree_stays_in_place"] is True and r08["horizontal_scroll"] is False
             and r08["status_fully_visible"] is True and r08["primary_command_fully_visible"] is True
             and r08["focus_visible"] is True and r08["details_return_preserves_selection"] is True
             and r08["synthetic_proves_layout"] is False, "R08 pins (layout proof stays live)")
    probe = fx["r09_probe"]
    ans = probe["expected_reviewer_answers"]
    _require(probe["recorded_before_comparison"] is True, "R09 answers recorded before comparison")
    _require(ans["will_launch"] == catalog_case["expected"]["primary_commands"][0] == START_LABEL,
             "R09 will_launch must match R01 etalon")
    _require(ans["magnitude"] == merged_card["deviation_text"]
             and ans["deviation_operation"] == merged_card["title"],
             "R09 answers must match R03 pinned facts")


def validate_frames(fx):
    rows = fx["rows"]
    by_crit = {}
    for row in rows:
        by_crit.setdefault(row["criterion"], []).append(row)
        _require(row["layer"] in ("live", "static", "blocked-by-env"),
                 f"{row['frame_id']}: unknown layer {row['layer']!r}")
        _require(bool(row["expected_effect"].strip()), f"{row['frame_id']}: expected effect")
        _require("{resolution}" in row["frame_name_pattern"]
                 and row["criterion"] in row["frame_name_pattern"], f"{row['frame_id']}: frame pattern")
        _require((ROOT / row["fixture_ref"]).exists(), f"{row['frame_id']}: fixture_ref must exist")
        _require(row.get("live_required") is True, f"{row['frame_id']}: live frame required for U5")
        if row["layer"] == "blocked-by-env":
            _require(bool(row.get("blocked_reason")), f"{row['frame_id']}: blocked needs reason")
        if row.get("before_any_click_expand_or_scroll"):
            _require(row.get("acceptable_if_auto_scrolled_or_expanded") is False,
                     f"{row['frame_id']}: post-scroll frame must not count as first")
    _require(set(by_crit) == {f"R0{i}" for i in range(1, 10)},
             f"frame checklist must cover R01-R09, got {sorted(by_crit)}")
    for crit in fx["resolutions_both_required_for"]:
        for row in by_crit[crit]:
            _require(row["resolutions"] == ["1280x720", "1440x900"],
                     f"{crit}: both resolutions required (ux-release U4)")
    for crit in ("R06", "R07", "R09"):
        for row in by_crit[crit]:
            _require("1280x720" in row["resolutions"], f"{crit}: at least 1280x720")
    firsts = {r["frame_id"] for r in rows if r.get("before_any_click_expand_or_scroll")}
    _require({"R01-F1-clean-first-open", "R01-F2-clean-reopen",
              "R03-F1-completed-first-open", "R09-F1-reviewer-clean-and-filled"} <= firsts,
             "V01 first-frame discipline rows missing")


class TestCatalogNoHistoryR01R02(unittest.TestCase):
    def setUp(self):
        self.fx = load("01-catalog-no-history.json")
        self.tree = self.fx["catalog_tree"]

    def test_catalog_shape_counts(self):
        validate_catalog(self.tree)
        nodes = list(flatten(self.tree))
        self.assertEqual(len(nodes), 50)
        primaries = [n for _, n in nodes if n.get("category") == "ОсновнаяОперация"]
        self.assertEqual(len(primaries), 7)
        stages = {n["stage"] for _, n in nodes if n["kind"] == "Операция"}
        self.assertEqual(stages, {"Базовая", "Уточнение", "Углубление"})
        self.assertTrue(self.fx["catalog_provenance"]["probes_contract_on_disk_at_fix_time"])
        self.assertEqual(self.fx["catalog_provenance"]["full_catalog_counts_from_mirror"],
                         {"nodes": 92, "operations": 66})

    def test_both_profiles_same_catalog_one_start(self):
        for case in self.fx["cases"]:
            validate_no_history_case(case, self.tree)
        self.assertEqual([c["input"]["profile_code"] for c in self.fx["cases"]],
                         ["guest-fast-single", "guest-posting"])

    def test_negative_invented_fact_rejected(self):
        bad = copy.deepcopy(self.tree)
        _, node = find_by_key(bad, BSL_OP_KEY)
        node["fact_value"] = 630
        with self.assertRaises(AssertionError):
            validate_catalog(bad)

    def test_negative_budget_field_in_plan_node_rejected(self):
        bad = copy.deepcopy(self.tree)
        _, node = find_by_key(bad, BSL_OP_KEY)
        node["budget_value"] = 500
        with self.assertRaises(AssertionError):
            validate_catalog(bad)

    def test_negative_wrong_root_key_rejected(self):
        bad = copy.deepcopy(self.tree)
        bad[0]["node_key"] = "server-1c"
        with self.assertRaises(AssertionError):
            validate_catalog(bad)

    def test_negative_081_as_duplicate_measurement_node_rejected(self):
        bad = copy.deepcopy(self.tree)
        _, ref = find_by_key(bad, REFERENCE_081)
        ref["primary_node_key"] = PRIMARY_081
        ref["node_key"] = PRIMARY_081  # duplicate key: no longer a distinct reference node
        with self.assertRaises(AssertionError):
            validate_catalog(bad)

    def test_negative_two_start_commands_rejected(self):
        bad = copy.deepcopy(self.fx["cases"][0])
        bad["expected"]["primary_commands"] = [START_LABEL, "Запустить диагностику"]
        with self.assertRaises(AssertionError):
            validate_no_history_case(bad, self.tree)

    def test_negative_profile_availability_mismatch_rejected(self):
        bad = copy.deepcopy(self.fx["cases"][1])  # guest-posting input
        bad["expected"]["primary_availability_by_profile"]["node-bsl-adaptive-speed.operation"] = True
        with self.assertRaises(AssertionError):
            validate_no_history_case(bad, self.tree)

    def test_negative_missing_root_rejected(self):
        bad = copy.deepcopy(self.tree)
        bad.pop()
        with self.assertRaises(AssertionError):
            validate_catalog(bad)


class TestCompletedMergeR03(unittest.TestCase):
    def setUp(self):
        self.catalog = load("01-catalog-no-history.json")["catalog_tree"]
        self.fx = load("02-completed-merge-r03.json")

    def test_merge_by_stable_keys_coverage_only_measurements(self):
        validate_merged(self.fx, self.catalog)

    def test_negative_duplicate_measurement_rejected(self):
        bad = copy.deepcopy(self.fx)
        _, node = find_by_key(bad["expected"]["merged_tree"], "node-db-point-query.operation")
        node["measurement_id"] = bad["expected"]["coverage"]["counted_measurement_ids"][0]
        with self.assertRaises(AssertionError):
            validate_merged(bad, self.catalog)

    def test_negative_plan_node_counted_in_coverage_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["expected"]["coverage"]["numerator"] = 4
        bad["expected"]["coverage"]["counted_point_codes"].append("MEM_COLLECTION")
        with self.assertRaises(AssertionError):
            validate_merged(bad, self.catalog)

    def test_negative_stage_dropped_from_card_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["expected"]["card"]["stage"] = None
        with self.assertRaises(AssertionError):
            validate_merged(bad, self.catalog)

    def test_negative_081_second_measurement_id_rejected(self):
        bad = copy.deepcopy(self.fx)
        _, ref = find_by_key(bad["expected"]["merged_tree"], REFERENCE_081)
        ref["measurement_id"] = "run-ux1-completed|REGISTER_CONTENTION|1|2"
        with self.assertRaises(AssertionError):
            validate_merged(bad, self.catalog)

    def test_negative_refinement_counted_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["expected"]["coverage"]["refinement_facts_counted"] = 1
        with self.assertRaises(AssertionError):
            validate_merged(bad, self.catalog)


class TestNegativesR01R02R06(unittest.TestCase):
    def setUp(self):
        self.catalog = load("01-catalog-no-history.json")["catalog_tree"]
        self.digest = catalog_digest(self.catalog)
        self.cases = {c["case_id"]: c for c in load("03-negatives-r01-r02-r06.json")["cases"]}

    def test_digest_matches_fixture01(self):
        self.assertEqual(self.digest, "d8177231af29c483c8bc8cdc615c6562deed1f826d13af0e4830fb864c06f5c7")
        self.assertEqual(len(self.cases), 6)

    def test_all_negative_cases_valid(self):
        for case in self.cases.values():
            validate_case(case, self.catalog, self.digest)

    def test_negative_reopen_divergence_rejected(self):
        bad = copy.deepcopy(self.cases["reopen-same-state"])
        bad["expected"]["snapshots"][1]["selected_node_key"] = "node-section-server-1c.processor"
        with self.assertRaises(AssertionError):
            validate_case(bad, self.catalog, self.digest)

    def test_negative_history_error_claiming_no_history_rejected(self):
        bad = copy.deepcopy(self.cases["history-read-error"])
        bad["expected"]["claims_no_history"] = True
        bad["expected"]["empty_frame"] = True
        with self.assertRaises(AssertionError):
            validate_case(bad, self.catalog, self.digest)

    def test_negative_silent_empty_catalog_rejected(self):
        bad = copy.deepcopy(self.cases["catalog-unavailable"])
        bad["expected"]["silent_empty_frame"] = True
        bad["expected"]["presentation"] = "empty_frame"
        with self.assertRaises(AssertionError):
            validate_case(bad, self.catalog, self.digest)

    def test_negative_old_history_merged_into_catalog_rejected(self):
        bad = copy.deepcopy(self.cases["old-history-outside-catalog"])
        bad["expected"]["merged_into_catalog_node"] = True
        bad["expected"]["counted_in_coverage_7"] = True
        with self.assertRaises(AssertionError):
            validate_case(bad, self.catalog, self.digest)

    def test_negative_false_norm_on_empty_run_rejected(self):
        bad = copy.deepcopy(self.cases["run-without-data"])
        bad["expected"]["false_norm"] = True
        bad["expected"]["main_deviation"] = "Вычисления BSL"
        with self.assertRaises(AssertionError):
            validate_case(bad, self.catalog, self.digest)

    def test_negative_navigation_launch_rejected(self):
        bad = copy.deepcopy(self.cases["navigation-r02"])
        bad["expected"]["steps"][1]["launched"] = True
        with self.assertRaises(AssertionError):
            validate_case(bad, self.catalog, self.digest)


class TestExecutorR04(unittest.TestCase):
    def setUp(self):
        self.fx = load("04-executor-r04.json")

    def test_plan_waiting_partial_completed_one_call(self):
        validate_executor(self.fx)

    def test_negative_second_call_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["expected"]["steps"][2]["call_count"] = 2
        bad["expected"]["single_call"]["call_count_total"] = 2
        with self.assertRaises(AssertionError):
            validate_executor(bad)

    def test_negative_tree_disappears_while_waiting_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["expected"]["steps"][1]["catalog_visible"] = False
        with self.assertRaises(AssertionError):
            validate_executor(bad)

    def test_negative_false_norm_on_partial_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["expected"]["steps"][2]["false_norm"] = True
        with self.assertRaises(AssertionError):
            validate_executor(bad)

    def test_negative_restart_after_connection_loss_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["expected"]["connection_lost"]["restart_forbidden"] = False
        bad["expected"]["connection_lost"]["start_allowed"] = True
        with self.assertRaises(AssertionError):
            validate_executor(bad)

    def test_negative_wrong_profile_in_single_call_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["expected"]["single_call"]["profile_code"] = "guest-posting"
        with self.assertRaises(AssertionError):
            validate_executor(bad)


class TestControlsCompareR05R07R08R09(unittest.TestCase):
    def setUp(self):
        self.fx = load("05-controls-compare-r05-r07-r08-r09.json")
        self.catalog_case = load("01-catalog-no-history.json")["cases"][0]
        self.merged_card = load("02-completed-merge-r03.json")["expected"]["card"]

    def test_all_cases_valid(self):
        validate_r05_r07_r08_r09(self.fx, self.catalog_case, self.merged_card)

    def test_negative_external_cause_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["r05_cases"][0]["expected"]["external_cause_claim"] = "гипервизор виноват"
        with self.assertRaises(AssertionError):
            validate_r05_r07_r08_r09(bad, self.catalog_case, self.merged_card)

    def test_negative_percent_on_incompatible_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["r07_cases"][1]["expected"]["percent_time_higher"] = 20
        with self.assertRaises(AssertionError):
            validate_r05_r07_r08_r09(bad, self.catalog_case, self.merged_card)

    def test_negative_synthetic_claimed_as_live_preview_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["r07_cases"][2]["expected"]["synthetic_proves_live_open"] = True
        with self.assertRaises(AssertionError):
            validate_r05_r07_r08_r09(bad, self.catalog_case, self.merged_card)

    def test_negative_wrong_reviewer_magnitude_rejected(self):
        bad = copy.deepcopy(self.fx)
        bad["r09_probe"]["expected_reviewer_answers"]["magnitude"] = "Время выше цели на 99%"
        with self.assertRaises(AssertionError):
            validate_r05_r07_r08_r09(bad, self.catalog_case, self.merged_card)


class TestFrameChecklistAndCoverage(unittest.TestCase):
    EXPECTED_COVERAGE = {
        "01-catalog-no-history.json": {"R01", "R02"},
        "02-completed-merge-r03.json": {"R03"},
        "03-negatives-r01-r02-r06.json": {"R01", "R02", "R06"},
        "04-executor-r04.json": {"R04"},
        "05-controls-compare-r05-r07-r08-r09.json": {"R05", "R07", "R08", "R09"},
        "06-frame-checklist-r01-r09.json": {"R01", "R02", "R03", "R04", "R05", "R06", "R07", "R08", "R09"},
    }

    def test_frame_checklist_valid(self):
        validate_frames(load("06-frame-checklist-r01-r09.json"))

    def test_negative_missing_r09_row_rejected(self):
        bad = copy.deepcopy(load("06-frame-checklist-r01-r09.json"))
        bad["rows"] = [r for r in bad["rows"] if r["criterion"] != "R09"]
        with self.assertRaises(AssertionError):
            validate_frames(bad)

    def test_negative_single_resolution_for_r03_rejected(self):
        bad = copy.deepcopy(load("06-frame-checklist-r01-r09.json"))
        next(r for r in bad["rows"] if r["criterion"] == "R03")["resolutions"] = ["1280x720"]
        with self.assertRaises(AssertionError):
            validate_frames(bad)

    def test_negative_postscroll_first_frame_rejected(self):
        bad = copy.deepcopy(load("06-frame-checklist-r01-r09.json"))
        bad["rows"][0]["acceptable_if_auto_scrolled_or_expanded"] = True
        with self.assertRaises(AssertionError):
            validate_frames(bad)

    def test_coverage_map_exact_complete_r01_r09(self):
        union = set()
        for name, want in self.EXPECTED_COVERAGE.items():
            data = load(name)
            self.assertTrue(data["layer"].startswith("synthetic"), name)
            self.assertEqual(set(data["coverage"]), want, name)
            union |= want
        self.assertEqual(union, {f"R0{i}" for i in range(1, 10)})

    def test_sources_trace_to_contract_and_docs(self):
        refs = " ".join(" ".join(load(n)["source_refs"]) for n in self.EXPECTED_COVERAGE)
        for doc in ("ux-release.md", "acceptance.md", "first-screen.md",
                    "tree-rework.md", "minimal.md", "БенчмаркКаталогДиагностики",
                    "test_route_ux_catalog.py"):
            self.assertIn(doc, refs)

    def test_no_product_imports(self):
        tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
        mods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods.add(node.module.split(".")[0])
        self.assertTrue(mods <= STDLIB, f"non-stdlib imports: {mods - STDLIB}")


if __name__ == "__main__":
    unittest.main()
