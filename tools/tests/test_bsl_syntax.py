"""Opt-in local parser regression tests, independent of the current form edits."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/bsl_syntax.py"


@unittest.skipUnless(os.getenv("TEST_BSL_SYNTAX") == "1", "requires JDK 21+ and local BSL LS")
class SyntaxTests(unittest.TestCase):
    def check(self, path):
        return subprocess.run([sys.executable, "-B", SCRIPT, path], timeout=30,
                              capture_output=True, text=True)

    def test_edit_and_repair_same_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Проверка формы.bsl"
            valid = "Процедура Проверка()\nЕсли Истина Тогда\nВозврат;\nКонецЕсли;\nКонецПроцедуры\n"
            path.write_text(valid, encoding="utf-8-sig")
            self.assertEqual(self.check(path).returncode, 0)
            path.write_text(valid.replace("КонецЕсли;", ""))
            failure = self.check(path)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn(f"{path}:5:", failure.stderr)
            path.write_text(valid)
            self.assertEqual(self.check(path).returncode, 0)

    def test_nested_split_call_does_not_hide_missing_endif(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Module.bsl"
            code = "Процедура П()\nОбъект.Ф(Модуль.\nМетод(1));\nКонецПроцедуры"
            path.write_text(code)
            self.assertEqual(self.check(path).returncode, 0)
            path.write_text(code.replace("Объект.", "Если Истина Тогда\nОбъект."))
            self.assertNotEqual(self.check(path).returncode, 0)
