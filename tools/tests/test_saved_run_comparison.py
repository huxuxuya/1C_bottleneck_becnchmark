"""Acceptance oracle for persisted A→C comparison inputs.

The Python model keeps the example vectors executable in the default suite. It
does not execute BSL; the BSL function must also be exercised by YAxUnit after
the runner/document adapter is registered in the test configuration.
"""

from __future__ import annotations

import unittest
import re


def median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


_TX_REPEAT = re.compile(r"([0-9]+):([0-9]+):([0-9]+):([0-9]+):([0-9]+):([0-9]+)\Z", re.ASCII)
_TX_SIGNATURE = re.compile(r"([0-9]+)-([0-9]+)\Z", re.ASCII)


def parse_tx_repeat_data(payload):
    """Parse the persisted invariant integer payload without locale rules."""
    if not isinstance(payload, str) or not payload:
        return None, "post-timer repeat payload is absent"
    repeats = []
    for expected_index, raw_repeat in enumerate(payload.split("|"), start=1):
        match = _TX_REPEAT.fullmatch(raw_repeat)
        if not match:
            return None, "repeat payload contains a non-invariant integer"
        index, duration, expected_sum, actual_sum, documents, rows = map(int, match.groups())
        if index != expected_index or min(duration, expected_sum, actual_sum, documents, rows) <= 0:
            return None, "repeat payload has an invalid number or index"
        repeats.append({
            "index": index,
            "duration": duration,
            "expected_checksum": expected_sum,
            "actual_checksum": actual_sum,
            "documents": documents,
            "rows": rows,
        })
    return repeats, ""


def detail_value(details, key):
    """Read one compact key from the saved Details string."""
    if not isinstance(details, str):
        return None
    marker = f"{key}="
    position = details.find(marker)
    if position < 0:
        return None
    value = details[position + len(marker):].split(";", maxsplit=1)[0]
    return value.strip()


def parse_tx_data_signatures(details):
    payload = detail_value(details, "data_signatures")
    if not payload:
        return None, "TX data signatures are absent from saved Details"
    signatures = payload.split("|")
    if len(signatures) != 3 or any(not _TX_SIGNATURE.fullmatch(item) for item in signatures):
        return None, "TX data signatures are incomplete or malformed"
    return signatures, ""


def known(value):
    if not value:
        return False
    if not isinstance(value, str):
        return True
    return value.strip().casefold() not in {
        "неизвестен",
        "неизвестен средствами bsl",
        "не определён средствами bsl",
        "не определен средствами bsl",
        "не определён",
        "не определен",
        "не зафиксирована",
        "не зафиксировано",
        "unknown",
        "not set",
    }


