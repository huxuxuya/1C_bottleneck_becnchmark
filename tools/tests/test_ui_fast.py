"""Check the replay gate without opening an X display or touching 1C."""
from pathlib import Path
import subprocess
import tempfile
import unittest

LIB = Path(__file__).resolve().parents[1] / 'scripts/lib-ui-fast.sh'

MOCKS = r'''
set -eu
source "$1"
sleep() { :; }
timeout() { shift; "$@"; }
xdotool() {
    echo "$*" >>events
    case "$1" in
      mousemove) printf 'X=%s\nY=%s\n' "$2" "$3" ;;
      click) echo changed >screen ;;
      *) return 1 ;;
    esac
}
scrot() { cp screen "$2"; }
ui_plan plan out 1440 900
'''


class UIPlanTests(unittest.TestCase):
    def replay(self, plan, ok):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / 'out').mkdir()
            (d / 'plan').write_text(plan)
            for name, value in [('before.png', 'initial'), ('screen', 'initial'),
                                ('after.png', 'changed'), ('second.png', 'other'), ('events', '')]:
                (d / name).write_text(value + '\n')
            res = subprocess.run(['bash', '-c', MOCKS, 'bash', LIB], cwd=d,
                                 capture_output=True, timeout=5, text=True)
            self.assertEqual(res.returncode == 0, ok, res.stdout + res.stderr)
            return (d / 'events').read_text()

    def test_explicit_alternate_frame(self):
        for pair in ('before.png+second.png', 'second.png+before.png'):
            events = self.replay(f'click 20 30 {pair} after.png', True)
            self.assertEqual(events.count('click 1'), 1)
        for pair in ('second.png+second.png', 'before.png+after.png',
                     'before.png+missing.png', 'before.png+../x.png'):
            self.assertFalse(self.replay(f'click 20 30 {pair} after.png', False).strip())

    def test_move_and_repeat(self):
        events = self.replay("wheel 5 12 - after.png\n", True)
        self.assertIn("mousemove 720 450 getmouselocation --shell", events)
        self.assertNotIn("--sync", events)
        self.assertEqual(events.count('click --repeat 12'), 1)

    def test_click_needs_matching_reference(self):
        for before in ('-', 'after.png', 'missing.png'):
            events = self.replay(f'click 20 30 {before} after.png', False)
            self.assertFalse(events.strip())

    def test_click_and_postcondition(self):
        events = self.replay("click 20 30 before.png after.png", True)
        self.assertEqual(events.count("click 1"), 1)
        events = self.replay("wheel 5 1 - before.png\nclick 20 30 after.png before.png", False)
        self.assertNotIn("click 1", events)

    def test_unknown_action_does_not_execute(self):
        self.assertFalse(self.replay("exec 1 2 - -", False).strip())
