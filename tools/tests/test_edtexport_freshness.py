"""Exercise freshness checks for independently exported EDT configuration projects."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
CHECKER = ROOT / "tools/scripts/check-edt-export-freshness.sh"
EXPORTER = ROOT / "tools/scripts/export-edt-to-xml.sh"


class EdtExportFreshnessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cf_source = self.root / "edt/benchmark/src/main.bsl"
        self.cfe_source = self.root / "edt/BenchmarkTests/src/test.bsl"
        self.cf_export = self.root / "build/xml/cf/Configuration.xml"
        self.cfe_export = self.root / "build/xml/cfe/BenchmarkTests/Configuration.xml"
        self.export_stamp = self.root / "build/xml/.edt-export-complete"
        for path in (self.cf_source, self.cfe_source, self.cf_export, self.cfe_export, self.export_stamp):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture\n", encoding="utf-8")
        for directory in (
            self.root / "edt/benchmark/src",
            self.root / "edt/BenchmarkTests/src",
        ):
            os.utime(directory, (50, 50))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def set_mtime(self, path: Path, stamp: int) -> None:
        os.utime(path, (stamp, stamp))

    def run_checker(self) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.update(WORKSPACE=str(self.root), XML_DIR=str(self.root / "build/xml"))
        return subprocess.run(
            ["bash", str(CHECKER)],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_sequential_cf_then_cfe_exports_do_not_false_fail(self) -> None:
        self.set_mtime(self.cf_source, 100)
        self.set_mtime(self.cf_export, 200)
        self.set_mtime(self.cfe_source, 300)
        self.set_mtime(self.cfe_export, 400)
        self.set_mtime(self.export_stamp, 500)

        result = self.run_checker()

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_new_main_source_requires_fresh_cf_export(self) -> None:
        self.set_mtime(self.cf_source, 600)
        self.set_mtime(self.cf_export, 200)
        self.set_mtime(self.cfe_source, 100)
        self.set_mtime(self.cfe_export, 400)
        self.set_mtime(self.export_stamp, 500)

        result = self.run_checker()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Обновите cf:", result.stderr)

    def test_new_test_source_requires_fresh_extension_export(self) -> None:
        self.set_mtime(self.cf_source, 100)
        self.set_mtime(self.cf_export, 400)
        self.set_mtime(self.cfe_source, 600)
        self.set_mtime(self.cfe_export, 200)
        self.set_mtime(self.export_stamp, 500)

        result = self.run_checker()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Обновите cfe/BenchmarkTests:", result.stderr)


class EdtExportCompletionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "edt/benchmark/src").mkdir(parents=True)
        (self.root / "edt/BenchmarkTests/src").mkdir(parents=True)
        self.cli_dir = self.root / "tools"
        self.cli_dir.mkdir()
        self.cli = self.cli_dir / "1cedtcli"
        self.cli_args = self.root / "build/cli-args.txt"
        self.cli.write_text(
            """#!/bin/sh
printf '%s\\n' "$@" > "${CLI_ARGS_LOG}"
target=
project=
while [ "$#" -gt 0 ]; do
  case "$1" in
    --project) project="$2"; shift 2 ;;
    --configuration-files) target="$2"; shift 2 ;;
    *) shift ;;
  esac
done
case "$project" in
  */edt/benchmark) [ "${SKIP_CF_CONFIG:-0}" = 1 ] && exit 0 ;;
  */edt/BenchmarkTests)
    if [ "${MUTATE_CF_SOURCE_ON_CFE_EXPORT:-0}" = 1 ]; then
      printf 'changed during export\n' >> "${WORKSPACE}/edt/benchmark/src/main.bsl"
    fi
    ;;
esac
mkdir -p "$target"
if [ "${INVALID_CONFIG:-0}" = 1 ]; then
  printf 'not xml\\n' > "$target/Configuration.xml"
else
  printf '<MetaDataObject><Configuration uuid="fixture"/></MetaDataObject>\\n' > "$target/Configuration.xml"
fi
""",
            encoding="utf-8",
        )
        self.cli.chmod(0o755)
        (self.cli_dir / "1cedt.ini").write_text(
            "-startup\nfixture\n-vmargs\n-Xmx1g\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_exporter(self, *args: str, **overrides: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.update(
            WORKSPACE=str(self.root),
            EDT_CLI=str(self.cli),
            EDT_WS=str(self.root / "build/edt-workspace"),
            XML_OUT=str(self.root / "build/xml"),
            CLI_ARGS_LOG=str(self.cli_args),
        )
        env.update(overrides)
        return subprocess.run(
            ["bash", str(EXPORTER), *args],
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_ui_export_is_private_and_never_certifies_both_projects(self):
        result = self.run_exporter("--ui-cf")
        self.assertEqual(result.returncode, 0, result.stderr)
        run, = (self.root / "build").glob("ui-cf.*")
        self.assertTrue((run / "xml/.ui-cf-complete").is_file())
        self.assertTrue((run / "xml/cf/Configuration.xml").is_file())
        self.assertFalse((run / "xml/cfe").exists())
        self.assertFalse((run / "xml/.edt-export-complete").exists())
        self.assertFalse((self.root / "build/xml").exists())

    def test_ui_export_rejects_bad_xml(self):
        result = self.run_exporter("--ui-cf", INVALID_CONFIG="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(list((self.root / "build").glob("ui-cf.*/xml/.ui-cf-complete")))

    def test_export_success_requires_both_configuration_files(self) -> None:
        result = self.run_exporter()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / "build/xml/cf/Configuration.xml").is_file())
        self.assertTrue((self.root / "build/xml/cfe/BenchmarkTests/Configuration.xml").is_file())
        self.assertTrue((self.root / "build/xml/.edt-export-complete").is_file())

    def test_explicit_server_java_is_written_before_vmargs(self) -> None:
        java = self.root / "bin/java"
        java.parent.mkdir(parents=True)
        java.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        java.chmod(0o755)

        result = self.run_exporter(EDT_JAVA_BIN=str(java))

        self.assertEqual(result.returncode, 0, result.stderr)
        args = self.cli_args.read_text(encoding="utf-8").splitlines()
        ini_path = Path(args[args.index("-ini-file") + 1])
        ini = ini_path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(ini[ini.index("-vm") + 1], str(java))
        self.assertEqual(ini[ini.index("-configuration") + 1],
                         str(self.root / "build/edt-workspace/.configuration"))
        self.assertLess(ini.index("-vm"), ini.index("-vmargs"))

    def test_zero_exit_without_main_configuration_fails_and_does_not_stamp(self) -> None:
        result = self.run_exporter(SKIP_CF_CONFIG="1")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("не создал непустой", result.stderr)
        self.assertFalse((self.root / "build/xml/.edt-export-complete").exists())

    def test_non_xml_configuration_fails_validation(self) -> None:
        result = self.run_exporter(INVALID_CONFIG="1")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("создал некорректный Configuration.xml", result.stderr)
        self.assertFalse((self.root / "build/xml/.edt-export-complete").exists())

    def test_source_change_during_export_fails_without_freshness_stamp(self) -> None:
        result = self.run_exporter(MUTATE_CF_SOURCE_ON_CFE_EXPORT="1")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("изменились во время экспорта", result.stderr)
        self.assertFalse((self.root / "build/xml/.edt-export-complete").exists())


if __name__ == "__main__":
    unittest.main()
