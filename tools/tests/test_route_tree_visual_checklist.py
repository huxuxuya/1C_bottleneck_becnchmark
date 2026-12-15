"""T3 V01/H06 visual checklist data + old-flat-test inventory (H01-H06/V01).

The V01 fixture is a checklist for live T5 frames, not evidence: it pins
'criterion -> resolution -> expected visible result -> frame' and the rule
that a first frame taken after any click/expand/scroll does NOT count.
This file reads no product code and starts no live client.

The inventory fixture (07) lists old tests that pin the flat tree; the
check below only verifies each listed method/token still exists in the
file it names, so T1/T2 cannot rewrite them silently without updating
the inventory in the same integration wave (T4).
"""

import copy
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks" / "fixtures" / "route-tree"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def validate_checklist(data):
    resolutions = data["resolutions"]
    if resolutions != ["1280x720", "1440x900"]:
        raise AssertionError(f"V01 must cover both resolutions, got {resolutions}")
    orders = [r["step_order"] for r in data["rows"]]
    if orders != sorted(orders) or len(orders) != len(set(orders)):
        raise AssertionError(f"frame step order must be unique/increasing: {orders}")
    for row in data["rows"]:
        if "{resolution}" not in row["frame_name_pattern"]:
            raise AssertionError(f"{row['frame_id']}: frame pattern has no resolution slot")
        if row["frame_id"].startswith("V01-F1") or row["frame_id"].startswith("V01-F4"):
            if not row["before_any_click_expand_or_scroll"]:
                raise AssertionError(f"{row['frame_id']}: first frame must precede any action")
            if row.get("auto_scrolled_or_expanded_before_frame"):
                raise AssertionError(f"{row['frame_id']}: auto-scrolled/expanded frame counted")
            if row.get("frame_acceptable_if_auto_scrolled_or_expanded"):
                raise AssertionError(f"{row['frame_id']}: auto-scrolled frame marked acceptable")


class TestV01Checklist(unittest.TestCase):
    def setUp(self):
        self.data = load("06-v01-visual-checklist.json")

    def test_every_criterion_both_resolutions_every_frame(self):
        validate_checklist(self.data)
        rows = self.data["rows"]
        self.assertEqual([r["frame_id"] for r in rows], [
            "V01-F1-first-no-action",
            "V01-F2-branch-switch",
            "V01-F3-return-from-details",
            "V01-F4-long-conclusion-first-frame",
            "H06-keyboard-expand-and-details",
        ])
        # Criterion -> both resolutions -> frame: 5 frames x 2 resolutions.
        self.assertEqual(len(rows) * len(self.data["resolutions"]), 10)

    def test_first_frame_is_mandatory_no_action_frame(self):
        first = self.data["rows"][0]
        self.assertTrue(first["before_any_click_expand_or_scroll"])
        self.assertFalse(first["auto_scrolled_or_expanded_before_frame"])
        self.assertFalse(first["frame_acceptable_if_auto_scrolled_or_expanded"])
        req = first["required_visible"]
        self.assertGreaterEqual(req["min_semantic_groups_visible"], 3)
        self.assertTrue(req["main_branch_expanded"])
        self.assertTrue(req["main_operation_selected"])
        self.assertTrue(req["right_panel_fact_goal_question_and_full_primary_button"])
        for stub in ("Вопрос ветви не задан", "Действие не требуется", "route-root"):
            self.assertIn(stub, first["forbidden_visible"])

    def test_long_conclusion_repeat_and_keyboard_frames(self):
        by_id = {r["frame_id"]: r for r in self.data["rows"]}
        long_first = by_id["V01-F4-long-conclusion-first-frame"]
        self.assertTrue(long_first["before_any_click_expand_or_scroll"])
        self.assertTrue(long_first["required_visible"]["tree_not_displaced_by_long_conclusion"])
        self.assertTrue(long_first["required_visible"]["full_conclusion_available_via_details_not_in_permanent_header"])
        kbd = by_id["H06-keyboard-expand-and-details"]
        self.assertEqual(kbd["criterion"], "H06")
        self.assertTrue(kbd["required_visible"]["keyboard_expand_node"])
        self.assertTrue(kbd["required_visible"]["primary_action_reachable_without_scrolling_entire_form"])

    def test_evidence_required_per_frame(self):
        for field in ("build_version", "run_id", "resolution", "frame_png_path", "steps_taken_before_frame"):
            self.assertIn(field, self.data["evidence_required_per_frame"])

    def test_negative_autoscrolled_first_frame_rejected(self):
        bad = copy.deepcopy(self.data)
        bad["rows"][0]["auto_scrolled_or_expanded_before_frame"] = True
        bad["rows"][0]["frame_acceptable_if_auto_scrolled_or_expanded"] = True
        with self.assertRaises(AssertionError):
            validate_checklist(bad)

    def test_negative_single_resolution_rejected(self):
        bad = copy.deepcopy(self.data)
        bad["resolutions"] = ["1280x720"]
        with self.assertRaises(AssertionError):
            validate_checklist(bad)


