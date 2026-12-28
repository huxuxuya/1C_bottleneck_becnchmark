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
SETUP_MODULE_NAME = "Тест_УтилитыНативнойКомпонентыКлиент"
TEST_REGISTRATION_RE = re.compile(r"Добавить(?:Серверный|Клиентский)Тест\(")
NATIVE_CONNECT_RE = re.compile(r"ОбеспечитьПодключениеНативнойПробы\(")
INSTALL_COMPONENT_RE = re.compile(r"УстановитьВнешнююКомпоненту\(")
RLS_ROLE_GUARD_RE = re.compile(
    r'РольДоступна\("ТестПраваДоступаОграниченноеЧтение"\)'
    r"|Метаданные\.Роли\.ТестПраваДоступаОграниченноеЧтение\b"
)


def _scan_modules():
    registered: set[str] = set()
    native_callers: set[str] = set()
    install_callers: set[str] = set()
    focused_rls: set[str] = set()
    for module_file in TEST_MODULES.glob("*/Module.bsl"):
        # macOS can return decomposed names after unpacking a Git archive.
        module_name = normalize("NFC", module_file.parent.name)
        source = module_file.read_text(encoding="utf-8")
        is_registered = bool(TEST_REGISTRATION_RE.search(source))
        if is_registered:
            registered.add(module_name)
        if INSTALL_COMPONENT_RE.search(source):
            install_callers.add(module_name)
        if is_registered and (
            NATIVE_CONNECT_RE.search(source) or INSTALL_COMPONENT_RE.search(source)
        ):
            native_callers.add(module_name)
        if is_registered and RLS_ROLE_GUARD_RE.search(source):
            focused_rls.add(module_name)
    return registered, native_callers, install_callers, focused_rls


class YAxUnitSafeFilterTests(unittest.TestCase):
    def test_default_filter_excludes_native_install_scenarios(self) -> None:
        config = json.loads(YAXUNIT_CONFIG.read_text(encoding="utf-8"))
        selected = {normalize("NFC", name) for name in config["filter"]["modules"]}

        registered, native_callers, install_callers, focused_rls = _scan_modules()

        self.assertTrue(native_callers)
        self.assertEqual(install_callers, {SETUP_MODULE_NAME})
        setup_source = (TEST_MODULES / SETUP_MODULE_NAME / "Module.bsl").read_text(encoding="utf-8")
        self.assertEqual(len(INSTALL_COMPONENT_RE.findall(setup_source)), 1)
        self.assertIn("ПроверитьПодключениеВнешнейКомпоненты", setup_source)

        for module_name in native_callers:
            source = (TEST_MODULES / module_name / "Module.bsl").read_text(encoding="utf-8")
            self.assertNotIn("УстановитьВнешнююКомпоненту(", source)

        self.assertTrue(selected.isdisjoint(native_callers))
        self.assertTrue(selected.isdisjoint(focused_rls))
        self.assertEqual(selected, registered - native_callers - focused_rls)

        self.assertIn("Тест_АдреснаяПараФиксации", selected)
        triage_test = (
            TEST_MODULES / "Тест_АдреснаяПараФиксации" / "Module.bsl"
        ).read_text(encoding="utf-8")
        self.assertIn(
            '.ДобавитьСерверныйТест("Тест_АдреснаяПараФиксации_СвязьИВалидация")',
            triage_test,
        )
        self.assertNotIn("ДобавитьКлиентскийТест(", triage_test)
        self.assertNotIn("УстановитьВнешнююКомпоненту(", triage_test)

    def test_default_test_minimum_matches_registered_safe_tests(self) -> None:
        config = json.loads(YAXUNIT_CONFIG.read_text(encoding="utf-8"))
        selected = config["filter"]["modules"]
        expected = sum(
            len(
                TEST_REGISTRATION_RE.findall(
                    (TEST_MODULES / module / "Module.bsl").read_text(encoding="utf-8")
                )
            )
            for module in selected
        )

        script = BUILD_SCRIPT.read_text(encoding="utf-8")
        match = re.search(r'"\$\{MIN_YAXUNIT_TESTS:-(\d+)\}"', script)
        self.assertIsNotNone(match, "MIN_YAXUNIT_TESTS default not found in build-and-test.sh")
        self.assertEqual(int(match.group(1)), expected)
        self.assertIn("Завершен тест", script)


if __name__ == "__main__":
    unittest.main()
