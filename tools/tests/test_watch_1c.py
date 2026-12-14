import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

WATCH = Path(__file__).resolve().parents[1] / "scripts/watch_1c.py"


class WatchClient(unittest.TestCase):
    def run_client(self, code, startup=10, idle=0):
        with tempfile.TemporaryDirectory() as directory:
            return subprocess.run(
                [sys.executable, str(WATCH), "y.log", "p.log", sys.executable,
                 "-c", "from pathlib import Path; import time; " + code],
                cwd=directory, text=True, capture_output=True, timeout=6,
                env=dict(os.environ, YAXUNIT_STARTUP_TIMEOUT=str(startup),
                         YAXUNIT_IDLE_TIMEOUT=str(idle)))

    def test_hanging_syntax_error(self):
        result = self.run_client(
            """Path('p.log').write_text("{ОбщийМодуль.БенчмаркРаннер.Модуль(4918,4)}: Ожидается ключевое слово 'КонецЕсли'"); time.sleep(20)""")
        self.assertEqual(result.returncode, 65)
        self.assertIn("4918,4", result.stderr)

    def test_error_even_on_clean_exit(self):
        result = self.run_client("Path('y.log').write_text('Ошибка инициализации модуля')")
        self.assertEqual(result.returncode, 65)

    def test_missing_start(self):
        self.assertEqual(self.run_client("time.sleep(20)", startup=1).returncode, 124)

    def test_idle_limit(self):
        result = self.run_client("Path('y.log').write_text('start'); time.sleep(20)", idle=1)
        self.assertEqual(result.returncode, 124)
        self.assertIn("не менялись", result.stderr)

    def test_exit_status(self):
        for status in (0, 7):
            result = self.run_client(f"Path('y.log').write_text('start'); exit({status})")
            self.assertEqual(result.returncode, status)
