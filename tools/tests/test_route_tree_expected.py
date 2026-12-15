"""T3 independent etalons for route-tree rework (H01-H05).

Synthetic fixtures in benchmarks/fixtures/route-tree/ are the data under
test. Expectations below were fixed from tree-rework.md / first-screen.md /
acceptance.md BEFORE reading any T1/T2 tree implementation, and this file
imports no product code: it must stay green while T1/T2 are in flight and
must NOT be weakened to match a future implementation.

Validators here encode the documented rules (top level = semantic groups
only, no bare 'В бюджете' with skips/empty group, same measurement = one
coverage/package contribution, viewing launches nothing). Negative tests
mutate a copy of a fixture and require the validator to reject it, so a
weakened etalon cannot pass silently.

Layer: synthetic etalon only. Live client behaviour is T5, not this file.
"""

import copy
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks" / "fixtures" / "route-tree"

PROBE_TITLE = re.compile(r"^\d{3}$")
RULE_TITLE = re.compile(r"^R[1-7]$")
FORBIDDEN_TOP_TITLES = {"route-root", "Прогон"}


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def flatten(tree, prefix=(), ancestor_kinds=()):
    """Yield (path_tuple, node, ancestor_kinds) for every node."""
    for node in tree:
        path = prefix + (node["title"],)
        yield path, node, ancestor_kinds
        yield from flatten(node.get("children", []), path,
                           ancestor_kinds + (node.get("kind"),))


def validate_visible_tree(tree):
    """Rule 1/2: top level is semantic groups only; no probe/R1/root rows."""
    if not tree:
        raise AssertionError("visible tree is empty")
    for node in tree:
        title = node["title"]
        if node.get("kind") != "group":
            raise AssertionError(f"top-level node is not a group: {title!r}")
        if title in FORBIDDEN_TOP_TITLES or PROBE_TITLE.match(title) or RULE_TITLE.match(title):
            raise AssertionError(f"top-level title must be a semantic group, got {title!r}")
    seen = {}
    for path, node, ancestor_kinds in flatten(tree):
        mid = node.get("measurement_id")
        if mid:
            if mid in seen:
                raise AssertionError(f"measurement repeated in one visible tree: {mid} at {path} and {seen[mid]}")
            seen[mid] = path
        # Probe codes are allowed only in observation nodes strictly below
        # an operation (operation depth + 1 and deeper): never on a group/
        # subgroup (e.g. depth 2) and never on the operation node itself.
        if node.get("probe_codes"):
            if node.get("kind") == "operation" or "operation" not in ancestor_kinds:
                raise AssertionError(
                    f"probe_codes allowed only below an operation, got {path} kind={node.get('kind')!r}")
        if node.get("probe_code"):
            if node.get("kind") != "operation" or len(path) < 2:
                raise AssertionError(
                    f"probe_code allowed only on an operation node, got {path} kind={node.get('kind')!r}")
    return seen


def find_path(tree, titles):
    level = tree
    for title in titles:
        node = next((n for n in level if n["title"] == title), None)
        if node is None:
            return None
        level = node.get("children", [])
    return node


def validate_right_panel(panel, main):
    """H01 right panel: same operation, fact and goal in one unit."""
    if panel["title"] != main["title"]:
        raise AssertionError(f"right panel title {panel['title']!r} != operation {main['title']!r}")
    if panel["fact_value"] != main["value"] or panel["goal_value"] != main["budget"]:
        raise AssertionError("right panel fact/goal do not match the input measurement")
    if panel["fact_unit"] != main["unit"] or panel["goal_unit"] != main["unit"]:
        raise AssertionError("right panel fact/goal units must both equal the measurement unit")
    if not panel["question"].strip() or not panel["primary_action"].strip():
        raise AssertionError("right panel question/action must be non-empty")
    for stub in panel["stub_texts_forbidden"]:
        if stub in panel["question"] or stub in panel["primary_action"]:
            raise AssertionError(f"stub text in right panel: {stub!r}")


def validate_group_case(case):
    exp = case["expected"]
    label = exp["group_label"]
    children = case["input"].get("children", [])
    states = {c.get("measurement_state") for c in children}
    incomplete = bool(states & {"skipped", "unavailable", "missing"})
    if label.strip() == "В бюджете" and (incomplete or not children):
        raise AssertionError(f"{case['case']}: bare 'В бюджете' with skips/empty group")
    if incomplete and "пропуск" not in label.lower() and "огранич" not in label.lower():
        raise AssertionError(f"{case['case']}: incompleteness not shown in label {label!r}")
    if not children and exp.get("green"):
        raise AssertionError(f"{case['case']}: empty group is green")
    if case["case"] == "missing_node" and exp.get("substituted_first_row"):
        raise AssertionError("missing node substituted by first row")
    if case["case"] == "no_data_run" and exp.get("fabricated_deviation"):
        raise AssertionError("no-data run fabricates a deviation")
    if case["case"] in ("missing_node", "no_data_run"):
        if "selected_measurement_id" not in exp or exp["selected_measurement_id"] is not None:
            raise AssertionError(f"{case['case']}: selected_measurement_id must be pinned to None")


