import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ci_report  # noqa: E402


SAMPLE_TSV = """\
2026-12-18T07:33:21+0300\tТривиальная\tСтандарты кодирования\tbenchmark\tcom.e1c.v8codestyle.bsl:doc\tОбщийМодуль.БенчмаркРаннер.Модуль\tстрока 12\tВозможно параметр указан в описании
2026-12-18T07:34:48+0300\tКритическая\tОшибки\tbenchmark\tbsl:syntax\tОбщийМодуль.БенчмаркРаннер.Модуль\tстрока 99\tНеопределенный метод <script>alert(1)</script>
2026-12-18T07:35:00+0300\tЗначительная\tСтандарты\tBenchmarkTests\tbsl:warn\tОбщийМодуль.ТестМодуль.Модуль\tline 42\tWarning message
"""

SAMPLE_JUNIT = """\
<?xml version="1.0" encoding="UTF-8"?>
<testsuites>
  <testsuite name="Suite A" classname="Тест_А" tests="3" errors="0" skipped="1" failures="1" time="12.5" context="Сервер">
    <testcase name="TestPass" classname="Тест_А.TestPass" time="2.1" context="Сервер"/>
    <testcase name="TestFail" classname="Тест_А.TestFail" time="10.4" context="Сервер">
      <failure message="Ожидалось 1, получено 2">Line 55 assertion failed</failure>
    </testcase>
    <testcase name="TestSkip" classname="Тест_А.TestSkip" time="0.0" context="Сервер">
      <skipped message="Пропущен"/>
    </testcase>
  </testsuite>
  <properties>
    <property name="ВерсияПлатформы" value="8.5.1.1529"/>
    <property name="ВерсияТестовогоДвижка" value="25.12"/>
  </properties>
</testsuites>
"""


