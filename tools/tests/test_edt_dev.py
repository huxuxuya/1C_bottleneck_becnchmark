"""Integration tests with a deterministic 1cedtcli stand-in."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/validate-edt.sh"


class EdtDev(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="workspace with spaces ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for project in ("benchmark", "BenchmarkTests"):
            path = self.root / "edt" / project
            path.mkdir(parents=True)
            (path / "Module.bsl").write_text("v1")
        self.cli = self.root / "1cedtcli"
        self.cli.with_name("1cedt.ini").write_text("-vmargs\n")
        self.cli.write_text("""#!/usr/bin/env python3
from pathlib import Path
import shlex, sys, os
if '-version' in sys.argv:
    print('mock')
    sys.exit()
ws = Path(sys.argv[sys.argv.index('-data') + 1])
(ws / '.metadata').mkdir(exist_ok=True)
(ws / '.metadata/.log').write_text('diagnostics')
with open('calls', 'a') as out:
    out.write('x')
for line in Path(sys.argv[-1]).read_text().splitlines():
    cmd = shlex.split(line)
    if cmd[0] == 'validate':
        name = Path(cmd[-1]).name
        if os.getenv('OMIT') == name:
            continue
        Path(cmd[2]).write_text('date\\tseverity\\tcat\\t'+name+'\\tid\\tmod\\tline\\tmsg\\n')
sys.exit(int(os.getenv('FAIL', '0')))
""")
        self.cli.chmod(0o755)

    def invoke(self, mode="--main", ok=True, **extra):
        env = dict(PATH=os.environ["PATH"], WORKSPACE=str(self.root), EDT_CLI=str(self.cli), **extra)
        proc = subprocess.run(["bash", SCRIPT, mode], env=env, cwd=self.root,
                              text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode == 0, ok, proc.stdout + proc.stderr)
        return Path(proc.stdout.splitlines()[-1]) if ok else None

    def test_workspace_lifetime(self):
        report = self.invoke()
        self.assertFalse((report.parent / "ws").exists())
        self.assertEqual((report.parent / "eclipse.log").read_text(), "diagnostics")
        self.assertEqual(self.invoke(), report)
        kept = self.invoke(EDT_KEEP_WS="1", EDT_FRESH="1")
        self.assertTrue((kept.parent / "ws").is_dir())
        self.invoke("--both", ok=False, FAIL="1")
        self.assertEqual(len(list(self.root.glob("build/edt-dev/*/run-*/ws"))), 2)

    def test_scopes_and_cache(self):
        first = self.invoke()
        self.assertEqual(self.invoke(), first)
        (self.root / "edt/BenchmarkTests/Module.bsl").write_text("v2")
        self.assertEqual(self.invoke(), first)
        both = self.invoke("--both")
        self.assertEqual(len(both.read_text().splitlines()), 2)
        (self.root / "edt/benchmark/Module.bsl").write_text("v2")
        self.assertNotEqual(self.invoke(), first)
        self.assertNotEqual(self.invoke("--both"), both)
        self.assertEqual((self.root / "calls").read_text(), "xxxx")

    def test_damaged_and_forced(self):
        report = self.invoke()
        report.write_text("corrupt")
        new = self.invoke()
        self.assertNotEqual(new, report)
        self.assertNotEqual(self.invoke(EDT_FRESH="1"), new)
        self.invoke(EDT_VMARGS="-Xmx2g")
        self.assertEqual((self.root / "calls").read_text(), "xxxx")

    def test_missing_part_and_nonzero_never_cached(self):
        self.invoke("--both", ok=False, OMIT="BenchmarkTests")
        self.invoke("--both", ok=False, FAIL="1")
        self.invoke("--both")
        self.assertEqual((self.root / "calls").read_text(), "xxx")

    def test_ds_store_does_not_break_freshness_gate(self):
        # .DS_Store — метаданные macOS, не исходники: его изменение или появление
        # не должно менять хеш снимка и вынуждать повторный прогон.
        ds_store = self.root / "edt" / "benchmark" / ".DS_Store"
        ds_store.write_bytes(b"first")
        report = self.invoke()
        ds_store.write_bytes(b"second")
        self.assertEqual(self.invoke(), report)
        nested = self.root / "edt" / "benchmark" / "nested"
        nested.mkdir()
        (nested / ".DS_Store").write_bytes(b"nested")
        self.assertEqual(self.invoke(), report)

    def test_existing_full_workspace_is_preserved(self):
        ws = self.root / "shared"
        ws.mkdir()
        marker = ws / "unrelated"
        marker.write_text("preserve")
        self.invoke("", ok=False, EDT_WS=str(ws))
        self.assertEqual(marker.read_text(), "preserve")

    def test_full_keeps_attempting_library_and_both_projects(self):
        self.cli.write_text("""#!/usr/bin/env python3
from pathlib import Path
import sys
a = sys.argv[sys.argv.index('-command') + 1:]
with open('commands', 'a') as log:
    print(a[0], file=log)
if a[0] == 'library-create-from-cf':
    sys.exit(1)
if a[0] == 'validate':
    Path(a[2]).write_text(Path(a[-1]).name + '\\n')
""")
        (self.root / "lib.cfe").touch()
        result = self.root / "full.tsv"
        self.invoke("", VALIDATE_OUTPUT=str(result), YAXUNIT_CFE=str(self.root / "lib.cfe"))
        self.assertEqual(result.read_text().splitlines(), ["benchmark", "BenchmarkTests"])
        self.assertEqual((self.root / "commands").read_text().splitlines(),
                         ["import", "import", "library-create-from-cf", "validate", "validate"])
