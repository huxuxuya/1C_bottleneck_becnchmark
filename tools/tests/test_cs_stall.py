from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools.scripts.cs_stall import diagnose


class StallTests(unittest.TestCase):
    @patch('tools.scripts.cs_stall.subprocess.run')
    def test_quiet_module(self, run):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            log = folder / 'yaxunit.log'
            log.write_text('Запуск тестов модуля `BenchmarkTests.Тест_Гость06`')
            t = log.stat().st_mtime
            start = int(t)
            self.assertIsNone(diagnose(folder, start, t+44))
            run.assert_not_called()
            run.return_value.stdout = b'2026-12-14T20:29:21Z WARN Unsupported binary RPC request private'
            self.assertNotIn('callPutEventContext', diagnose(folder, start, t+45))
            run.return_value.stdout = (
                b'2026-12-14T20:29:21Z WARN Unsupported binary RPC request mode=4 '
                b'iid=Some(7f58f27d-5ad8-43a1-aa1e-c982f41bed5c) method=Some(2) bytes=2492 private')
            hint = diagnose(folder, start, t+45)
            self.assertIn('20:29:21Z', hint)
            self.assertNotIn('private', hint)
            run.side_effect = subprocess.TimeoutExpired('docker', 4)
            self.assertIn('недоступен', diagnose(folder, start, t+45))
            (folder / 'junit.xml').touch()
            self.assertIsNone(diagnose(folder, start, t+50))
