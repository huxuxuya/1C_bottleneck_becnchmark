"""Unit tests for tools/scripts/bump_version.py."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

SCRIPTS_DIR = pathlib.Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import bump_version  # noqa: E402


SAMPLE_MDO = """<?xml version="1.0" encoding="UTF-8"?>
<mdclass:Configuration xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass">
  <name>Бенчмарк</name>
  <version>0.0.13</version>
  <defaultLanguage>Language.Русский</defaultLanguage>
</mdclass:Configuration>
"""


class BumpVersionTests(unittest.TestCase):
    def _make_mdo(self, tmpdir: str, text: str = SAMPLE_MDO) -> pathlib.Path:
        path = pathlib.Path(tmpdir) / "Configuration.mdo"
        path.write_text(text, encoding="utf-8")
        return path

    def test_compute_next_version(self) -> None:
        self.assertEqual(bump_version.compute_next_version("0.0.13", "patch"), "0.0.14")
        self.assertEqual(bump_version.compute_next_version("0.0.13", "minor"), "0.1.0")
        self.assertEqual(bump_version.compute_next_version("0.0.13", "major"), "1.0.0")
        self.assertEqual(bump_version.compute_next_version("1.2.3", "minor"), "1.3.0")

    def test_compute_next_version_invalid(self) -> None:
        with self.assertRaises(ValueError):
            bump_version.compute_next_version("0.0", "patch")
        with self.assertRaises(ValueError):
            bump_version.compute_next_version("0.0.13-rc1", "patch")

    def test_detect_bump(self) -> None:
        self.assertEqual(bump_version.detect_bump("fix(ui): compact header"), "patch")
        self.assertEqual(bump_version.detect_bump("chore: update docs"), "patch")
        self.assertEqual(bump_version.detect_bump("feat: add release script"), "minor")
        self.assertEqual(bump_version.detect_bump("feat(ci)!: change artifact format"), "major")
        self.assertEqual(bump_version.detect_bump("refactor: cleanup\n\nBREAKING CHANGE: API moved"), "major")

    def test_detect_bump_from_messages_picks_highest(self) -> None:
        self.assertEqual(bump_version.detect_bump_from_messages([]), "patch")
        self.assertEqual(bump_version.detect_bump_from_messages(["fix: a", "chore: b"]), "patch")
        self.assertEqual(bump_version.detect_bump_from_messages(["fix: a", "feat: b", "refactor: c"]), "minor")
        self.assertEqual(bump_version.detect_bump_from_messages(["feat: a", "fix!: b"]), "major")
        self.assertEqual(
            bump_version.detect_bump_from_messages(["feat: a", "chore: b\n\nBREAKING CHANGE: yes"]),
            "major",
        )

    def test_count_merged_prs(self) -> None:
        subjects = [
            "feat(ui): add passport (#224)",
            "fix(ui): handle empty state (#225)",
            "feat(ui): align Tab 2 with v15 (#115) (#116)",
            "Merge pull request #230 from org/branch",
            "feat(ui): duplicate ref (#224)",
            "fix(load): direct push without pr",
            "chore(release): bump version to 0.21.3 [skip ci]",
            "docs: auto-update README screenshots from CI [skip ci]",
            "",
        ]
        self.assertEqual(bump_version.count_merged_prs(subjects), 4)

    def test_dry_run_does_not_modify_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mdo = self._make_mdo(tmp)
            rc = bump_version.main(["--mdo", str(mdo), "--bump", "patch"])
            self.assertEqual(rc, 0)
            self.assertEqual(bump_version.read_version(mdo), "0.0.13")

    def test_write_updates_only_version_tag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mdo = self._make_mdo(tmp)
            rc = bump_version.main(["--mdo", str(mdo), "--bump", "auto", "--message", "feat: new probe", "--write"])
            self.assertEqual(rc, 0)
            self.assertEqual(bump_version.read_version(mdo), "0.1.0")
            self.assertIn("<name>Бенчмарк</name>", mdo.read_text(encoding="utf-8"))

    def test_missing_version_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mdo = self._make_mdo(tmp, "<mdclass:Configuration></mdclass:Configuration>")
            rc = bump_version.main(["--mdo", str(mdo), "--get"])
            self.assertEqual(rc, 1)

    def test_json_output_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mdo = self._make_mdo(tmp)
            from io import StringIO
            from contextlib import redirect_stdout

            buf = StringIO()
            with redirect_stdout(buf):
                rc = bump_version.main(["--mdo", str(mdo), "--bump", "minor", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload, {"old": "0.0.13", "new": "0.1.0", "bump": "minor", "written": False})


if __name__ == "__main__":
    unittest.main()
