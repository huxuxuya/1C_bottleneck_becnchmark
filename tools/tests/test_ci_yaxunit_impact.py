from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ci_yaxunit_impact as mod

ALL_MODS = [
    "Тест_Ядро_ТестовыйРасчет",
    "Тест_Проба042_ФайловыйВводВывод",
    "Тест_Проба062_УправляемаяБлокировкаПоКлючу",
    "Тест_ОбменJSON_КруговойПеренос",
    "Тест_Гость01_ПаспортСреды",
]
SMOKE_MODS = [
    "Тест_Ядро_ТестовыйРасчет",
    "Тест_Гость01_ПаспортСреды",
]


class TestCiYaxunitImpact(unittest.TestCase):
    def test_isolated_test_module_selects_affected(self):
        res = mod.select_affected(
            ["edt/BenchmarkTests/src/CommonModules/Тест_Проба042_ФайловыйВводВывод/Module.bsl"],
            ALL_MODS,
            SMOKE_MODS,
        )
        self.assertEqual(res["scope"], "affected")
        self.assertIn("Тест_Проба042_ФайловыйВводВывод", res["modules"])
        self.assertIn("Тест_Ядро_ТестовыйРасчет", res["modules"])
        self.assertNotIn("Тест_Проба062_УправляемаяБлокировкаПоКлючу", res["modules"])

    def test_isolated_probe_selects_matching_test(self):
        res = mod.select_affected(
            ["edt/benchmark/src/CommonModules/БенчмаркПроба062УправляемаяБлокировкаПоКлючу/Module.bsl"],
            ALL_MODS,
            SMOKE_MODS,
        )
        self.assertEqual(res["scope"], "affected")
        self.assertIn("Тест_Проба062_УправляемаяБлокировкаПоКлючу", res["modules"])
        self.assertNotIn("Тест_Проба042_ФайловыйВводВывод", res["modules"])

    def test_core_module_forces_all(self):
        res = mod.select_affected(
            ["edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"],
            ALL_MODS,
            SMOKE_MODS,
        )
        self.assertEqual(res["scope"], "all")
        self.assertEqual(res["modules"], ALL_MODS)

    def test_unknown_file_forces_all(self):
        res = mod.select_affected(
            ["edt/benchmark/src/CommonModules/НеизвестныйМодуль/Module.bsl"],
            ALL_MODS,
            SMOKE_MODS,
        )
        self.assertEqual(res["scope"], "all")


if __name__ == "__main__":
    unittest.main()