class TestCoverageAndInventory(unittest.TestCase):
    EXPECTED_COVERAGE = {
        "01-h01-main-026-path.json": {"H01", "H02"},
        "02-h02-h05-group-states.json": {"H02", "H05"},
        "03-h02-single-child-unavailable-unknown.json": {"H02"},
        "04-h03-secondary-tx.json": {"H03"},
        "05-h04-shared-db-point.json": {"H04"},
        "06-v01-visual-checklist.json": {"V01", "H06", "H01"},
        "07-old-tests-inventory.json": {"H01", "H02", "H03", "H04", "H05"},
    }

    def test_coverage_map_h01_to_h06_and_v01(self):
        union = set()
        for name, want in self.EXPECTED_COVERAGE.items():
            data = load(name)
            self.assertEqual(data.get("layer", "").startswith("synthetic"), True, name)
            self.assertEqual(set(data["coverage"]), want, name)
            union |= want
        self.assertEqual(union, {"H01", "H02", "H03", "H04", "H05", "H06", "V01"})

    # Exact expected inventory: (file, class, method). Deleting or renaming
    # any entry in fixture 07 must fail test_inventory_completeness_exact_set.
    EXPECTED_INVENTORY = {
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_nine_entries_and_absent_client_load"),
        ("tools/tests/test_route_ui_module.py", "RouteModuleStaticTests", "test_nine_entries_states_and_guards"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_doc_reuses_point_measurement_one_contribution"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_main_default_and_branch_switch_keeps_main"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_shtatnye_branch_has_no_action"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_unknown_node_is_unavailable_not_substituted"),
        ("tools/tests/test_route_ui_module.py", "RouteModuleStaticTests", "test_main_node_key_both_names_written"),
        ("tools/tests/test_route_ui_module.py", "", "build_route"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_first_screen_order"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_main_deviation_expanded_by_default_and_return"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_branch_switch_launches_nothing"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_transitions_without_server_calls_and_branch_restore"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_route_tree_uses_value_tree_representation"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_tx_pair_action_refutation_and_not_confirmed_without_fact"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_executed_pair_confirms_only_with_fact"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_ce1_verdict_without_executed_control_not_confirmed"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_ce2_pair_noise_and_volume_mismatch_not_executed_control"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_ce2_pair_volume_absent_not_confirmed"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_adv1_side_value_absent_pair_not_suitable"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_adv4_empty_volume_unit_not_suitable"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_ce5_suitable_pair_not_reproposed"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_ce6_038_never_executable_even_with_full_binding"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_ce3_zero_value_not_in_budget"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_contradictory_ok_status_with_exceedance"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_ce7_main_node_fallback_when_classification_diverges"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_fixture10_cycle_and_lost_parent_doslovno"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_d9_contextual_gate_background_jobs"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_d10_navigation_question_not_hypothesis_and_next_action_from_step"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_038_without_binding_hidden_with_binding_contextual"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_absent_value_is_not_zero_and_not_in_budget"),
        ("tools/tests/test_route_ui_module.py", "RouteMirrorTests", "test_raw_block_input_without_wrapper"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_open_details_preserves_current_run"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_panel_tx_action_guarded_by_worst_tx_code"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_panel_action_button_only_for_tx_pair_ui06"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_route_unavailable_states_are_explicit"),
        ("tools/tests/test_guest_11.py", "GuestForm11Tests", "test_route_tree_cleared_via_get_elements_only"),
    }

    @staticmethod
    def _owner_map(text):
        """Map method/function name -> owning class ('' = module level)."""
        owners, current = {}, ""
        for line in text.splitlines():
            if line.startswith("class "):
                current = line.split()[1].split("(")[0].rstrip(":")
            elif line.startswith("def "):
                owners[line[4:].split("(")[0]] = ""
            elif line.startswith("    def "):
                owners[line[8:].split("(")[0]] = current
        return owners

    def test_inventory_completeness_exact_set(self):
        inv = load("07-old-tests-inventory.json")
        got = {(i["file"], i.get("class", ""), i["test_method"]) for i in inv["items"]}
        self.assertEqual(len(got), len(inv["items"]), "duplicate inventory entries")
        self.assertEqual(got, self.EXPECTED_INVENTORY)

    def test_old_test_inventory_methods_exist(self):
        inv = load("07-old-tests-inventory.json")
        self.assertEqual(len(inv["items"]), 36)
        for item in inv["items"]:
            path = ROOT / item["file"]
            self.assertTrue(path.is_file(), item["file"])
            text = path.read_text(encoding="utf-8")
            method = item["test_method"]
            if method.startswith("test_"):
                self.assertIn(f"def {method}(", text, f"{item['file']}::{method}")
            else:
                self.assertIn(item.get("check_token", method), text, f"{item['file']}::{method}")
            self.assertEqual(self._owner_map(text).get(method), item.get("class", ""),
                             f"{item['file']}::{method} owning class")
            self.assertIn(item["disposition"],
                          {"keep", "keep_semantics_update_ids", "keep_extend",
                           "rewrite", "rewrite_split", "rewrite_mirror_builder"})
            self.assertTrue(item["recommendation"].strip(), method)
            self.assertTrue(item["flat_assumption"].strip(), method)

    def test_inventory_names_the_flat_pins_called_out_by_lead(self):
        inv = load("07-old-tests-inventory.json")
        named = {(i["file"], i["test_method"]) for i in inv["items"]}
        self.assertIn(("tools/tests/test_route_ui_module.py",
                       "test_nine_entries_and_absent_client_load"), named)
        self.assertIn(("tools/tests/test_route_ui_module.py",
                       "test_nine_entries_states_and_guards"), named)
        self.assertIn(("tools/tests/test_guest_11.py", "test_first_screen_order"), named)


if __name__ == "__main__":
    unittest.main()
