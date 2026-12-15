"""M1-acceptance: independent data etalons for the minimal route screen (M01-M08).

Expected results are derived ONLY from docs/guest-diagnostics/route-ui/minimal.md
(M01-M08 table, section 1 inventory, section 2 states/labels), first-screen.md
V01 and tree-rework.md H01-H06 -- written before any M3 product code and
independent of it: this file imports no product code and starts no live
client. Fixtures under benchmarks/fixtures/route-minimal/ are synthetic data,
not live evidence; live frames belong to M5.

Each validator below is the contract a future M3/M5 check must satisfy.
Negative mutation tests prove the validators actually reject the defects
named by the lead: two competing primary commands, percent with an empty
target, "speed" wording for a time fact, a lost inventory path, and a
post-scroll frame passed off as the first frame.
"""

import copy
import json
import re
import unittest
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks" / "fixtures" / "route-minimal"

# minimal.md section 2, "Основное действие" column -- exactly one per state.
EXPECTED_PRIMARY = {
    "first-launch": "Запустить диагностику",
    "measuring": "Остановить",
    "lost-connection": "Проверить состояние",
    "interrupted-incomplete": "Повторить доступную проверку",
    "normal-in-budget": "Выбрать симптом",
    "deviation": "Как повторить в покое",
    "control-unavailable": "Показать условия",
    "linked-result": "Проверить изменение",
}

# minimal.md section 1, "Куда перенести лишнее" table -- the M07 inventory.
EXPECTED_INVENTORY_PATHS = {
    "INV-01": "Ещё → Условия прогона",
    "INV-02": "Панель выбранной операции → Измерения → Обоснование",
    "INV-03": "Во время работы — этап и прогресс; после — журнал прогона",
    "INV-04": "Детали выбранной операции",
    "INV-05": "Ещё → Дополнительные проверки",
    "INV-06": "Сравнить → выбор основания",
    "INV-07": "Ещё → Обмен и отчёты",
}

EXTERNAL_CAUSE_TOKENS = ("гипервизор виноват", "неисправность хоста", "хост виноват")

# Statistics review hole 1: while a measurement is running, NO wording of the
# previous run's conclusion may appear in the centre of attention -- checked
# against the actual visible text, not only the shows_previous_diagnosis flag.
# Formulations cross-checked with the form texts ("Главное отклонение",
# "Главное отклонение по сводке:", "Главное отклонение неизвестно:" in
# Form.form/Form Module.bsl); all tokens are matched case-insensitively.
PREVIOUS_RUN_TOKENS = (
    "главное отклонение",
    "прежний вывод",
    "прежний диагноз",
    "предыдущий вывод",
    "предыдущий диагноз",
    "вывод прошлого запуска",
    "диагноз прошлого запуска",
    "вывод предыдущего запуска",
    "диагноз предыдущего запуска",
    "предыдущего запуска",
    "прошлого запуска",
    "предыдущего прогона",
    "прошлого прогона",
    "предыдущий прогон",
)

# Statistics review hole 3: this stub is forbidden in EVERY M08 control case
# (executed, unavailable and proposed alike), not only where a fixture lists it.
CONTROL_FORBIDDEN_TOKENS = ("Исполняемый код контроля не задан",)