class TestCiReport(unittest.TestCase):
    def test_parse_edt_tsv_ru_and_en(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "edt.tsv"
            p.write_text(SAMPLE_TSV, encoding="utf-8")
            changed = {"edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"}
            res = ci_report.parse_edt_tsv([p], changed_files=changed)

            self.assertEqual(res["total"], 3)
            self.assertEqual(res["errors"], 1)
            self.assertEqual(res["warnings"], 1)
            self.assertEqual(res["minor_info"], 1)
            self.assertEqual(res["in_changed_count"], 2)
            top = res["items"][0]
            self.assertEqual(top["severity"], "CRITICAL")
            self.assertEqual(top["line"], 99)
            self.assertTrue(top["in_changed"])

    def test_parse_junit_xml(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "junit.xml"
            p.write_text(SAMPLE_JUNIT, encoding="utf-8")
            res = ci_report.parse_junit_xml(p)

            self.assertTrue(res["present"])
            self.assertEqual(res["total"], 3)
            self.assertEqual(res["passed"], 1)
            self.assertEqual(res["failures"], 1)
            self.assertEqual(res["skipped"], 1)
            self.assertEqual(res["properties"]["ВерсияПлатформы"], "8.5.1.1529")

    def test_end_to_end_outputs_and_escaping(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsv = root / "bench.tsv"
            junit = root / "junit.xml"
            timings = root / "timings.json"
            baseline = root / "baseline.json"
            out = root / "out"
            summary_target = root / "GITHUB_STEP_SUMMARY"

            tsv.write_text(SAMPLE_TSV, encoding="utf-8")
            junit.write_text(SAMPLE_JUNIT, encoding="utf-8")
            timings.write_text(
                json.dumps([
                    {"name": "EDT Validate", "conclusion": "success", "seconds": 32.0},
                    {"name": "Run YAxUnit Tests", "conclusion": "failure", "seconds": 120.5},
                ]),
                encoding="utf-8",
            )
            baseline.write_text(
                json.dumps({
                    "total_step_time_s": 130.0,
                    "case_times": {"Тест_А.TestFail": 8.0},
                }),
                encoding="utf-8",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ci_report.main([
                    "--junit", str(junit),
                    "--edt-tsv", str(tsv),
                    "--timings-json", str(timings),
                    "--baseline-json", str(baseline),
                    "--out-dir", str(out),
                    "--summary-file", str(summary_target),
                    "--emit-annotations",
                    "--scope", "all",
                    "--v8-ver", "8.5.1",
                    "--ib-cache-hit", "true",
                ])
            self.assertEqual(rc, 0)

            summary = (out / "summary.md").read_text(encoding="utf-8")
            pr_comment = (out / "pr-comment.md").read_text(encoding="utf-8")
            html_doc = (out / "report.html").read_text(encoding="utf-8")
            metrics = json.loads((out / "metrics.json").read_text(encoding="utf-8"))

            self.assertNotIn("pie showData", summary)
            self.assertIn("Таймлайн шагов", summary)
            self.assertIn("██", summary)
            self.assertIn("TestFail", summary)
            self.assertIn("IB hit", summary)
            self.assertIn(ci_report.COMMENT_MARKER, pr_comment)
            self.assertTrue(summary_target.exists())

            # Ensure </script> injection is prevented in embedded JSON
            self.assertNotIn("<script>alert(1)</script>", html_doc)
            self.assertIn("donut", html_doc)
            self.assertEqual(metrics["junit"]["total"], 3)

            annotations = buf.getvalue()
            self.assertIn("::error file=edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl,line=99", annotations)
            self.assertIn("::error title=YAxUnit failed::", annotations)

    def test_before_after_screenshot_pairs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b_dir = root / "before"
            a_dir = root / "after"
            out = root / "out"
            changed = root / "changed.txt"
            b_dir.mkdir()
            a_dir.mkdir()
            # Minimal valid 1x1 PNG bytes
            png1 = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
            png2 = png1 + b"\x00"
            (b_dir / "ui-main.png").write_bytes(png1)
            (a_dir / "ui-main.png").write_bytes(png2)
            (b_dir / "ui-same.png").write_bytes(png1)
            (a_dir / "ui-same.png").write_bytes(png1)
            (a_dir / "ui-new.png").write_bytes(png1)
            changed.write_text("edt/benchmark/src/DataProcessors/X/Forms/Main/Form.form\n", encoding="utf-8")

            rc = ci_report.main([
                "--out-dir", str(out),
                "--baseline-screenshots-dir", str(b_dir),
                "--current-screenshots-dir", str(a_dir),
                "--changed-files", str(changed),
                "--preview-base-url", "https://raw.githubusercontent.com/org/repo/ci-previews/pr-38",
                "--sha", "deadbeef1234",
            ])
            self.assertEqual(rc, 0)
            html_doc = (out / "report.html").read_text(encoding="utf-8")
            summary = (out / "summary.md").read_text(encoding="utf-8")
            pr_comment = (out / "pr-comment.md").read_text(encoding="utf-8")
            self.assertIn("ba-slider", html_doc)
            self.assertIn("Сравнение форм: Было / Стало", html_doc)
            self.assertIn("ui-main.png", summary)
            self.assertIn("board-scorecard.svg", summary)
            self.assertIn("![ui-main.png](https://raw.githubusercontent.com/org/repo/ci-previews/pr-38/ui-main.png?v=deadbeef)", pr_comment)

    def test_edt_exact_diff_and_history_trend(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base_tsv = root / "base.tsv"
            curr_tsv = root / "curr.tsv"
            history_file = root / "history.json"
            out = root / "out"

            base_tsv.write_text(
                "2026-12-18T07:00:00+0300\tЗначительная\tСтандарты\tbenchmark\tbsl:old\tОбщийМодуль.А.Модуль\tстрока 10\tOld warning\n"
                "2026-12-18T07:00:00+0300\tЗначительная\tСтандарты\tbenchmark\tbsl:gone\tОбщийМодуль.Б.Модуль\tстрока 5\tResolved warning\n",
                encoding="utf-8",
            )
            curr_tsv.write_text(
                "2026-12-19T07:00:00+0300\tЗначительная\tСтандарты\tbenchmark\tbsl:old\tОбщийМодуль.А.Модуль\tстрока 15\tOld warning\n"
                "2026-12-19T07:00:00+0300\tЗначительная\tСтандарты\tbenchmark\tbsl:new\tОбщийМодуль.А.Модуль\tстрока 42\tBrand new warning\n",
                encoding="utf-8",
            )
            history_file.write_text(
                json.dumps([
                    {"sha": "aaa11111", "total_step_time_s": 100.0},
                    {"sha": "bbb22222", "total_step_time_s": 120.0},
                ]),
                encoding="utf-8",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = ci_report.main([
                    "--edt-tsv", str(curr_tsv),
                    "--baseline-edt-tsv", str(base_tsv),
                    "--history-json", str(history_file),
                    "--report-url", "https://example.github.io/bench/",
                    "--emit-annotations",
                    "--out-dir", str(out),
                    "--sha", "ccc33333",
                ])
            self.assertEqual(rc, 0)

            summary = (out / "summary.md").read_text(encoding="utf-8")
            html_doc = (out / "report.html").read_text(encoding="utf-8")
            new_hist = json.loads((out / "history.json").read_text(encoding="utf-8"))
            self.assertEqual(len(new_hist), 3)
            self.assertIn("+1 новых", summary)
            self.assertIn("-1` закрыто", summary)
            self.assertIn("line [100, 120, 0]", summary)
            self.assertIn("https://example.github.io/bench/", summary)
            self.assertIn("trend-svg", html_doc)
            self.assertIn('data-efilter="new"', html_doc)
            # Only the brand new warning is annotated, NOT the shifted old warning
            ann = buf.getvalue()
            self.assertIn("Brand new warning", ann)
            self.assertNotIn("Old warning", ann)

    def test_missing_inputs_are_graceful(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            rc = ci_report.main(["--out-dir", str(out)])
            self.assertEqual(rc, 0)
            self.assertTrue((out / "report.html").is_file())
            self.assertTrue((out / "summary.md").is_file())
            self.assertTrue((out / "board-scorecard.svg").is_file())
            self.assertTrue((out / "board-matrix.svg").is_file())
            self.assertTrue((out / "board-timeline.svg").is_file())

    def test_control_objectives_and_visible_form_grid(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsv1 = root / "edt-validate-benchmark.tsv"
            tsv2 = root / "edt-validate-BenchmarkTests.tsv"
            junit = root / "junit.xml"
            designer_exit = root / "designer-check-exit.txt"
            yax_exit = root / "yaxunit-exit.txt"
            timings = root / "timings.json"
            shots = root / "screenshots"
            out = root / "out"

            tsv1.write_text("", encoding="utf-8")
            tsv2.write_text("", encoding="utf-8")
            junit.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<testsuites><testsuite name="S" tests="2" failures="0" errors="0" skipped="0" time="3.2">'
                '<testcase name="T1" classname="S.T1" time="1.2"/>'
                '<testcase name="T2" classname="S.T2" time="2.0"/>'
                '</testsuite></testsuites>',
                encoding="utf-8",
            )
            designer_exit.write_bytes(b"\xef\xbb\xbf0\r\n")
            yax_exit.write_text("0\n", encoding="utf-8")
            timings.write_text(json.dumps([
                {"name": "EDT Validate & Export to XML", "conclusion": "success", "seconds": 45.0},
                {"name": "Run YAxUnit Tests", "conclusion": "success", "seconds": 60.0},
            ]), encoding="utf-8")
            shots.mkdir()
            png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
            for name in (
                "form-1280x720-start.png",
                "form-1440x900-start.png",
                "form-1440x900-details.png",
                "form-1440x900-files.png",
            ):
                (shots / name).write_bytes(png)

            rc = ci_report.main([
                "--edt-tsv", str(tsv1),
                "--edt-tsv", str(tsv2),
                "--junit", str(junit),
                "--designer-exit-file", str(designer_exit),
                "--yaxunit-exit-file", str(yax_exit),
                "--timings-json", str(timings),
                "--screenshots-dir", str(shots),
                "--preview-base-url", "https://raw.githubusercontent.com/org/repo/abc1234/pr-77",
                "--run-id", "999-1",
                "--scope", "all",
                "--effective-scope", "all",
                "--v8-ver", "8.5.1.1529",
                "--sha", "deadbeef1234",
                "--run-url", "https://github.com/org/repo/actions/runs/999",
                "--out-dir", str(out),
            ])
            self.assertEqual(rc, 0)

            metrics = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(metrics["checks"]["release_verdict"], "READY TO MERGE")
            self.assertEqual(metrics["designer"]["ok"], True)
            self.assertEqual(metrics["screenshots"]["form_count"], 4)

            summary = (out / "summary.md").read_text(encoding="utf-8")
            pr_comment = (out / "pr-comment.md").read_text(encoding="utf-8")
            for doc in (summary, pr_comment):
                self.assertIn("board-scorecard.svg?v=999-1", doc)
                self.assertIn("board-matrix.svg?v=999-1", doc)
                self.assertIn("board-edt.svg?v=999-1", doc)
                self.assertIn("board-tests.svg?v=999-1", doc)
                self.assertIn("board-timeline.svg?v=999-1", doc)
                # Legacy ugly tables, ASCII bars and Mermaid xychart must be gone!
                self.assertNotIn("██", doc)
                self.assertNotIn("xychart-beta", doc)
                self.assertNotIn("CO-01 · Диагностика EDT", doc)
                self.assertNotIn("Топ-5 самых медленных тестов", doc)
                # CO-04 form screenshots must appear AFTER all SVG boards (at the bottom)
                self.assertGreater(doc.index("CO-04 · Результаты открытия формы"), doc.index("board-timeline.svg?v=999-1"))
                # All 4 primary form screenshots must be visible WITHOUT <details> hiding
                before_details = doc.split("<details>")[0]
                for img_name in (
                    "form-1280x720-start.png",
                    "form-1440x900-start.png",
                    "form-1440x900-details.png",
                    "form-1440x900-files.png",
                ):
                    self.assertIn(img_name, before_details)

            for svg_name in ("board-scorecard.svg", "board-matrix.svg", "board-edt.svg", "board-tests.svg", "board-timeline.svg"):
                svg_text = (out / svg_name).read_text(encoding="utf-8")
                self.assertIn("<svg", svg_text)
                self.assertNotIn("<script", svg_text.lower())
                self.assertNotIn("<foreignobject", svg_text.lower())

            # Without designer exit file, CO-02 must honestly be NOT VERIFIED -> CONDITIONAL
            out2 = root / "out2"
            rc2 = ci_report.main([
                "--edt-tsv", str(tsv1),
                "--edt-tsv", str(tsv2),
                "--junit", str(junit),
                "--timings-json", str(timings),
                "--screenshots-dir", str(shots),
                "--out-dir", str(out2),
            ])
            self.assertEqual(rc2, 0)
            m2 = json.loads((out2 / "metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(m2["checks"]["release_verdict"], "CONDITIONAL")
            co2 = [c for c in m2["checks"]["items"] if c["id"] == "CO-02"][0]
            self.assertEqual(co2["status"], "NOT VERIFIED")

    def test_sonar_5_audit_boards(self):
        import ci_audit_boards
        import xml.etree.ElementTree as ET
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data_file = root / "sonar.json"
            out = root / "boards"
            data_file.write_text(json.dumps({
                "sha": "abc12345def",
                "scan_mode": "full",
                "quality_gate": "OK",
                "total_issues": 42,
                "new_issues": 2,
                "types": {"BUG": 0, "VULNERABILITY": 0, "CODE_SMELL": 42},
                "severities": {"BLOCKER": 0, "CRITICAL": 0, "MAJOR": 10, "MINOR": 20, "INFO": 12},
                "sqale_index": 185,
                "sqale_rating": "A",
                "reliability_rating": "A",
                "security_rating": "A",
                "duplicated_lines_density": 1.2,
                "security_hotspots": 1,
                "ncloc": "12.4k",
                "top_files": [
                    {"val": "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl", "count": 18},
                    {"val": "edt/benchmark/src/CommonModules/Гость13/Module.bsl", "count": 11},
                ],
                "top_rules": [
                    {"val": "bsl-language-server:CognitiveComplexity", "count": 14},
                    {"val": "bsl-language-server:LineLength", "count": 9},
                ],
                "delta_vs_main": {
                    "has_baseline": True,
                    "baseline_label": "main",
                    "total_issues": -5,
                    "bugs": 0,
                    "code_smells": -5,
                    "sqale_index": -30,
                    "rule_changes": [
                        {"rule": "bsl-language-server:LineLength", "prev": 14, "curr": 9, "delta": -5},
                    ],
                },
            }), encoding="utf-8")
            rc = ci_audit_boards.main(["--sonar-json", str(data_file), "--out-dir", str(out)])
            self.assertEqual(rc, 0)
            expected = (
                "board-scorecard.svg",
                "board-matrix.svg",
                "board-sonar-modules.svg",
                "board-sonar-rules.svg",
                "board-sonar-delta.svg",
            )
            for name in expected:
                p = out / name
                self.assertTrue(p.is_file(), f"Missing {name}")
                ET.parse(p)
                txt = p.read_text(encoding="utf-8")
                self.assertNotIn("<script", txt.lower())
                self.assertNotIn("<foreignobject", txt.lower())
            self.assertIn("БенчмаркРаннер", (out / "board-sonar-modules.svg").read_text(encoding="utf-8"))
            self.assertIn("bsl:CognitiveComplexity", (out / "board-sonar-rules.svg").read_text(encoding="utf-8"))
            delta_svg = (out / "board-sonar-delta.svg").read_text(encoding="utf-8")
            self.assertIn("-5 ▼ улучшение", delta_svg)
            self.assertIn("-30m ▼ улучшение", delta_svg)

    def _write_clean_inputs(self, root: Path):
        tsv1 = root / "edt-validate-benchmark.tsv"
        tsv2 = root / "edt-validate-BenchmarkTests.tsv"
        junit = root / "junit.xml"
        designer_exit = root / "designer-check-exit.txt"
        yax_exit = root / "yaxunit-exit.txt"
        timings = root / "timings.json"
        tsv1.write_text("", encoding="utf-8")
        tsv2.write_text("", encoding="utf-8")
        junit.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<testsuites><testsuite name="S" tests="2" failures="0" errors="0" skipped="0" time="3.2">'
            '<testcase name="T1" classname="S.T1" time="1.2"/>'
            '<testcase name="T2" classname="S.T2" time="2.0"/>'
            '</testsuite></testsuites>',
            encoding="utf-8",
        )
        designer_exit.write_bytes(b"\xef\xbb\xbf0\r\n")
        yax_exit.write_text("0\n", encoding="utf-8")
        timings.write_text(json.dumps([
            {"name": "EDT Validate & Export to XML", "conclusion": "success", "seconds": 45.0},
            {"name": "Run YAxUnit Tests", "conclusion": "success", "seconds": 60.0},
        ]), encoding="utf-8")
        return tsv1, tsv2, junit, designer_exit, yax_exit, timings

    def test_screenshots_skipped_shows_top_banner_and_skip_status(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsv1, tsv2, junit, designer_exit, yax_exit, timings = self._write_clean_inputs(root)
            out = root / "out"
            reason = "в PR нет изменений форм/UI"
            rc = ci_report.main([
                "--edt-tsv", str(tsv1),
                "--edt-tsv", str(tsv2),
                "--junit", str(junit),
                "--designer-exit-file", str(designer_exit),
                "--yaxunit-exit-file", str(yax_exit),
                "--timings-json", str(timings),
                "--screenshots-skip-reason", reason,
                "--preview-base-url", "https://example.test/pr-1",
                "--out-dir", str(out),
            ])
            self.assertEqual(rc, 0)
            metrics = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(metrics["checks"]["release_verdict"], "READY TO MERGE")
            co4 = [c for c in metrics["checks"]["items"] if c["id"] == "CO-04"][0]
            self.assertEqual(co4["status"], "SKIP")
            self.assertEqual(co4["metric"], "пропущено")
            self.assertIn(reason, co4["reason"])
            self.assertEqual(metrics["screenshots"]["skip_reason"], reason)

            pr_comment = (out / "pr-comment.md").read_text(encoding="utf-8")
            self.assertIn("> [!NOTE]", pr_comment)
            self.assertIn("Скриншоты формы (`CO-04`) не снимались:", pr_comment)
            self.assertIn(reason, pr_comment)
            self.assertLess(pr_comment.index("> [!NOTE]"), pr_comment.index("![Executive Board]"))

            scorecard_svg = (out / "board-scorecard.svg").read_text(encoding="utf-8")
            matrix_svg = (out / "board-matrix.svg").read_text(encoding="utf-8")
            import re
            scorecard_text = " ".join(re.sub(r"<[^>]+>", " ", scorecard_svg).split())
            matrix_text = " ".join(re.sub(r"<[^>]+>", " ", matrix_svg).split())
            self.assertIn("SKIP", scorecard_text)
            self.assertIn(reason, scorecard_text)
            self.assertIn("SKIP", matrix_text)
            self.assertIn(reason, matrix_text)

    def test_screenshots_missing_without_reason_shows_warning_banner(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsv1, tsv2, junit, designer_exit, yax_exit, timings = self._write_clean_inputs(root)
            out = root / "out"
            rc = ci_report.main([
                "--edt-tsv", str(tsv1),
                "--edt-tsv", str(tsv2),
                "--junit", str(junit),
                "--designer-exit-file", str(designer_exit),
                "--yaxunit-exit-file", str(yax_exit),
                "--timings-json", str(timings),
                "--preview-base-url", "https://example.test/pr-1",
                "--out-dir", str(out),
            ])
            self.assertEqual(rc, 0)
            metrics = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
            co4 = [c for c in metrics["checks"]["items"] if c["id"] == "CO-04"][0]
            self.assertEqual(co4["status"], "NOT VERIFIED")

            pr_comment = (out / "pr-comment.md").read_text(encoding="utf-8")
            self.assertIn("> [!WARNING]", pr_comment)
            self.assertIn("Скриншоты формы (`CO-04`) не получены:", pr_comment)
            self.assertLess(pr_comment.index("> [!WARNING]"), pr_comment.index("![Executive Board]"))

    def test_screenshots_skipped_code_maps_to_russian_reason(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsv1, tsv2, junit, designer_exit, yax_exit, timings = self._write_clean_inputs(root)
            out = root / "out"
            rc = ci_report.main([
                "--edt-tsv", str(tsv1),
                "--edt-tsv", str(tsv2),
                "--junit", str(junit),
                "--designer-exit-file", str(designer_exit),
                "--yaxunit-exit-file", str(yax_exit),
                "--timings-json", str(timings),
                "--screenshots-skip-reason", "no-ui-changes",
                "--preview-base-url", "https://example.test/pr-1",
                "--out-dir", str(out),
            ])
            self.assertEqual(rc, 0)
            pr_comment = (out / "pr-comment.md").read_text(encoding="utf-8")
            self.assertIn("> [!NOTE]", pr_comment)
            self.assertIn("в PR нет изменений форм, модулей форм или скрипта захвата", pr_comment)

    def test_screenshots_present_omits_skip_banner(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tsv1, tsv2, junit, designer_exit, yax_exit, timings = self._write_clean_inputs(root)
            shots = root / "screenshots"
            shots.mkdir()
            png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
            for name in ("form-1280x720-start.png", "form-1440x900-start.png"):
                (shots / name).write_bytes(png)
            out = root / "out"
            rc = ci_report.main([
                "--edt-tsv", str(tsv1),
                "--edt-tsv", str(tsv2),
                "--junit", str(junit),
                "--designer-exit-file", str(designer_exit),
                "--yaxunit-exit-file", str(yax_exit),
                "--timings-json", str(timings),
                "--screenshots-dir", str(shots),
                "--preview-base-url", "https://example.test/pr-1",
                "--out-dir", str(out),
            ])
            self.assertEqual(rc, 0)
            pr_comment = (out / "pr-comment.md").read_text(encoding="utf-8")
            self.assertNotIn("не снимались", pr_comment)
            self.assertNotIn("не получены", pr_comment)


if __name__ == "__main__":
    unittest.main()
