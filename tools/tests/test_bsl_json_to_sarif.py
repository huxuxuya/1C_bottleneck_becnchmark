from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import bsl_json_to_sarif as mod


class TestBslJsonToSarif(unittest.TestCase):
    def test_convert_maps_levels_paths_and_lines(self):
        sample = {
            "fileinfos": [
                {
                    "path": "C:/actions-runner/_work/repo/edt/benchmark/src/CommonModules/Mod/Module.bsl",
                    "diagnostics": [
                        {
                            "range": {"start": {"line": 9, "character": 0}, "end": {"line": 9, "character": 12}},
                            "severity": "Error",
                            "code": "ParseError",
                            "message": "Syntax error",
                        },
                        {
                            "range": {"start": {"line": 2, "character": 4}, "end": {"line": 2, "character": 10}},
                            "severity": "Warning",
                            "code": "EmptyCodeBlock",
                            "message": "Empty block",
                        },
                    ],
                }
            ]
        }
        sarif = mod.convert_bsl_json_to_sarif(sample)
        self.assertEqual(sarif["version"], "2.1.0")
        run = sarif["runs"][0]
        self.assertEqual(len(run["tool"]["driver"]["rules"]), 2)
        res = run["results"]
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["level"], "error")
        self.assertEqual(res[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"], "edt/benchmark/src/CommonModules/Mod/Module.bsl")
        self.assertEqual(res[0]["locations"][0]["physicalLocation"]["region"]["startLine"], 10)
        self.assertEqual(res[1]["level"], "warning")
        self.assertEqual(res[1]["locations"][0]["physicalLocation"]["region"]["startColumn"], 5)


if __name__ == "__main__":
    unittest.main()
