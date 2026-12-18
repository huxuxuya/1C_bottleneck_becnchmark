import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class LocalFileConnectionTests(unittest.TestCase):
    def test_all_local_client_entry_points_keep_the_required_trailing_slash(self) -> None:
        suffix = "\\\\" + '"'
        checks = {
            "tools/scripts/build-and-test.sh": 'CLIENT_CONN="/F${IB_DIR}',
            "tools/scripts/capture-ui-screenshots.sh": 'CLIENT_CONN="/F${IB_DIR}',
            "tools/scripts/run-rls083-test.sh": '"/F${IB_DIR}',
            "tools/scripts/run-local-workbench.sh": '"/F${INFOBASE_DIR}',
        }

        for relative_path, marker in checks.items():
            with self.subTest(script=relative_path):
                lines = (ROOT / relative_path).read_text(encoding="utf-8").splitlines()
                matching = [line for line in lines if marker in line]
                self.assertEqual(len(matching), 1)
                self.assertIn(
                    suffix,
                    matching[0],
                    f"{relative_path} must pass /F<path> with the final backslash: {matching[0]!r}",
                )

        config = json.loads((ROOT / "tools/config/autumn-properties.json").read_text(encoding="utf-8"))
        self.assertTrue(config["vrunner"]["ibconnection"].endswith("\\"))


if __name__ == "__main__":
    unittest.main()