def compare_saved_runs(source, repeat, source_plan, repeat_plan, before, after, code):
    reasons = []
    limits = []
    tx_accuracy_sufficient = True
    tx_repeat_sides = None

    if repeat.get("SourceRunId") != source.get("RunId"):
        reasons.append("repeat is not linked to the selected source run")
    if repeat.get("SourceProbeCode") != code:
        reasons.append("repeat is not linked to the selected operation")
    if not repeat.get("Change"):
        reasons.append("change description is missing")

    for field in (
        "RunStatus",
        "MethodVersion",
        "PlatformVersion",
        "DatabaseMode",
        "DatabaseType",
        "Scale",
        "Profile",
        "PlanFingerprint",
    ):
        a, c = source.get(field), repeat.get(field)
        if not known(a) or not known(c):
            reasons.append(f"unknown run field: {field}")
        elif a != c:
            reasons.append(f"run field differs: {field}")

    if source.get("RunStatus") != "Завершён" or repeat.get("RunStatus") != "Завершён":
        reasons.append("both runs must be complete")

    for field in (
        "ProbeCode",
        "MetricCode",
        "Unit",
        "TargetBudget",
        "Parameters",
        "MethodVersion",
        "ImplementationId",
        "Variant",
    ):
        a, c = source_plan.get(field), repeat_plan.get(field)
        if not known(a) or not known(c):
            reasons.append(f"unknown plan field: {field}")
        elif a != c:
            reasons.append(f"plan field differs: {field}")

    for side in (before, after):
        if side.get("ProbeCode") != code:
            reasons.append("result code differs from selected operation")
        if str(side.get("Status", "")).strip().casefold() not in {
            "ок", "замедление", "узкоеместо", "узкое место", "успешно", "измерено"
        }:
            reasons.append("result is not a successful measurement")
        if not isinstance(side.get("Value"), (int, float)) or side["Value"] <= 0:
            reasons.append("measurement is missing or non-positive")
        raw = side.get("RawValues")
        if not isinstance(raw, list) or not raw:
            reasons.append("raw repeats are missing")
            continue
        if side.get("SuccessfulRepeats") != side.get("PlannedRepeats"):
            reasons.append("successful repeat count does not equal plan")
        if len(raw) != side.get("SuccessfulRepeats"):
            reasons.append("raw repeat count does not equal successful count")
        if any(not isinstance(value, (int, float)) or value <= 0 for value in raw):
            reasons.append("raw repeats contain invalid values")
        if raw and median(raw) != side.get("Value"):
            reasons.append("saved metric is not the median of raw repeats")
        if side.get("WorkVolume", 0) <= 0:
            reasons.append("work volume is unavailable")
        if side.get("TimerResolutionMs", 0) <= 0:
            reasons.append("timer resolution is unavailable")
        if raw and len(raw) > 1:
            if min(raw) != side.get("Minimum") or max(raw) != side.get("Maximum"):
                reasons.append("saved spread differs from raw repeats")
        elif raw and ("Minimum" not in side or "Maximum" not in side):
            limits.append("spread is unavailable for a single repeat")

    for field in (
        "MetricCode",
        "Unit",
        "Budget",
        "ParametersFingerprint",
        "WorkVolume",
        "WorkUnit",
        "PlannedRepeats",
        "SuccessfulRepeats",
        "TimerResolutionMs",
    ):
        a, c = before.get(field), after.get(field)
        if a is None or c is None or a == "" or c == "":
            reasons.append(f"unknown measurement field: {field}")
        elif a != c:
            reasons.append(f"measurement field differs: {field}")

    if code in {"TX_SPLIT_COMMIT", "TX_BATCH_COMMIT"}:
        parsed_sides = []
        signature_sides = []
        for side in (before, after):
            details = side.get("Details")
            if not isinstance(details, str) or not details:
                reasons.append("saved TX Details are absent")
                parsed_sides.append([])
                signature_sides.append([])
                continue
            if len(details) >= 1024:
                reasons.append("TX details reached the new 1024-character limit; payload may be truncated")
                parsed_sides.append([])
                signature_sides.append([])
                continue
            if len(details) >= 500 and not details.endswith("; tx_details_complete=1"):
                reasons.append("old TX Details reached the previous 500-character limit without a completion marker; payload may be truncated")
                parsed_sides.append([])
                signature_sides.append([])
                continue

            repeats, parse_error = parse_tx_repeat_data(detail_value(details, "tx_repeat_data"))
            if parse_error:
                reasons.append(parse_error)
                parsed_sides.append([])
            else:
                parsed_sides.append(repeats)

            signatures, signature_error = parse_tx_data_signatures(details)
            if signature_error:
                reasons.append(signature_error)
                signature_sides.append([])
            else:
                signature_sides.append(signatures)

            if parse_error:
                continue
            if len(repeats) != 3 or side.get("PlannedRepeats") != 3 or side.get("SuccessfulRepeats") != 3:
                reasons.append("TX needs three successful persisted repeats")
            if len(repeats) != side.get("PlannedRepeats"):
                reasons.append("TX payload repeat count differs from the saved plan")
            resolution_ms = side.get("TimerResolutionMs", 0)
            if any(row["duration"] < 10 * resolution_ms for row in repeats):
                tx_accuracy_sufficient = False
                limits.append("TX repeat does not cover 10 timer ticks; effect is not confirmed")
            for row in repeats:
                if row["documents"] != side.get("WorkVolume") or row["rows"] != side.get("WorkVolume"):
                    reasons.append("TX post-timer document/row count differs from planned work volume")
                if row["expected_checksum"] != row["actual_checksum"]:
                    reasons.append("TX post-timer checksum differs from expected checksum")
            if repeats and sum(row["expected_checksum"] for row in repeats) != side.get("Checksum"):
                reasons.append("TX aggregate checksum differs from per-repeat readback")
            if repeats and (min(row["duration"] for row in repeats) != side.get("Minimum")
                            or max(row["duration"] for row in repeats) != side.get("Maximum")):
                reasons.append("TX persisted min/max differs from per-repeat values")
        tx_repeat_sides = parsed_sides
        if all(parsed_sides) and all(signature_sides):
            for source_repeat, target_repeat, source_signature, target_signature in zip(
                parsed_sides[0], parsed_sides[1], signature_sides[0], signature_sides[1]
            ):
                if (source_repeat["expected_checksum"] != target_repeat["expected_checksum"]
                        or source_repeat["actual_checksum"] != target_repeat["actual_checksum"]):
                    reasons.append("TX A/C repeat content differs")
                    break
                if source_signature != target_signature:
                    reasons.append("TX A/C data signatures differ despite equal counts/checksums")
                    break
    else:
        limits.append("checksum is not an invariant of the selected operation")

    for field in ("Minimum", "Maximum", "TimerResolutionMs"):
        if field not in before or field not in after:
            reasons.append(f"unknown measurement field: {field}")

    for field in ("KnownEnvironment", "ApplicationRevision"):
        a, c = source.get(field), repeat.get(field)
        if not known(a) or not known(c):
            limits.append(f"unknown optional environment field: {field}")
        elif a != c:
            reasons.append(f"environment field differs: {field}")

    if reasons:
        return {"comparable": False, "reasons": reasons, "limits": limits}

    old, new = before["Value"], after["Value"]
    delta = new - old
    resolution = max(before["TimerResolutionMs"], after["TimerResolutionMs"])
    spread_separated = (
        before.get("SuccessfulRepeats", 0) >= 2
        and after.get("SuccessfulRepeats", 0) >= 2
        and (
        before["Maximum"] < after["Minimum"]
        or after["Maximum"] < before["Minimum"]
        )
    ) and abs(delta) > resolution and tx_accuracy_sufficient
    if code in {"TX_SPLIT_COMMIT", "TX_BATCH_COMMIT"} and tx_repeat_sides:
        source_repeats, target_repeats = tx_repeat_sides
        paired_deltas = [c["duration"] - a["duration"]
                         for a, c in zip(source_repeats or [], target_repeats or [])]
        same_direction = bool(paired_deltas) and all(value < 0 for value in paired_deltas) or bool(paired_deltas) and all(value > 0 for value in paired_deltas)
        if not same_direction:
            spread_separated = False
            limits.append("paired repeat directions are mixed or inconclusive")
    budget = after.get("Budget", 0)
    return {
        "comparable": True,
        "state": "comparable" if spread_separated and not limits else "limited",
        "source_id": source["RunId"],
        "repeat_id": repeat["RunId"],
        "before": old,
        "after": new,
        "delta": delta,
        "relative_percent": round((new / old - 1) * 100, 1),
        "speedup": round(old / new, 2),
        "returned_to_budget": new <= budget if budget > 0 else None,
        "spread_separated": spread_separated,
        "tx_accuracy_sufficient": tx_accuracy_sufficient,
        "limits": limits
        + ["per-repeat post-timer document and row counts/checksums are verified; background load and exact execution order are not persisted"],
    }


