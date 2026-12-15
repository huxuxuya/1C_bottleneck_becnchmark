import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.scripts import ui_step


class DriverStepTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.log = self.out / 'steps.log'
        self.log.write_text('[00:01:00] READY-3 after step-2\n')
        (self.out / 'ready-3').touch()

    def send(self, number=3, started=0):
        with contextlib.redirect_stdout(io.StringIO()):
            ui_step.step(self.out, started, (1440, 900), number, 'wheel', [5, 6, 800, 500])

    def test_wrong_step_or_old_run_never_writes(self):
        with self.assertRaises(ValueError):
            self.send(2)
        with self.assertRaises(ValueError):
            self.send(started=self.log.stat().st_mtime + 60)
        self.assertFalse((self.out / 'coords.env').exists())
        self.assertFalse((self.out / 'go-3').exists())

    def test_next_frame_and_replay_protection(self):
        def driver(_):
            self.assertTrue((self.out / 'go-3').exists())
            self.assertIn('WHEEL_N=6', (self.out / 'coords.env').read_text())
            self.log.write_text('READY-4 after step-3\n')
            (self.out / 'ready-4').touch()

        with patch.object(ui_step.time, 'sleep', driver):
            self.send()
        with self.assertRaises(ValueError):
            self.send()

    def test_wait_is_bounded_and_cannot_repeat(self):
        with patch.object(ui_step.time, 'monotonic', side_effect=[0, 16]):
            with self.assertRaisesRegex(ValueError, '15 с'):
                self.send()
        with self.assertRaisesRegex(ValueError, 'уже отправлен'):
            self.send()

    def test_out_of_bounds(self):
        with self.assertRaises(ValueError):
            ui_step.coords('click', [1440, 200], (1440, 900))
