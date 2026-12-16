import base64
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools/scripts/form_preview.py"
SPEC = importlib.util.spec_from_file_location("form_preview", SCRIPT)
form_preview = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(form_preview)


class FormPreviewTests(unittest.TestCase):
    def test_snapshot_id_covers_form_and_module_bytes(self):
        first = form_preview.snapshot_id(b"form", b"module")
        self.assertEqual(first, form_preview.snapshot_id(b"form", b"module"))
        self.assertNotEqual(first, form_preview.snapshot_id(b"form ", b"module"))
        self.assertNotEqual(first, form_preview.snapshot_id(b"form", b"module "))

    def test_vendor_matches_pinned_upstream_manifest(self):
        manifest, scripts, styles = form_preview.checked_manifest()
        lock = json.loads(form_preview.LOCK.read_text(encoding="utf-8"))
        self.assertEqual(scripts, lock["loadedScripts"])
        self.assertEqual(styles, lock["loadedStyles"])
        self.assertEqual(scripts, [name for name in manifest["scripts"] if name in scripts])
        self.assertEqual(lock["commit"], "d24f9089dd1d483c7562ffdf9337079ed792073c")

    def test_generated_html_embeds_form_and_loads_core_in_manifest_order(self):
        manifest, scripts, styles = form_preview.checked_manifest()
        source = b"<form:Form xmlns:form=\"http://g5.1c.ru/v8/dt/form\" />"
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            result = form_preview.build_html(output, source, "form-sha", "module-sha", "snapshot",
                                             manifest, scripts, styles)
        self.assertIn("window.ProjFormConverter.convert(formText)", result)
        self.assertIn("window.FormPreview.parse(converted.xml", result)
        positions = [result.index(f"/browser/{name}") for name in scripts]
        self.assertEqual(positions, sorted(positions))
        source64 = base64.b64encode(source).decode("ascii")
        self.assertIn(f'<script id="form-source" type="application/octet-stream">{source64}</script>', result)

    def test_report_parser_reads_chromium_serialized_json(self):
        expected = {"status": "ok", "label": "Проверка формы"}
        encoded = quote(json.dumps(expected, ensure_ascii=False), safe="~!*'()-._")
        parser = form_preview.ReportParser()
        parser.feed(f'<html><div id="preview-report" data-json="{encoded}"></div></html>')
        self.assertEqual(parser.parse(), expected)


if __name__ == "__main__":
    unittest.main()