def run(run_id, source_id=None, source_code=None, *, scale=1, **overrides):
    value = {
        "RunId": run_id,
        "RunStatus": "Завершён",
        "MethodVersion": "0.0.3",
        "PlatformVersion": "8.5.1.1621",
        "DatabaseMode": "Клиент-серверный",
        "DatabaseType": "PostgreSQL",
        "Scale": scale,
        "Profile": "baseline",
        "PlanFingerprint": "baseline-v1;059:3x15",
        "KnownEnvironment": "server=bench-a;client=thin",
        "ApplicationRevision": "r17",
        "SourceRunId": source_id,
        "SourceProbeCode": source_code,
        "Change": "Один параметр конфигурации изменён",
    }
    value.update(overrides)
    return value


def plan(code="TX_SPLIT_COMMIT", **overrides):
    value = {
        "ProbeCode": code,
        "MetricCode": "db.transaction.split_ms",
        "Unit": "мс",
        "TargetBudget": 250,
        "Parameters": "work_records=15;repeats=3;order=alternating",
        "MethodVersion": "1",
        "ImplementationId": "bsl-core-0.0.3",
        "Variant": "A",
    }
    value.update(overrides)
    return value


def explicitly_linked_source(history, repeat):
    """Resolve only the persisted source ID; never substitute a newer run."""
    source_id = repeat.get("SourceRunId")
    matches = [item for item in history if item.get("RunId") == source_id]
    return matches[0] if source_id and len(matches) == 1 else None