class TestH01Main026Path(unittest.TestCase):
    def setUp(self):
        self.data = load("01-h01-main-026-path.json")
        self.tree = self.data["expected"]["visible_tree"]

    def test_path_and_selection_before_any_action(self):
        validate_visible_tree(self.tree)
        sel = self.data["expected"]["selection"]
        self.assertEqual(sel["selected_path"], ["Сервер 1С", "Процессор", "Вычисления BSL"])
        node = find_path(self.tree, sel["selected_path"])
        self.assertIsNotNone(node)
        self.assertEqual(node["measurement_id"], sel["selected_measurement_id"])
        self.assertTrue(sel["selected_is_main_leaf"])
        self.assertTrue(sel["expanded_before_any_user_action"])
        # Expanded = exactly the ancestors of the selected leaf.
        self.assertEqual(
            [list(p) for p in sel["expanded_paths"]],
            [sel["selected_path"][:1], sel["selected_path"][:2]],
        )
        self.assertFalse(self.data["expected"]["hidden_data_root"]["visible"])

    def test_right_panel_same_operation_fact_and_goal(self):
        main = next(m for m in self.data["input"]["measurements"] if m["probe_code"] == "026")
        validate_right_panel(self.data["expected"]["right_panel"], main)

    def test_contextual_probes_not_at_top_level(self):
        top_titles = [n["title"] for n in self.tree]
        for code in ("001", "011", "R1"):
            self.assertNotIn(code, top_titles)
        ctx = find_path(self.tree, ["Сервер 1С", "Процессор", "Вычисления BSL", "Стабильность и прогрев"])
        self.assertIsNotNone(ctx)
        self.assertIn("001", ctx["probe_codes"])
        self.assertEqual(ctx["rule_code"], "R1")
        # Every listed probe code is backed by an input measurement, in order.
        want_codes = [f"{i:03d}" for i in range(1, 12)] + ["030"]
        self.assertEqual(ctx["probe_codes"], want_codes)
        by_code = {m["probe_code"]: m["measurement_id"]
                   for m in self.data["input"]["measurements"]}
        self.assertEqual(ctx["measurement_ids"], [by_code[c] for c in want_codes])

    def test_negative_top_level_probe_rejected(self):
        bad = copy.deepcopy(self.tree)
        bad.append({"title": "009", "kind": "operation", "children": []})
        with self.assertRaises(AssertionError):
            validate_visible_tree(bad)

    def test_negative_right_panel_unit_mismatch_rejected(self):
        main = next(m for m in self.data["input"]["measurements"] if m["probe_code"] == "026")
        bad = copy.deepcopy(self.data["expected"]["right_panel"])
        bad["goal_unit"] = "мс"
        with self.assertRaises(AssertionError):
            validate_right_panel(bad, main)

    def test_negative_probe_code_on_subgroup_depth2_rejected(self):
        bad = copy.deepcopy(self.tree)
        subgroup = find_path(bad, ["Сервер 1С", "Процессор"])
        subgroup["probe_code"] = "026"
        with self.assertRaises(AssertionError):
            validate_visible_tree(bad)

    def test_negative_probe_codes_on_operation_itself_rejected(self):
        bad = copy.deepcopy(self.tree)
        operation = find_path(bad, ["Сервер 1С", "Процессор", "Вычисления BSL"])
        operation["probe_codes"] = ["001"]
        with self.assertRaises(AssertionError):
            validate_visible_tree(bad)


class TestH02H05GroupStates(unittest.TestCase):
    def setUp(self):
        self.cases = load("02-h02-h05-group-states.json")["cases"]

    def test_four_distinguishable_states_plus_empty_group(self):
        tokens = [c["token"] for c in self.cases]
        self.assertEqual(len(tokens), len(set(tokens)))
        for token in ("full_norm", "incomplete_with_skips", "missing_node", "no_data"):
            self.assertIn(token, tokens)
        for case in self.cases:
            validate_group_case(case)

    def test_incomplete_label_keeps_qualifier_not_bare_budget(self):
        case = next(c for c in self.cases if c["case"] == "incomplete_with_skips")
        self.assertNotEqual(case["expected"]["group_label"].strip(), "В бюджете")
        self.assertIn("пропуск", case["expected"]["group_label"].lower())
        self.assertFalse(case["expected"]["green"])

    def test_missing_and_nodata_select_nothing(self):
        for name in ("missing_node", "no_data_run"):
            case = next(c for c in self.cases if c["case"] == name)
            self.assertIsNone(case["expected"]["selected_measurement_id"], name)
            self.assertTrue(case["expected"]["shows_summary"], name)

    def test_negative_bare_budget_with_skips_rejected(self):
        bad = copy.deepcopy(next(c for c in self.cases if c["case"] == "incomplete_with_skips"))
        bad["expected"]["group_label"] = "В бюджете"
        with self.assertRaises(AssertionError):
            validate_group_case(bad)

    def test_negative_green_empty_group_rejected(self):
        bad = copy.deepcopy(next(c for c in self.cases if c["case"] == "empty_group"))
        bad["expected"]["group_label"] = "В бюджете"
        bad["expected"]["green"] = True
        with self.assertRaises(AssertionError):
            validate_group_case(bad)