# Statistics review hole 2: a bare UUID (any case) or a full UUID-shaped
# identifier must never be visible in any of the eight states.
UUID_PATTERN = re.compile(
    r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _visible_text(*chunks):
    parts = []
    for chunk in chunks:
        if chunk is None:
            continue
        if isinstance(chunk, (list, tuple)):
            parts.extend(str(c) for c in chunk)
        else:
            parts.append(str(chunk))
    return " | ".join(parts)


def _reject_tokens(text, tokens, where):
    for token in tokens:
        if token in text:
            raise AssertionError(f"{where}: forbidden visible token {token!r} in {text!r}")


# ---------------------------------------------------------------- validators

def validate_state(data, case):
    exp = case["expected"]
    where = case["state_id"]
    if len(exp["primary_commands"]) != 1:
        raise AssertionError(
            f"{where}: exactly one primary command required, got {exp['primary_commands']}")
    if exp["primary_commands"][0] != EXPECTED_PRIMARY[where]:
        raise AssertionError(
            f"{where}: primary {exp['primary_commands'][0]!r} != "
            f"section-2 action {EXPECTED_PRIMARY[where]!r}")
    for flag in ("shows_false_norm", "shows_stale_recommendation",
                 "internal_identifiers_visible", "stubs_visible",
                 "unproven_external_cause_visible"):
        if exp.get(flag) is not False:
            raise AssertionError(f"{where}: {flag} must be false, got {exp.get(flag)!r}")
    if where == "measuring" and exp.get("shows_previous_diagnosis") is not False:
        raise AssertionError("measuring: previous run diagnosis must not be shown")
    text = _visible_text(exp["center_focus"], exp["status_words"],
                         exp["primary_commands"], exp.get("secondary_commands"))
    _reject_tokens(text, data["global_forbidden_visible_tokens"], where)
    _reject_tokens(text, exp["forbidden_visible"], where)
    _reject_tokens(text.lower(), EXTERNAL_CAUSE_TOKENS, where)
    # Hole 2: "UUID" in any case, plus any bare UUID-shaped identifier.
    _reject_tokens(text.lower(), ("uuid",), where)
    if UUID_PATTERN.search(text):
        raise AssertionError(f"{where}: bare UUID identifier visible in {text!r}")
    # Hole 1: in the measuring state the centre must carry no previous-run
    # conclusion wording at all, whatever the flags say.
    if where == "measuring":
        _reject_tokens(text.lower(), PREVIOUS_RUN_TOKENS, where)
    if not case["input"].get("overall_norm_claim_allowed"):
        # Incomplete / absent / uncertain data must never read as a plain norm.
        for norm_word in ("Всё в бюджете",):
            if norm_word in exp["status_words"]:
                raise AssertionError(f"{where}: false norm word {norm_word!r} without facts")
    if case["input"].get("evaluated") is not None and case["input"].get("of_total"):
        joined = " ".join(exp["center_focus"])
        needle = f"{case['input']['evaluated']} из {case['input']['of_total']}"
        if needle not in joined and where == "interrupted-incomplete":
            raise AssertionError(f"{where}: must show how many are evaluated ({needle!r})")


def _rounded_percent(fact, target):
    """Raw percent delta and its integer rounding, half-up (D5 convention).

    Convention: matches the expected platform Окр(x, 0) behaviour -- half up
    for positive values (2.5 -> 3), sign preserved for negatives. Python's
    round() is bankers rounding (2.5 -> 2) and must NOT be used here. A live
    .5 case was NOT exercised in 1C; this pins the etalon convention only.
    """
    raw = (Decimal(str(fact)) - Decimal(str(target))) / Decimal(str(target)) * Decimal(100)
    return raw, int(raw.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def validate_percent_case(case):
    exp = case["expected"]
    where = case["case_id"]
    fact, target = case["fact_value"], case["target_value"]
    enough = (isinstance(fact, (int, float)) and isinstance(target, (int, float))
              and target > 0 and case["fact_unit"] == case["target_unit"]
              and case["fact_unit"])
    text = exp["visible_percent_text"]
    if not enough:
        if text is not None or exp["stated_percent"] is not None or exp["compact_text"] is not None:
            raise AssertionError(f"{where}: percent shown without fact+target in one unit")
        return
    raw, computed = _rounded_percent(fact, target)
    if computed == 0:
        # Boundary D1: raw delta is non-zero (or zero) but rounds to 0% --
        # no percent may be shown in either text, in any direction wording
        # (expected product behaviour after the form fix: omit the percent).
        if text is not None or exp["stated_percent"] is not None or exp["compact_text"] is not None:
            raise AssertionError(
                f"{where}: raw {raw}% rounds to 0 -- percent fields must be empty, "
                f"got stated={exp['stated_percent']!r} text={text!r} compact={exp['compact_text']!r}")
        return
    if text is None:
        raise AssertionError(f"{where}: fact+target present but no percent text")
    if exp["stated_percent"] != computed:
        raise AssertionError(f"{where}: stated {exp['stated_percent']} != computed {computed}")
    if str(abs(computed)) not in text:
        raise AssertionError(f"{where}: percent value missing in {text!r}")
    if case["metric_kind"] == "time":
        if "скорост" in text.lower():
            raise AssertionError(f"{where}: time fact worded as speed in {text!r}")
        if computed > 0 and "выше" not in text:
            raise AssertionError(f"{where}: positive time deviation must say 'выше' in {text!r}")
        if computed < 0 and "ниже" not in text:
            raise AssertionError(f"{where}: negative time deviation must say 'ниже' in {text!r}")
    _reject_tokens(text, exp["forbidden_visible"], where)
    # Hole 4: the compact tree text is checked by the same percent/sign rules
    # as the main text -- a correct main text must not hide a "speed" compact.
    compact = exp["compact_text"]
    if compact is None:
        raise AssertionError(f"{where}: fact+target present but no compact percent text")
    if "%" not in compact:
        raise AssertionError(f"{where}: compact percent text has no '%' in {compact!r}")
    signed = [int(n.replace("−", "-")) for n in re.findall(r"[+−-]?\d+", compact)]
    if computed not in signed:
        raise AssertionError(
            f"{where}: compact {compact!r} carries no signed {computed}% (found {signed})")
    if case["metric_kind"] == "time" and "скорост" in compact.lower():
        raise AssertionError(f"{where}: compact time fact worded as speed in {compact!r}")
    for token in exp["forbidden_visible"]:
        if token.lower() in compact.lower():
            raise AssertionError(f"{where}: forbidden token {token!r} in compact {compact!r}")


def validate_frames(data):
    if data["resolutions"] != ["1280x720", "1440x900"]:
        raise AssertionError(f"M01: both resolutions required, got {data['resolutions']}")
    orders = [r["step_order"] for r in data["rows"]]
    if orders != sorted(orders) or len(orders) != len(set(orders)):
        raise AssertionError(f"frame step order must be unique/increasing: {orders}")
    for row in data["rows"]:
        if "{resolution}" not in row["frame_name_pattern"]:
            raise AssertionError(f"{row['frame_id']}: frame pattern has no resolution slot")
        if row["frame_role"] == "first":
            if not row["before_any_click_expand_or_scroll"]:
                raise AssertionError(f"{row['frame_id']}: first frame must precede any action")
            if row.get("auto_scrolled_or_expanded_before_frame"):
                raise AssertionError(f"{row['frame_id']}: auto-scrolled frame counted as first")
            if row.get("frame_acceptable_if_auto_scrolled_or_expanded"):
                raise AssertionError(f"{row['frame_id']}: post-scroll frame marked acceptable")
    by_crit = {r["criterion"] for r in data["rows"]}
    for need in ("M01", "M03", "M04", "M05"):
        if need not in by_crit:
            raise AssertionError(f"checklist missing criterion {need}")
    # Hole 5a: the M01 first-frame fields are asserted by the validator itself,
    # not merely declared in the fixture / re-read by one test.
    m01 = next(r for r in data["rows"] if r["criterion"] == "M01")
    req1 = m01["required_visible"]
    for field in ("completed_run_with_deviation",
                  "main_branch_fact_goal_and_full_primary_command_visible_without_scroll",
                  "branch_fact_goal_and_primary_together_on_1280x720",
                  "no_profile_parameter_list_at_top",
                  "main_operation_selected"):
        if req1.get(field) is not True:
            raise AssertionError(f"M01: required_visible[{field!r}] must be true")
    if req1.get("min_semantic_groups_visible", 0) < 3:
        raise AssertionError("M01: fewer than 3 semantic groups visible on first frame")
    m03_long = next(r for r in data["rows"] if r["frame_id"].startswith("M03-F1"))
    req = m03_long["required_visible"]
    # Hole 5b: long names are asserted here too, not only long conclusion text.
    if not (req.get("tree_not_displaced_by_long_conclusion")
            and req.get("primary_command_not_displaced_by_long_conclusion")
            and req.get("long_names_do_not_displace_tree_or_command")):
        raise AssertionError(
            "M03: long conclusion or long names displace tree or primary command")
    m03_full = next(r for r in data["rows"] if r["frame_id"].startswith("M03-F2"))
    if not m03_full["required_visible"]["full_conclusion_available_complete_on_request"]:
        raise AssertionError("M03: full text must be available complete on request")
    m05 = next(r for r in data["rows"] if r["criterion"] == "M05")
    req5 = m05["required_visible"]
    if not (req5["status_readable_by_words_without_colour"] and req5["focus_visible"]
            and req5["keyboard_expand_branch_and_return"] and req5["exactly_one_primary_command"]):
        raise AssertionError("M05: words/focus/keyboard/one-primary not all required")
    if req5["colour_only_signalling"] or req5["mouse_required"]:
        raise AssertionError("M05: colour-only signalling or mouse requirement snuck in")


def validate_inventory(data):
    got = {i["inventory_id"]: i["new_path"] for i in data["items"]}
    if len(got) != len(data["items"]):
        raise AssertionError("M07: duplicate inventory ids")
    if got != EXPECTED_INVENTORY_PATHS:
        raise AssertionError(f"M07: inventory paths drifted: {got} != {EXPECTED_INVENTORY_PATHS}")
    for item in data["items"]:
        if not item["new_path_segments"] or not item["old_item"].strip():
            raise AssertionError(f"M07: {item['inventory_id']}: empty path or old item")
        # INV-03 path is a phase pair, not a menu chain; other segments must rebuild the path.
        if " → ".join(item["new_path_segments"]) != item["new_path"] \
                and item["inventory_id"] != "INV-03":
            raise AssertionError(f"M07: {item['inventory_id']}: segments do not rebuild path")
        if not item["browsing_to_path_launches_nothing"]:
            raise AssertionError(f"M07: {item['inventory_id']}: browsing launches something")
        if not item["distinct_purposes"]:
            raise AssertionError(f"M07: {item['inventory_id']}: no distinct purpose recorded")


def validate_control_case(case):
    exp = case["expected"]
    where = case["case_id"]
    if len(exp["primary_commands"]) != 1:
        raise AssertionError(f"{where}: exactly one primary command required")
    if exp["selection_launches_repeat"] is not False:
        raise AssertionError(f"{where}: selection must never launch a repeat run")
    for flag in ("internal_identifiers_visible", "stubs_visible",
                 "unproven_external_cause_visible"):
        if exp.get(flag) is not False:
            raise AssertionError(f"{where}: {flag} must be false")
    text = _visible_text(exp["status_words"], exp["outcome_visible"],
                         exp["primary_commands"], exp.get("secondary_commands"))
    _reject_tokens(text, exp["forbidden_visible"], where)
    # Hole 3: the stub token is forbidden in ALL control cases, executed included.
    _reject_tokens(text, CONTROL_FORBIDDEN_TOKENS, where)
    _reject_tokens(text.lower(), EXTERNAL_CAUSE_TOKENS, where)
    status = case["control_status"]
    if status == "executed":
        if "выполнен" not in " ".join(exp["status_words"]).lower():
            raise AssertionError(f"{where}: executed control must say so by words")
        if exp["claims_control_executed"] is not True or not exp["outcome_visible"]:
            raise AssertionError(f"{where}: executed control must show its outcome")
    elif status == "unavailable":
        if exp["claims_control_executed"] is not False:
            raise AssertionError(f"{where}: unavailable control claims to be executed")
        if exp["outcome_visible"] is not None:
            raise AssertionError(f"{where}: unavailable control shows an outcome it cannot have")
        if not case["input"].get("missing_condition_confirmed"):
            raise AssertionError(f"{where}: missing condition (and helper) must be named")
    elif status == "proposed":
        if exp["claims_control_executed"] is not False or exp["outcome_visible"] is not None:
            raise AssertionError(f"{where}: merely proposed control posed as executed")
    else:
        raise AssertionError(f"{where}: unknown control_status {status!r}")


# --------------------------------------------------------------------- tests

class TestMinimalStatesM06(unittest.TestCase):
    def setUp(self):
        self.data = load("01-states-8.json")

    def test_all_eight_section2_states_exact_primary(self):
        self.assertEqual([s["state_id"] for s in self.data["states"]], [
            "first-launch", "measuring", "lost-connection", "interrupted-incomplete",
            "normal-in-budget", "deviation", "control-unavailable", "linked-result"])
        for case in self.data["states"]:
            validate_state(self.data, case)
            self.assertEqual(case["expected"]["primary_commands"],
                             [EXPECTED_PRIMARY[case["state_id"]]])

    def test_no_false_norm_no_stale_no_internal_ids_in_any_state(self):
        for case in self.data["states"]:
            exp = case["expected"]
            self.assertFalse(exp["shows_false_norm"], case["state_id"])
            self.assertFalse(exp["shows_stale_recommendation"], case["state_id"])
            self.assertFalse(exp["internal_identifiers_visible"], case["state_id"])
            # Measuring must not resurrect the previous run's diagnosis (section 2).
            if case["state_id"] == "measuring":
                self.assertFalse(exp["shows_previous_diagnosis"])

    def test_label_edits_from_section2(self):
        edits = {e["rejected"]: e for e in self.data["label_edits"]}
        self.assertEqual(len(edits), 5)
        self.assertEqual(edits["Профиль guest-fast-single"]["preferred_when_fact_exists"],
                         "Быстрая проверка · один сеанс")
        self.assertEqual(edits["Сопоставить 059/060"]["preferred_when_fact_exists"],
                         "Сравнить два способа записи")
        self.assertEqual(
            edits["Исполняемый код контроля не задан"]["preferred_when_no_measurement"],
            "Автоматическая проверка недоступна")
        for e in self.data["label_edits"]:
            self.assertNotEqual(e["preferred_when_fact_exists"], e["rejected"])
            pref = e["preferred_when_fact_exists"] or e["preferred_when_no_measurement"]
            self.assertTrue(pref and pref.strip(), e["rejected"])
            _reject_tokens(pref, [e["rejected"]], "label_edit")

    def test_negative_two_competing_primary_commands_rejected(self):
        bad = copy.deepcopy(self.data)
        bad["states"][5]["expected"]["primary_commands"] = [
            "Как повторить в покое", "Запустить диагностику"]
        with self.assertRaises(AssertionError):
            validate_state(bad, bad["states"][5])

    def test_negative_false_norm_on_incomplete_rejected(self):
        bad = copy.deepcopy(self.data)
        case = bad["states"][3]  # interrupted-incomplete
        case["expected"]["status_words"] = ["Всё в бюджете"]
        case["expected"]["shows_false_norm"] = True
        with self.assertRaises(AssertionError):
            validate_state(bad, case)

    def test_negative_previous_run_diagnosis_text_in_measuring_rejected(self):
        # Hole 1: flags stay "clean"; only the neutral previous-run WORDING in
        # the centre of attention betrays stale diagnosis while measuring.
        self.assertIn("главное отклонение", PREVIOUS_RUN_TOKENS)
        self.assertIn("прежний вывод", PREVIOUS_RUN_TOKENS)
        self.assertIn("прошлого запуска", PREVIOUS_RUN_TOKENS)
        probes = [
            "Прежний вывод прошлого запуска: Вычисления BSL",
            "Главное отклонение по сводке: Вычисления BSL",
            "Главное отклонение: Вычисления BSL +26%",
            "Диагноз предыдущего запуска: задержка сохраняется",
        ]
        for probe in probes:
            with self.subTest(probe=probe):
                bad = copy.deepcopy(self.data)
                case = bad["states"][1]  # measuring
                case["expected"]["center_focus"] = list(case["expected"]["center_focus"]) + [probe]
                self.assertFalse(case["expected"]["shows_previous_diagnosis"])
                with self.assertRaises(AssertionError):
                    validate_state(bad, case)

    def test_negative_uuid_in_state_rejected(self):
        # Hole 2: the literal token (any case) and a bare UUID-shaped value.
        self.assertIn("UUID", self.data["global_forbidden_visible_tokens"])
        probes = ["UUID-1234", "uuid-1234", "550e8400-e29b-41d4-a716-446655440000"]
        for probe in probes:
            with self.subTest(probe=probe):
                bad = copy.deepcopy(self.data)
                case = bad["states"][5]  # deviation
                case["expected"]["center_focus"] = list(case["expected"]["center_focus"]) + [probe]
                with self.assertRaises(AssertionError):
                    validate_state(bad, case)


class TestPercentSignUnits(unittest.TestCase):
    def setUp(self):
        self.data = load("02-percent-and-sign.json")

    def test_all_percent_cases_valid(self):
        for case in self.data["cases"]:
            validate_percent_case(case)

    def test_630_vs_500_is_time_above_26_not_speed(self):
        case = self.data["cases"][0]
        self.assertEqual((case["fact_value"], case["target_value"]), (630, 500))
        self.assertEqual(case["expected"]["visible_percent_text"], "Время выше цели на 26%")
        self.assertNotIn("скорость", case["expected"]["visible_percent_text"].lower())

    def test_negative_percent_with_empty_target_rejected(self):
        bad = copy.deepcopy(self.data["cases"][0])
        bad["target_value"] = None  # empty target, percent text left in place
        with self.assertRaises(AssertionError):
            validate_percent_case(bad)

    def test_negative_percent_with_mismatched_units_rejected(self):
        bad = copy.deepcopy(self.data["cases"][0])
        bad["target_unit"] = "мс"
        with self.assertRaises(AssertionError):
            validate_percent_case(bad)

    def test_negative_speed_wording_for_time_fact_rejected(self):
        bad = copy.deepcopy(self.data["cases"][0])
        bad["expected"]["visible_percent_text"] = "Скорость ниже на 26%"
        with self.assertRaises(AssertionError):
            validate_percent_case(bad)

    def test_negative_speed_wording_in_compact_text_rejected(self):
        # Hole 4: main text stays correct; only the compact tree text lies.
        for probe in ("скорость −26%", "скорость ниже на 26%", "−26% времени"):
            with self.subTest(compact=probe):
                bad = copy.deepcopy(self.data["cases"][0])
                bad["expected"]["compact_text"] = probe
                with self.assertRaises(AssertionError):
                    validate_percent_case(bad)

    def test_negative_wrong_arithmetic_rejected(self):
        bad = copy.deepcopy(self.data["cases"][0])
        bad["expected"]["stated_percent"] = 21  # (630-500)/500 is 26, not 21
        with self.assertRaises(AssertionError):
            validate_percent_case(bad)

    def _case_by_id(self, case_id):
        return next(c for c in self.data["cases"] if c["case_id"] == case_id)

    def test_half_up_512_5_vs_500_is_3_not_bankers_2(self):
        # D5: raw delta is exactly 2.5%; half-up (expected Окр) gives 3,
        # Python bankers round() would give 2 -- the etalon pins half-up.
        self.assertEqual(round(2.5), 2)  # documents the divergence being pinned
        case = self._case_by_id("P6-half-up-2.5-to-3")
        self.assertEqual((case["fact_value"], case["target_value"]), (512.5, 500))
        self.assertEqual(case["expected"]["stated_percent"], 3)
        self.assertEqual(case["expected"]["visible_percent_text"], "Время выше цели на 3%")
        validate_percent_case(case)

    def test_negative_bankers_value_2_rejected(self):
        bad = copy.deepcopy(self._case_by_id("P6-half-up-2.5-to-3"))
        bad["expected"]["stated_percent"] = 2
        bad["expected"]["visible_percent_text"] = "Время выше цели на 2%"
        bad["expected"]["compact_text"] = "+2% времени"
        with self.assertRaises(AssertionError):
            validate_percent_case(bad)

    def test_zero_rounded_boundary_has_no_percent(self):
        # D1: 499 vs 500 is a real -0.2% delta rounding to 0 -- no percent shown.
        case = self._case_by_id("P7-rounded-zero-no-percent")
        self.assertEqual((case["fact_value"], case["target_value"]), (499, 500))
        self.assertIsNone(case["expected"]["stated_percent"])
        self.assertIsNone(case["expected"]["visible_percent_text"])
        self.assertIsNone(case["expected"]["compact_text"])
        validate_percent_case(case)

    def test_negative_zero_rounded_direction_wording_rejected(self):
        base = self._case_by_id("P7-rounded-zero-no-percent")
        probes = []
        above_on_below = copy.deepcopy(base)
        above_on_below["expected"].update(
            stated_percent=0,
            visible_percent_text="Время выше цели на 0%",
            compact_text="+0% времени")
        probes.append(("above-wording-on-499", above_on_below))
        above_on_slightly_above = copy.deepcopy(base)
        above_on_slightly_above["fact_value"] = 501  # raw +0.2% also rounds to 0
        above_on_slightly_above["expected"].update(
            stated_percent=0,
            visible_percent_text="Время выше цели на 0%",
            compact_text="+0% времени")
        probes.append(("above-wording-on-501", above_on_slightly_above))
        below_zero = copy.deepcopy(base)
        below_zero["expected"].update(
            stated_percent=0,
            visible_percent_text="Время ниже цели на 0%",
            compact_text="−0% времени")
        probes.append(("below-zero-on-499", below_zero))
        for name, bad in probes:
            with self.subTest(probe=name):
                with self.assertRaises(AssertionError):
                    validate_percent_case(bad)


class TestFrameChecklistM01M03M04M05(unittest.TestCase):
    def setUp(self):
        self.data = load("03-frame-checklist.json")

    def test_criterion_resolution_frame_matrix(self):
        validate_frames(self.data)
        # 6 frames x 2 resolutions, M01/M03 first frames before any action.
        self.assertEqual(len(self.data["rows"]) * len(self.data["resolutions"]), 12)
        firsts = [r["frame_id"] for r in self.data["rows"] if r["frame_role"] == "first"]
        self.assertEqual(firsts, ["M01-F1-first-no-action", "M03-F1-long-conclusion-first-frame"])

    def test_m01_first_frame_shows_branch_fact_goal_command(self):
        row = self.data["rows"][0]
        self.assertEqual(row["criterion"], "M01")
        req = row["required_visible"]
        self.assertTrue(req["main_branch_fact_goal_and_full_primary_command_visible_without_scroll"])
        self.assertTrue(req["branch_fact_goal_and_primary_together_on_1280x720"])
        self.assertTrue(req["no_profile_parameter_list_at_top"])
        self.assertGreaterEqual(req["min_semantic_groups_visible"], 3)

    def test_m03_long_conclusion_does_not_displace_full_text_on_request(self):
        by_id = {r["frame_id"]: r for r in self.data["rows"]}
        self.assertTrue(by_id["M03-F1-long-conclusion-first-frame"]["before_any_click_expand_or_scroll"])
        full = by_id["M03-F2-full-text-on-request"]
        self.assertTrue(full["required_visible"]["full_conclusion_available_complete_on_request"])
        self.assertTrue(full["required_visible"]["details_opened_by_deliberate_request"])

    def test_m05_without_mouse_and_without_colour(self):
        row = next(r for r in self.data["rows"] if r["criterion"] == "M05")
        req = row["required_visible"]
        self.assertTrue(req["status_readable_by_words_without_colour"])
        self.assertTrue(req["focus_visible"])
        self.assertTrue(req["keyboard_expand_branch_and_return"])
        self.assertFalse(req["colour_only_signalling"])
        self.assertFalse(req["mouse_required"])

    def test_m02_reviewer_answers_match_the_fact(self):
        probe = self.data["reviewer_probe_M02"]["expected_reviewer_answers"]
        self.assertEqual(probe["slow_operation"], "Вычисления BSL")
        self.assertEqual(probe["magnitude"], "Время выше цели на 26%")
        self.assertIn("покое", probe["next_check_meaning"])
        self.assertTrue(probe["launch_place"].strip())

    def test_evidence_required_per_frame(self):
        for field in ("build_version", "run_id", "resolution", "frame_png_path",
                      "steps_taken_before_frame"):
            self.assertIn(field, self.data["evidence_required_per_frame"])

    def test_negative_postscroll_frame_as_first_rejected(self):
        bad = copy.deepcopy(self.data)
        bad["rows"][0]["auto_scrolled_or_expanded_before_frame"] = True
        bad["rows"][0]["frame_acceptable_if_auto_scrolled_or_expanded"] = True
        with self.assertRaises(AssertionError):
            validate_frames(bad)

    def test_negative_single_resolution_rejected(self):
        bad = copy.deepcopy(self.data)
        bad["resolutions"] = ["1280x720"]
        with self.assertRaises(AssertionError):
            validate_frames(bad)

    def test_negative_m01_required_visible_field_flipped_rejected(self):
        # Hole 5a: the validator itself asserts the M01 first-frame fields.
        for field in ("main_branch_fact_goal_and_full_primary_command_visible_without_scroll",
                      "branch_fact_goal_and_primary_together_on_1280x720",
                      "no_profile_parameter_list_at_top"):
            with self.subTest(field=field):
                bad = copy.deepcopy(self.data)
                bad["rows"][0]["required_visible"][field] = False
                with self.assertRaises(AssertionError):
                    validate_frames(bad)

    def test_negative_m03_long_names_displacement_rejected(self):
        # Hole 5b: long names must not displace tree/command -- validator-enforced.
        bad = copy.deepcopy(self.data)
        row = next(r for r in bad["rows"] if r["frame_id"].startswith("M03-F1"))
        row["required_visible"]["long_names_do_not_displace_tree_or_command"] = False
        with self.assertRaises(AssertionError):
            validate_frames(bad)


class TestInventoryM07(unittest.TestCase):
    def setUp(self):
        self.data = load("04-inventory-moved-functions.json")

    def test_every_section1_item_has_exact_new_path(self):
        validate_inventory(self.data)
        self.assertEqual(len(self.data["items"]), 7)
        for item in self.data["items"]:
            self.assertEqual(item["new_path"], EXPECTED_INVENTORY_PATHS[item["inventory_id"]])
            self.assertTrue(item["preservation_check"].strip())

    def test_comparison_and_exchange_purposes_stay_distinguishable(self):
        by_id = {i["inventory_id"]: i for i in self.data["items"]}
        self.assertEqual(len(by_id["INV-06"]["distinct_purposes"]), 2)
        self.assertEqual(len(by_id["INV-07"]["distinct_purposes"]), 3)
        self.assertNotEqual(by_id["INV-06"]["new_path"], by_id["INV-07"]["new_path"])

    def test_negative_lost_inventory_path_rejected(self):
        bad = copy.deepcopy(self.data)
        bad["items"] = [i for i in bad["items"] if i["inventory_id"] != "INV-05"]
        with self.assertRaises(AssertionError):
            validate_inventory(bad)

    def test_negative_blank_new_path_rejected(self):
        bad = copy.deepcopy(self.data)
        bad["items"][4]["new_path"] = ""
        bad["items"][4]["new_path_segments"] = []
        with self.assertRaises(AssertionError):
            validate_inventory(bad)


class TestControlsM08(unittest.TestCase):
    def setUp(self):
        self.data = load("05-controls-m08.json")

    def test_executed_unavailable_proposed_are_distinguishable(self):
        for case in self.data["cases"]:
            validate_control_case(case)
        by_status = {}
        for case in self.data["cases"]:
            by_status.setdefault(case["control_status"], []).append(case)
        self.assertTrue(by_status["executed"] and by_status["unavailable"]
                        and by_status["proposed"])
        executed_words = " ".join(by_status["executed"][0]["expected"]["status_words"])
        unavailable_words = " ".join(by_status["unavailable"][0]["expected"]["status_words"])
        self.assertNotEqual(executed_words, unavailable_words)
        self.assertIn("выполнен", executed_words.lower())
        self.assertIn("недоступна", unavailable_words.lower())

    def test_no_repeat_launch_from_selection_anywhere(self):
        for case in self.data["cases"]:
            self.assertFalse(case["expected"]["selection_launches_repeat"], case["case_id"])
            self.assertTrue(case["input"]["selection_launches_nothing"], case["case_id"])
            self.assertEqual(len(case["expected"]["primary_commands"]), 1)

    def test_negative_unavailable_claiming_executed_outcome_rejected(self):
        bad = copy.deepcopy(self.data["cases"][2])  # unavailable
        bad["expected"]["outcome_visible"] = "Задержка без нагрузки не сохранилась"
        bad["expected"]["claims_control_executed"] = True
        with self.assertRaises(AssertionError):
            validate_control_case(bad)

    def test_negative_unproven_external_cause_rejected(self):
        bad = copy.deepcopy(self.data["cases"][0])
        bad["expected"]["outcome_visible"] = "Задержка не сохранилась, гипервизор виноват"
        bad["expected"]["unproven_external_cause_visible"] = True
        with self.assertRaises(AssertionError):
            validate_control_case(bad)

    def test_negative_stub_in_executed_control_rejected(self):
        # Hole 3: the stub phrase is forbidden in every M08 case, C1 included.
        for case in self.data["cases"]:
            self.assertIn("Исполняемый код контроля не задан",
                          case["expected"]["forbidden_visible"], case["case_id"])
        bad = copy.deepcopy(self.data["cases"][0])  # C1 executed
        bad["expected"]["outcome_visible"] = (
            "Задержка без нагрузки не сохранилась. Исполняемый код контроля не задан")
        with self.assertRaises(AssertionError):
            validate_control_case(bad)
        for original in self.data["cases"]:
            with self.subTest(case_id=original["case_id"]):
                bad = copy.deepcopy(original)
                bad["expected"]["status_words"] = list(bad["expected"]["status_words"]) + [
                    "Исполняемый код контроля не задан"]
                with self.assertRaises(AssertionError):
                    validate_control_case(bad)


class TestCoverageM01ToM08(unittest.TestCase):
    EXPECTED_COVERAGE = {
        "01-states-8.json": {"M06"},
        "02-percent-and-sign.json": {"M06", "M02"},
        "03-frame-checklist.json": {"M01", "M02", "M03", "M04", "M05"},
        "04-inventory-moved-functions.json": {"M07"},
        "05-controls-m08.json": {"M08"},
    }

    def test_coverage_map_exact_and_complete(self):
        union = set()
        for name, want in self.EXPECTED_COVERAGE.items():
            data = load(name)
            self.assertTrue(data.get("layer", "").startswith("synthetic"), name)
            self.assertEqual(set(data["coverage"]), want, name)
            union |= want
        self.assertEqual(union, {f"M0{i}" for i in range(1, 9)})

    def test_sources_trace_to_minimal_first_screen_and_tree_rework(self):
        frames = load("03-frame-checklist.json")
        refs = " ".join(frames["source_refs"])
        self.assertIn("first-screen.md", refs)   # V01
        self.assertIn("tree-rework.md", refs)    # H01-H06
        self.assertIn("minimal.md", refs)        # M01-M08
        # M01 first frame = V01 discipline: before any click/expand/scroll.
        first = frames["rows"][0]
        self.assertEqual(first["criterion"], "M01")
        self.assertTrue(first["before_any_click_expand_or_scroll"])


if __name__ == "__main__":
    unittest.main()
