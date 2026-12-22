"""Keep the default batch YAxUnit profile free of Native API install dialogs."""

import json
from pathlib import Path
import re
import unittest
from unicodedata import normalize


ROOT = Path(__file__).resolve().parents[2]
TEST_MODULES = ROOT / "edt/BenchmarkTests/src/CommonModules"
YAXUNIT_CONFIG = ROOT / "tools/config/yaxunit.json"
BUILD_SCRIPT = ROOT / "tools/scripts/build-and-test.sh"


class YAxUnitSafeFilterTests(unittest.TestCase):
    def test_default_filter_excludes_native_install_scenarios(self) -> None:
        config = json.loads(YAXUNIT_CONFIG.read_text(encoding="utf-8"))
        selected = {normalize("NFC", name) for name in config["filter"]["modules"]}

        excluded = {normalize("NFC", path.name) for path in TEST_MODULES.glob("Тест_CPU_*")}
        excluded.add("Тест_ФормаЗапускБенчмарка_ОткрытиеИЗапускКлиент")
        focused_only = {
            "Тест_Проба083_RLS",
            "Тест_Проба083_ПодготовкаRLS",
            "Тест_Проба071072_НативнаяСетьКлиент",
            "Тест_НативныйAPI_СистемныеМетодыКлиент",
            "Тест_Проба010011_НативныйCPUКлиент",
            "Тест_Проба014015_НативнаяNUMAКлиент",
            "Тест_Проба018025_НативнаяПамятьКлиент",
            "Тест_Проба036046_НативноеХранилищеКлиент",
        }
        setup_module = TEST_MODULES / "ТестовыеУтилитыНативнойКомпонентыКлиент"
        self.assertTrue(excluded)
        self.assertTrue(selected.isdisjoint(excluded))
        self.assertIn("Тест_АдреснаяПараФиксации", selected)
        triage_test = (TEST_MODULES / "Тест_АдреснаяПараФиксации" / "Module.bsl").read_text(encoding="utf-8")
        self.assertIn('.ДобавитьСерверныйТест("Тест_АдреснаяПараФиксации_СвязьИВалидация")', triage_test)
        self.assertNotIn("ДобавитьКлиентскийТест(", triage_test)
        self.assertNotIn("УстановитьВнешнююКомпоненту(", triage_test)

        registered = set()
        install_callers = set()
        for module_file in TEST_MODULES.glob("*/Module.bsl"):
            # macOS can return decomposed names after unpacking a Git archive.
            module_name = normalize("NFC", module_file.parent.name)
            source = module_file.read_text(encoding="utf-8")
            if re.search(r"Добавить(?:Серверный|Клиентский)Тест\(", source):
                registered.add(module_name)
            if "УстановитьВнешнююКомпоненту(" in source:
                install_callers.add(module_name)
        self.assertEqual(install_callers, {setup_module.name})
        setup_source = (setup_module / "Module.bsl").read_text(encoding="utf-8")
        self.assertEqual(setup_source.count("УстановитьВнешнююКомпоненту("), 1)
        self.assertIn("ПроверитьПодключениеВнешнейКомпоненты", setup_source)
        for module_name in excluded:
            source = (TEST_MODULES / module_name / "Module.bsl").read_text(encoding="utf-8")
            self.assertIn(
                "ТестовыеУтилитыНативнойКомпонентыКлиент.ОбеспечитьПодключениеНативнойПробы();",
                source,
            )
            self.assertNotIn("УстановитьВнешнююКомпоненту(", source)
        self.assertTrue(selected.isdisjoint(focused_only))
        self.assertEqual(selected, registered - excluded - focused_only)

    def test_default_test_minimum_matches_registered_safe_tests(self) -> None:
        config = json.loads(YAXUNIT_CONFIG.read_text(encoding="utf-8"))
        selected = config["filter"]["modules"]
        expected = sum(
            len(re.findall(
                r"Добавить(?:Серверный|Клиентский)Тест\(",
                (TEST_MODULES / module / "Module.bsl").read_text(encoding="utf-8"),
            ))
            for module in selected
        )

        script = BUILD_SCRIPT.read_text(encoding="utf-8")
        self.assertEqual(expected, 203)
        self.assertIn(f'"${{MIN_YAXUNIT_TESTS:-{expected}}}"', script)
        self.assertIn("Завершен тест", script)


if __name__ == "__main__":
    unittest.main()
