"""Freshness checks with an intentionally delayed interactive CLI."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]


class WarmTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='warm test ')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        project = self.root / 'edt/benchmark'
        project.mkdir(parents=True)
        self.module = project / 'Module.bsl'
        self.module.write_text('initial')
        self.form = project / 'Form.form'
        self.form.write_text('initial')
        cli = self.root / '1cedtcli'
        cli.with_name('1cedt.ini').write_text('-vmargs\n')
        cli.write_text(r'''#!/usr/bin/env python3
from pathlib import Path
import sys, shlex
last = ''
while True:
    print('1C:EDT> ', end='', flush=True)
    line = sys.stdin.readline()
    if not line or line.strip() == 'exit --yes':
        break
    cmd = shlex.split(line)
    module = Path(cmd[-1]) / 'Module.bsl'
    content = module.read_text()
    report = 'date\tseverity\tcat\tbenchmark\tid\tmodule\tline\t' + content.replace('\n', ' ') + '\n'
    Path(cmd[2]).write_text(last or report)
    last = report
''')
        cli.chmod(0o755)
        self.env = dict(os.environ, WORKSPACE=str(self.root), EDT_CLI=str(cli))
        self.base = self.root / 'build/edt-warm'

    def client(self, target='edt-warm'):
        return subprocess.run(['make', target], cwd=ROOT, env=self.env, text=True,
                              capture_output=True, timeout=30)

    def serve(self):
        proc = subprocess.Popen(['bash', 'tools/scripts/validate-edt.sh', '--watch'],
                                cwd=ROOT, env=self.env, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        def finish():
            if proc.poll() is None:
                self.client('edt-warm-stop')
                proc.wait(timeout=10)
        self.addCleanup(finish)
        for _ in range(120):
            if (self.base / 'current.json').exists():
                return proc
            time.sleep(.05)
        self.fail('server did not start')

    def test_roundtrip(self):
        server = self.serve()
        first = self.client()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.module.write_text('edited')
        check = self.client()
        self.assertEqual(check.returncode, 0, check.stderr)
        path = Path(check.stdout.strip().splitlines()[-1])
        self.assertIn('edited', path.read_text())
        self.assertNotIn('WarmEDT', path.read_text())
        self.assertEqual(self.module.read_text(), 'edited')
        self.assertEqual(self.client('edt-warm-stop').returncode, 0)
        self.assertEqual(server.wait(timeout=10), 0)
        self.assertFalse((path.parent / 'ws').exists())
        self.assertNotEqual(self.client().returncode, 0)

    def test_reject_metadata_change(self):
        server = self.serve()
        self.assertEqual(self.client().returncode, 0)
        self.form.write_text('edited')
        self.assertNotEqual(self.client().returncode, 0)
        self.assertNotEqual(server.wait(timeout=10), 0)
