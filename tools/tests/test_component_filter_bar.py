#!/usr/bin/env python3
"""Contract tests for the unified logical component filter bar (#200)."""

from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[2]
FORM_XML = REPO_ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
FORM_BSL = REPO_ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
PRES_BSL = REPO_ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаПредставлениеКлиентСервер/Module.bsl"
START_BSL = REPO_ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаСтартСервер/Module.bsl"

EXPECTED_ROUTE_BUTTONS = [
    "КнопкаФильтрВсе",
    "КнопкаФильтрКлиент",
    "КнопкаФильтрСеть",
    "КнопкаФильтрСервер1С",
    "КнопкаФильтрСУБД",
]
EXPECTED_COMPARE_BUTTONS = [
    "КнопкаСравнениеФильтрВсе",
    "КнопкаСравнениеФильтрКлиент",
    "КнопкаСравнениеФильтрСеть",
    "КнопкаСравнениеФильтрСервер1С",
    "КнопкаСравнениеФильтрСУБД",
]
EXPECTED_COMMANDS = [
    "ПрименитьФильтрВсе",
    "ПрименитьФильтрКлиент",
    "ПрименитьФильтрСеть",
    "ПрименитьФильтрСервер1С",
    "ПрименитьФильтрСУБД",
]


def _find_by_name(root: ET.Element, tag: str, name: str) -> ET.Element | None:
    for el in root.iter(tag):
        name_el = el.find("name")
        if name_el is not None and name_el.text == name:
            return el
    return None


class TestComponentFilterBar(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = ET.parse(FORM_XML).getroot()
        cls.form_bsl = FORM_BSL.read_text(encoding="utf-8-sig")
        cls.pres_bsl = PRES_BSL.read_text(encoding="utf-8-sig")

    def test_logical_order_in_presentation_module(self) -> None:
        keys = [
            "all|Все|",
            "client|Клиент|",
            "network|Сеть|",
            "server-1c|Сервер 1С|",
            "database|СУБД|",
        ]
        positions = [self.pres_bsl.index(k) for k in keys]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("storage|Диск|", self.pres_bsl)

    def test_route_and_compare_bars_have_buttons_in_logical_order(self) -> None:
        route_group = _find_by_name(self.root, "items", "ГруппаМаршрутФильтрСтрока")
        self.assertIsNotNone(route_group)
        route_vis = route_group.find("visible")
        self.assertIsNotNone(route_vis)
        self.assertEqual(route_vis.text, "true")
        route_buttons = [
            el.find("name").text
            for el in route_group.findall("items")
            if el.find("name") is not None and el.find("name").text.startswith("КнопкаФильтр")
        ]
        self.assertEqual(route_buttons, EXPECTED_ROUTE_BUTTONS)

        compare_group = _find_by_name(self.root, "items", "ГруппаСравнениеФильтрКомпонентов")
        self.assertIsNotNone(compare_group)
        compare_vis = compare_group.find("visible")
        self.assertIsNotNone(compare_vis)
        self.assertEqual(compare_vis.text, "true")
        compare_buttons = [
            el.find("name").text
            for el in compare_group.findall("items")
            if el.find("name") is not None
        ]
        self.assertEqual(compare_buttons, EXPECTED_COMPARE_BUTTONS)

    def test_commands_attribute_and_handlers_exist(self) -> None:
        attr = _find_by_name(self.root, "attributes", "АктивныйФильтрКомпонента")
        self.assertIsNotNone(attr)
        for cmd in EXPECTED_COMMANDS:
            cmd_el = _find_by_name(self.root, "formCommands", cmd)
            self.assertIsNotNone(cmd_el, f"Missing command {cmd}")
            self.assertIn(f"Процедура {cmd}(Команда)", self.form_bsl)

    def test_compare_dropdown_hidden_and_start_drilldown_wired(self) -> None:
        combo = _find_by_name(self.root, "items", "ПолеФильтрСлояСравнения")
        self.assertIsNotNone(combo)
        vis = combo.find("visible")
        self.assertIsNotNone(vis)
        self.assertEqual(vis.text, "false")

        tbl = _find_by_name(self.root, "items", "ТаблицаСтартСравнение")
        self.assertIsNotNone(tbl)
        handlers = {
            h.find("event").text: h.find("name").text
            for h in tbl.findall("handlers")
        }
        self.assertEqual(handlers.get("Selection"), "ТаблицаСтартСравнениеВыбор")
        self.assertIn("Процедура ТаблицаСтартСравнениеВыбор(", self.form_bsl)

        col = _find_by_name(self.root, "items", "СтартСравнениеКолонкаСлой")
        self.assertIsNotNone(col)
        width = int(col.find("extInfo/width").text)
        self.assertGreaterEqual(width, 26)

    def test_no_duplicate_ids_and_utf8_bom(self) -> None:
        for tag in ("items", "attributes", "formCommands"):
            ids = [el.find("id").text for el in self.root.iter(tag) if el.find("id") is not None]
            dups = [i for i in set(ids) if ids.count(i) > 1]
            self.assertEqual(dups, [], f"Duplicate {tag} ids: {dups}")

        for bsl in (FORM_BSL, PRES_BSL, START_BSL):
            raw = bsl.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"Missing UTF-8 BOM: {bsl}")


if __name__ == "__main__":
    unittest.main()
