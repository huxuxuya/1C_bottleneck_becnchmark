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

OLD_BUTTONS = [
    "КнопкаФильтрВсе",
    "КнопкаФильтрКлиент",
    "КнопкаФильтрСеть",
    "КнопкаФильтрСервер1С",
    "КнопкаФильтрСУБД",
    "КнопкаСравнениеФильтрВсе",
    "КнопкаСравнениеФильтрКлиент",
    "КнопкаСравнениеФильтрСеть",
    "КнопкаСравнениеФильтрСервер1С",
    "КнопкаСравнениеФильтрСУБД",
]
OLD_COMMANDS = [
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

    def test_route_and_compare_use_radio_buttons_in_place(self) -> None:
        route_group = _find_by_name(self.root, "items", "ГруппаМаршрутДерево")
        self.assertIsNotNone(route_group)
        route_children = [
            el.find("name").text
            for el in route_group.findall("items")
            if el.find("name") is not None
        ]
        self.assertIn("ПолеМаршрутФильтрКомпонента", route_children)
        self.assertIn("ДеревоМаршрута", route_children)
        self.assertLess(
            route_children.index("ПолеМаршрутФильтрКомпонента"),
            route_children.index("ДеревоМаршрута"),
        )

        compare_group = _find_by_name(self.root, "items", "ГруппаСравнениеФильтрКомпонентов")
        self.assertIsNotNone(compare_group)
        self.assertEqual(compare_group.findtext("visible"), "true")
        compare_children = [
            el.find("name").text
            for el in compare_group.findall("items")
            if el.find("name") is not None
        ]
        self.assertEqual(compare_children, ["ПолеСравнениеФильтрКомпонента"])

        expected_handlers = {
            "ПолеМаршрутФильтрКомпонента": "ПолеМаршрутФильтрКомпонентаПриИзменении",
            "ПолеСравнениеФильтрКомпонента": "ПолеСравнениеФильтрКомпонентаПриИзменении",
        }
        for field_name, expected_handler in expected_handlers.items():
            field = _find_by_name(self.root, "items", field_name)
            self.assertIsNotNone(field, f"Missing {field_name}")
            self.assertEqual(field.findtext("type"), "RadioButtonField")
            self.assertEqual(field.findtext("extInfo/radioButtonsType"), "Tumbler")
            self.assertEqual(field.findtext("extInfo/columnsCount"), "5")
            self.assertEqual(field.findtext("dataPath/segments"), "АктивныйФильтрКомпонента")
            handlers = {
                h.findtext("event"): h.findtext("name")
                for h in field.findall("handlers")
            }
            self.assertEqual(handlers.get("OnChange"), expected_handler)

        for old_btn in OLD_BUTTONS:
            self.assertIsNone(_find_by_name(self.root, "items", old_btn), f"Old button {old_btn} still exists")

    def test_attribute_handler_and_choice_list_population(self) -> None:
        attr = _find_by_name(self.root, "attributes", "АктивныйФильтрКомпонента")
        self.assertIsNotNone(attr)
        for cmd in OLD_COMMANDS:
            self.assertIsNone(_find_by_name(self.root, "formCommands", cmd), f"Old command {cmd} still exists")
        self.assertIn("#Область ОбработчикиСобытийЭлементовШапкиФормы", self.form_bsl)
        self.assertIn("Процедура ПолеМаршрутФильтрКомпонентаПриИзменении(Элемент)", self.form_bsl)
        self.assertIn("Процедура ПолеСравнениеФильтрКомпонентаПриИзменении(Элемент)", self.form_bsl)
        self.assertNotIn("АктивныйФильтрКомпонентаПриИзменении", self.form_bsl)
        self.assertIn("ЗаполнитьСпискиФильтраКомпонентовНаСервере()", self.form_bsl)
        self.assertIn("ПолучитьПорядокКомпонентовФильтра()", self.form_bsl)
        self.assertIn(".СписокВыбора.Добавить(ЭлементФильтра.Ключ, ЭлементФильтра.Заголовок)", self.form_bsl)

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