def measurement(raw, *, code="TX_SPLIT_COMMIT", **overrides):
    work_volume = overrides.get("WorkVolume", 15)
    checksum = overrides.get("Checksum", 345)
    per_repeat_checksum = checksum // 3
    signatures = overrides.get("DataSignatures", ["101-201"] * len(raw))
    tx_payload = "|".join(
        f"{index}:{duration}:{per_repeat_checksum}:{per_repeat_checksum}:{work_volume}:{work_volume}"
        for index, duration in enumerate(raw, start=1)
    )
    value = {
        "ProbeCode": code,
        "MetricCode": "db.transaction.split_ms",
        "Value": sorted(raw)[len(raw) // 2],
        "Budget": 250,
        "Unit": "мс",
        "Status": "УзкоеМесто",
        "ParametersFingerprint": "work_records=15;repeats=3;order=alternating",
        "WorkVolume": 15,
        "WorkUnit": "records",
        "PlannedRepeats": 3,
        "SuccessfulRepeats": 3,
        "Checksum": checksum,
        "RawValues": list(raw),
        "TimerResolutionMs": 1,
        "Minimum": min(raw),
        "Maximum": max(raw),
        "TXPayload": tx_payload,
        "DataSignatures": signatures,
    }
    value.update(overrides)
    if "Details" not in overrides:
        details = (
            f"work_records={value.get('WorkVolume', 0)};"
            f"planned_repeats={value.get('PlannedRepeats', 0)};"
            f"successful_repeats={value.get('SuccessfulRepeats', 0)};"
            f"result_attempts={len(value.get('RawValues', []))};"
            f"timer_resolution_ms={value.get('TimerResolutionMs', 0)};"
            f"range_min_ms={value.get('Minimum', 0)};"
            f"range_max_ms={value.get('Maximum', 0)};"
            f"tx_repeat_data={value.get('TXPayload', '')};"
            f"data_signatures={'|'.join(value.get('DataSignatures', []))};"
            "order=alternating"
        )
        value["Details"] = details
    return value


class SavedRunComparisonBehaviorTests(unittest.TestCase):
    def compare(self, source, repeat, before, after, source_plan=None, repeat_plan=None):
        return compare_saved_runs(
            source,
            repeat,
            source_plan or plan(),
            repeat_plan or plan(),
            before,
            after,
            "TX_SPLIT_COMMIT",
        )

    def test_a_t_b_c_uses_explicit_a_even_when_b_is_newer(self):
        a = run("A", RunDate="2026-12-12T10:00:00Z")
        t = run("T", source_id="A", source_code="TX_SPLIT_COMMIT", Profile="tx-triage", RunDate="2026-12-12T11:00:00Z")
        b = run("B", RunDate="2026-12-12T12:00:00Z")
        c = run("C", source_id="A", source_code="TX_SPLIT_COMMIT", RunDate="2026-12-12T13:00:00Z")
        history = [a, t, b, c]
        self.assertEqual(history[-2]["RunId"], "B")
        selected_source = explicitly_linked_source(history, c)
        self.assertIs(selected_source, a)
        result = self.compare(selected_source, c, measurement([230, 240, 250]), measurement([70, 80, 90]))
        self.assertTrue(result["comparable"])
        self.assertEqual((result["source_id"], result["repeat_id"]), ("A", "C"))
        self.assertEqual((result["before"], result["after"], result["delta"]), (240, 80, -160))
        self.assertEqual(result["relative_percent"], -66.7)
        self.assertEqual(result["speedup"], 3.0)
        self.assertTrue(result["returned_to_budget"])

    def test_wrong_or_missing_source_link_does_not_fall_back_to_history(self):
        result = self.compare(
            run("A"), run("C", source_id="B", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]), measurement([70, 80, 90]),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("repeat is not linked to the selected source run", result["reasons"])

    def test_scale_and_plan_mismatches_block_numbers(self):
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT", scale=2),
            measurement([230, 240, 250]), measurement([70, 80, 90]),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("run field differs: Scale", result["reasons"])

    def test_partial_side_does_not_create_before_after_delta(self):
        after = measurement([70, 80], PlannedRepeats=3, SuccessfulRepeats=2)
        result = self.compare(run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
                              measurement([230, 240, 250]), after)
        self.assertFalse(result["comparable"])
        self.assertIn("successful repeat count does not equal plan", result["reasons"])

    def test_volume_and_checksum_mismatches_block_comparison(self):
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]),
            measurement([70, 80, 90], WorkVolume=14, Checksum=344),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("measurement field differs: WorkVolume", result["reasons"])
        self.assertIn("TX aggregate checksum differs from per-repeat readback", result["reasons"])
        self.assertIn("TX A/C repeat content differs", result["reasons"])

    def test_median_must_match_saved_raw_values(self):
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]), measurement([70, 80, 90], Value=60),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("saved metric is not the median of raw repeats", result["reasons"])

    def test_spread_must_match_saved_raw_values(self):
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]),
            measurement([70, 80, 90], Minimum=71),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("saved spread differs from raw repeats", result["reasons"])

    def test_overlapping_ranges_and_timer_resolution_are_not_called_improvement(self):
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 250, 270]), measurement([220, 245, 260]),
        )
        self.assertTrue(result["comparable"])
        self.assertFalse(result["spread_separated"])
        self.assertEqual(result["state"], "limited")

    def test_tx_two_to_four_ms_at_one_ms_resolution_is_low_accuracy(self):
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([2, 2, 2]), measurement([4, 4, 4]),
        )
        self.assertTrue(result["comparable"])
        self.assertFalse(result["tx_accuracy_sufficient"])
        self.assertFalse(result["spread_separated"])
        self.assertEqual(result["state"], "limited")
        self.assertTrue(any("10 timer ticks" in item for item in result["limits"]))

    def test_missing_optional_environment_is_a_limit_not_a_match_claim(self):
        result = self.compare(
            run("A", KnownEnvironment=""),
            run("C", source_id="A", source_code="TX_SPLIT_COMMIT", KnownEnvironment=""),
            measurement([230, 240, 250]), measurement([70, 80, 90]),
        )
        self.assertTrue(result["comparable"])
        self.assertEqual(result["state"], "limited")
        self.assertTrue(any("KnownEnvironment" in item for item in result["limits"]))

    def test_equal_unknown_database_type_is_not_called_a_match(self):
        result = self.compare(
            run("A", DatabaseType="Не определён средствами BSL"),
            run("C", source_id="A", source_code="TX_SPLIT_COMMIT", DatabaseType="Не определён средствами BSL"),
            measurement([230, 240, 250]), measurement([70, 80, 90]),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("unknown run field: DatabaseType", result["reasons"])

    def test_no_budget_is_not_rendered_as_budget_success(self):
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250], Budget=0), measurement([70, 80, 90], Budget=0),
        )
        self.assertIsNone(result["returned_to_budget"])

    def test_post_timer_count_and_checksum_mismatch_blocks_comparison(self):
        bad_payload = "1:70:115:114:15:15|2:80:115:115:15:15|3:90:115:115:15:15"
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]), measurement([70, 80, 90], TXPayload=bad_payload),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("TX post-timer checksum differs from expected checksum", result["reasons"])

    def test_post_timer_count_must_match_volume_on_every_repeat(self):
        bad_payload = "1:70:115:115:14:15|2:80:115:115:15:15|3:90:115:115:15:15"
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]), measurement([70, 80, 90], TXPayload=bad_payload),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("TX post-timer document/row count differs from planned work volume", result["reasons"])

    def test_equal_counts_and_checksums_with_different_saved_signatures_are_incompatible(self):
        before = measurement([230, 240, 250], DataSignatures=["101-201"] * 3)
        after = measurement([70, 80, 90], DataSignatures=["303-404"] * 3)
        self.assertEqual(before["Checksum"], after["Checksum"])
        self.assertEqual(before["WorkVolume"], after["WorkVolume"])
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            before, after,
        )
        self.assertFalse(result["comparable"])
        self.assertIn(
            "TX A/C data signatures differ despite equal counts/checksums",
            result["reasons"],
        )

    def test_legacy_500_limit_details_without_completion_marker_are_incompatible(self):
        after = measurement([70, 80, 90])
        prefix = after["Details"].split(";data_signatures=", maxsplit=1)[0]
        signature_payload = "|".join(["2147483628-2147483586"] * 3)
        marker = ";data_signatures="
        padding_marker = ";padding="
        full_length = 505
        padding_length = full_length - len(prefix) - len(padding_marker) - len(marker) - len(signature_payload)
        self.assertGreater(padding_length, 0)
        full_details = (
            prefix + padding_marker + ("x" * padding_length)
            + marker + signature_payload
        )
        self.assertEqual(len(full_details), full_length)
        saved_details = full_details[:500]
        self.assertEqual(len(saved_details), 500)
        self.assertTrue(saved_details.endswith("-21474"))

        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]), measurement([70, 80, 90], Details=saved_details),
        )
        self.assertFalse(result["comparable"])
        self.assertIn(
            "old TX Details reached the previous 500-character limit without a completion marker; payload may be truncated",
            result["reasons"],
        )

    def test_completed_505_and_508_character_raw_details_round_trip_and_compare(self):
        completion_marker = "; tx_details_complete=1"

        def complete_at_length(details, raw_length):
            marker = ";padding="
            padding_length = raw_length - len(details) - len(marker)
            self.assertGreaterEqual(padding_length, 0)
            raw_details = details + marker + ("x" * padding_length)
            self.assertEqual(len(raw_details), raw_length)
            return raw_details + completion_marker

        for raw_length in (505, 508):
            with self.subTest(raw_length=raw_length):
                before = measurement([230, 240, 250])
                after = measurement([70, 80, 90])
                before["Details"] = complete_at_length(before["Details"], raw_length)
                after["Details"] = complete_at_length(after["Details"], raw_length)
                self.assertEqual(len(before["Details"]), raw_length + len(completion_marker))
                self.assertEqual(len(after["Details"]), raw_length + len(completion_marker))
                result = self.compare(
                    run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
                    before, after,
                )
                self.assertTrue(result["comparable"], result)
                self.assertEqual((result["before"], result["after"], result["delta"]), (240, 80, -160))

    def test_marked_details_at_1024_character_storage_limit_are_incompatible(self):
        completion_marker = "; tx_details_complete=1"
        details = measurement([70, 80, 90])["Details"]
        padding_marker = ";padding="
        padding_length = 1024 - len(details) - len(padding_marker) - len(completion_marker)
        self.assertGreaterEqual(padding_length, 0)
        details = details + padding_marker + ("x" * padding_length) + completion_marker
        self.assertEqual(len(details), 1024)
        self.assertTrue(details.endswith(completion_marker))

        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]), measurement([70, 80, 90], Details=details),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("TX details reached the new 1024-character limit; payload may be truncated", result["reasons"])

    def test_stale_payload_without_postwrite_readback_is_blocked(self):
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250], TXPayload=""), measurement([70, 80, 90]),
        )
        self.assertFalse(result["comparable"])
        self.assertIn("post-timer repeat payload is absent", result["reasons"])

    def test_partial_and_unequal_repeat_payloads_are_blocked(self):
        partial = measurement([70, 80], PlannedRepeats=3, SuccessfulRepeats=2)
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]), partial,
        )
        self.assertFalse(result["comparable"])
        self.assertIn("TX needs three successful persisted repeats", result["reasons"])

    def test_locale_independent_payload_parser_accepts_ascii_integers_and_rejects_decimal_comma(self):
        valid, error = parse_tx_repeat_data("1:240:115:115:15:15|2:250:115:115:15:15|3:260:115:115:15:15")
        self.assertEqual(error, "")
        self.assertEqual([item["duration"] for item in valid], [240, 250, 260])
        invalid, error = parse_tx_repeat_data("1:240,5:115:115:15:15|2:250:115:115:15:15|3:260:115:115:15:15")
        self.assertIsNone(invalid)
        self.assertIn("non-invariant integer", error)

    def test_mixed_paired_repeat_directions_do_not_claim_improvement(self):
        result = self.compare(
            run("A"), run("C", source_id="A", source_code="TX_SPLIT_COMMIT"),
            measurement([230, 240, 250]), measurement([200, 245, 220]),
        )
        self.assertTrue(result["comparable"])
        self.assertFalse(result["spread_separated"])
        self.assertEqual(result["state"], "limited")

    def test_bsl_module_declares_explicit_links_and_raw_validation(self):
        from pathlib import Path

        source = Path(
            "edt/benchmark/src/CommonModules/БенчмаркСравнениеЭкспериментов/Module.bsl"
        ).read_text(encoding="utf-8")
        for token in (
            "СформироватьСравнениеПрогонаПоID",
            "НайтиДокументыПрогонаТолькоПоID",
            "РазобратьTXPayloadДляСравнения",
            "tx_repeat_data=",
            "ФактическаяКонтрольнаяСумма",
            "ЧислоДокументов",
            "ЧислоСтрок",
            "СформироватьСравнениеСохранённыхПрогонов",
            "SourceRunId",
            "SourceProbeCode",
            "RawValues",
            "WorkVolume",
            "WorkUnit",
            "PlannedRepeats",
            "SuccessfulRepeats",
            "TimerResolutionMs",
            "tx_details_complete=1",
            "нового лимита 1024 символов",
            "РазницаОтделенаОтРазброса",
            "Post-timer readback TX",
        ):
            self.assertIn(token, source)


if __name__ == "__main__":
    unittest.main()