def validate_unknown_case(case):
    """Unknown codes land in 'Прочие наблюдения' in details, facts intact."""
    exp = case["expected"]
    if exp["bucket_title"] != "Прочие наблюдения" or exp["bucket_parent"] != "details":
        raise AssertionError("unknown codes must go to 'Прочие наблюдения' in details")
    if exp["visible_at_top_level"]:
        raise AssertionError("unknown codes must not be visible at top level")
    preserved = [(f["measurement_id"], f["value"], f["unit"]) for f in exp["facts_preserved"]]
    wanted = [(m["measurement_id"], m["value"], m["unit"]) for m in case["input"]["measurements"]]
    if preserved != wanted:
        raise AssertionError(f"unknown facts not preserved verbatim: {preserved} != {wanted}")


class TestH02CollapseAndUnknown(unittest.TestCase):
    def setUp(self):
        self.cases = {c["case"]: c for c in load("03-h02-single-child-unavailable-unknown.json")["cases"]}

    def test_single_child_duplicate_merged_and_proposed_not_executed(self):
        exp = self.cases["single_child_duplicate_merged"]["expected"]
        self.assertEqual(exp["visible_operation_rows_with_this_title"], 1)
        self.assertEqual(exp["measurement_id_occurrences_in_visible_tree"], 1)
        self.assertFalse(exp["proposed_check_counted_as_executed"])
        self.assertEqual(exp["proposed_check_state"], "Предложено")

    def test_same_reason_unavailable_collapsed_ids_preserved(self):
        case = self.cases["unavailable_same_reason_collapsed"]
        row = case["expected"]["collapsed_rows"][0]
        self.assertEqual(len(case["expected"]["collapsed_rows"]), 1)
        self.assertEqual(row["count"], len(case["input"]["unavailable"]))
        self.assertEqual(set(row["expanded_measurement_ids"]),
                         {u["measurement_id"] for u in case["input"]["unavailable"]})
        self.assertTrue(all(u["reason"] == row["reason"] for u in case["input"]["unavailable"]))
        self.assertTrue(case["expected"]["attempts_preserved"])

    def test_unknown_codes_preserved_in_details_bucket(self):
        validate_unknown_case(self.cases["unknown_codes_to_other_observations"])

    def test_negative_dropped_unknown_fact_rejected(self):
        case = copy.deepcopy(self.cases["unknown_codes_to_other_observations"])
        case["expected"]["facts_preserved"] = case["expected"]["facts_preserved"][:1]
        with self.assertRaises(AssertionError):
            validate_unknown_case(case)


def validate_h03(data):
    exp = data["expected"]
    inv = exp["invariants_all_steps"]
    for step in exp["steps"]:
        if step.get("launched_during_viewing", inv["launched_during_viewing"]):
            raise AssertionError(f"step {step['step']} launches during viewing")
    pins = exp["handler_pins_for_T2"]
    if set(pins["viewing_handlers_must_not_launch"]) & set(pins["banned_calls_in_viewing_handlers"]):
        raise AssertionError("viewing handler is also an explicit-action handler")
    for needed in ("ДеревоМаршрутаПриАктивизацииСтроки", "ОткрытьГостевыеДетали", "ВернутьсяКГлавномуОтклонению"):
        if needed not in pins["viewing_handlers_must_not_launch"]:
            raise AssertionError(f"missing viewing-handler pin: {needed}")
    for banned in ("ВыполнитьПрогон", "ПроверитьГипотезуФиксации", "ВыполнитьПоКоду",
                   "ВыполнитьАдреснуюПаруФиксации", "СформироватьМаршрут", "ПолучитьИзмеренияПрогона"):
        if banned not in pins["banned_calls_in_viewing_handlers"]:
            raise AssertionError(f"missing banned-call pin: {banned}")
    if pins["explicit_action_only"]["trigger"] != "explicit_button_only":
        raise AssertionError("TX pair trigger must be explicit button only")
    want_actions = ["open_run", "select_secondary_tx", "open_details", "return_from_details"]
    want_titles = ["Вычисления BSL", "Раздельная фиксация", "Раздельная фиксация", "Раздельная фиксация"]
    if [s["action"] for s in exp["steps"]] != want_actions:
        raise AssertionError("H03 step actions diverged from etalon")
    if [s["right_panel_title"] for s in exp["steps"]] != want_titles:
        raise AssertionError("H03 right_panel_title per step diverged from etalon")


class TestH03SecondaryTx(unittest.TestCase):
    def setUp(self):
        self.data = load("04-h03-secondary-tx.json")

    def test_context_and_main_preserved_through_tx_details_return(self):
        validate_h03(self.data)
        steps = self.data["expected"]["steps"]
        self.assertEqual([s["step"] for s in steps], [1, 2, 3, 4])
        self.assertEqual([s["action"] for s in steps],
                         ["open_run", "select_secondary_tx", "open_details", "return_from_details"])
        self.assertEqual([s["right_panel_title"] for s in steps],
                         ["Вычисления BSL", "Раздельная фиксация",
                          "Раздельная фиксация", "Раздельная фиксация"])
        banned = self.data["expected"]["handler_pins_for_T2"]["banned_calls_in_viewing_handlers"]
        for pin in ("СформироватьМаршрут", "ПолучитьИзмеренияПрогона"):
            self.assertIn(pin, banned)
        self.assertEqual(steps[1]["selected_operation_code"], "TX_SPLIT_COMMIT")
        # Return from details restores exactly the TX selection of step 2...
        self.assertEqual(steps[3]["selected_operation_code"], steps[1]["selected_operation_code"])
        self.assertEqual(steps[3]["selected_path"], steps[1]["selected_path"])
        # ...while the main operation and run are the invariant, not the selection.
        self.assertEqual(self.data["expected"]["invariants_all_steps"]["main_operation_code"], "BSL_ADAPTIVE_SPEED")
        self.assertEqual(self.data["expected"]["invariants_all_steps"]["run_id"], self.data["input"]["run_id"])
        self.assertFalse(self.data["expected"]["invariants_all_steps"]["launched_during_viewing"])

    def test_negative_launch_during_viewing_rejected(self):
        bad = copy.deepcopy(self.data)
        bad["expected"]["steps"][1]["launched_during_viewing"] = True
        with self.assertRaises(AssertionError):
            validate_h03(bad)


def validate_h04(data):
    exp = data["expected"]
    shared = data["input"]["shared_measurement_id"]
    branches = data["input"]["branches"]
    shared_branches = [b for b in branches if b["measurement_id"] == shared]
    if len(shared_branches) != 2:
        raise AssertionError("shared measurement must appear in exactly two branches")
    if len({b["node_id"] for b in shared_branches}) != 2:
        raise AssertionError("shared branches must have distinct node ids")
    if exp["package_measurement_ids"].count(shared) != 1:
        raise AssertionError("shared measurement duplicated in package")
    if exp["after_reopen"]["package_measurement_ids"].count(shared) != 1:
        raise AssertionError("shared measurement duplicated after reopen")
    if exp["coverage_contribution_count_for_shared_id"] != 1:
        raise AssertionError("shared measurement counted twice in coverage")
    reopen = exp["after_reopen"]
    if reopen["coverage_contribution_count_for_shared_id"] != 1:
        raise AssertionError("shared measurement counted twice in coverage after reopen")
    if reopen.get("package_after_reopen_count_for_shared_id") != 1:
        raise AssertionError("package_after_reopen_count_for_shared_id must be pinned to 1")


class TestH04SharedDbPoint(unittest.TestCase):
    def setUp(self):
        self.data = load("05-h04-shared-db-point.json")

    def test_one_key_two_branches_one_contribution(self):
        validate_h04(self.data)
        exp = self.data["expected"]
        self.assertTrue(exp["same_measurement_id_in_both_branches"])
        self.assertTrue(exp["distinct_node_ids_for_shared_measurement"])
        self.assertTrue(exp["distinct_repeat_preserved_separately"])
        self.assertIn(self.data["input"]["distinct_repeat_measurement_id"], exp["package_measurement_ids"])
        self.assertEqual(exp["after_reopen"]["shared_measurement_id"], self.data["input"]["shared_measurement_id"])
        self.assertEqual(exp["after_reopen"]["coverage_contribution_count_for_shared_id"], 1)
        self.assertEqual(exp["after_reopen"]["package_after_reopen_count_for_shared_id"], 1)

    def test_negative_package_duplicate_rejected(self):
        bad = copy.deepcopy(self.data)
        bad["expected"]["package_measurement_ids"].append(bad["input"]["shared_measurement_id"])
        with self.assertRaises(AssertionError):
            validate_h04(bad)


if __name__ == "__main__":
    unittest.main()
