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
ROUTE_BSL = REPO_ROOT / "edt/benchmark/src/CommonModules/БенчмаркМаршрутДиагностики/Module.bsl"
CATALOG_BSL = REPO_ROOT / "edt/benchmark/src/CommonModules/БенчмаркКаталогДиагностики/Module.bsl"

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


OLD_PER_TAB_FILTERS = [
    "ПолеМаршрутФильтрКомпонента",
    "ПолеСравнениеФильтрКомпонента",
    "ГруппаСравнениеФильтрКомпонентов",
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
            "system|Вся система|",
        ]
        positions = [self.pres_bsl.index(k) for k in keys]
        self.assertEqual(positions, sorted(positions))
        self.assertNotIn("storage|Диск|", self.pres_bsl)
        self.assertIn("server-1c|Сервер 1С|server-1c,storage|Сервер 1С", self.pres_bsl)
        self.assertIn("system|Вся система|app-operations,load-tests|Вся система", self.pres_bsl)
        self.assertIn("Или Норм = \"database\" Или Норм = \"system\" Тогда", self.pres_bsl)
        self.assertIn("Функция ЗаголовокКомпонентаФильтра(Знач КлючФильтра) Экспорт", self.pres_bsl)
        self.assertIn("Функция ЗвеноРезультатовПоКлючуКомпонента(Знач КлючФильтра) Экспорт", self.pres_bsl)
        self.assertIn("Функция УчастокСоответствуетФильтруКомпонента(", self.pres_bsl)
        self.assertIn("УчастокСоответствуетФильтруКомпонента(", self.form_bsl)

    def test_global_toolbar_hoisted_above_tabs_with_single_tumbler(self) -> None:
        root_names = [
            el.findtext("name")
            for el in self.root.findall("items")
            if el.find("name") is not None
        ]
        self.assertIn("ГруппаСтартШапка", root_names)
        self.assertIn("ВкладкиПульта", root_names)
        self.assertLess(root_names.index("ГруппаСтартШапка"), root_names.index("ВкладкиПульта"))

        toolbar = _find_by_name(self.root, "items", "ГруппаСтартШапка")
        self.assertIsNotNone(toolbar)
        tabs = _find_by_name(self.root, "items", "ВкладкиПульта")
        self.assertEqual(tabs.findtext("extInfo/pagesRepresentation"), "TabsOnTop")

        filter_group = _find_by_name(toolbar, "items", "ГруппаГлобальныйФильтрКомпонентов")
        self.assertIsNotNone(filter_group)
        self.assertEqual(filter_group.findtext("visible"), "true")
        group_children = [
            el.findtext("name")
            for el in filter_group.findall("items")
            if el.find("name") is not None
        ]
        self.assertEqual(group_children, ["ПодписьФильтраКомпонента", "ПолеФильтрКомпонента"])

        field = _find_by_name(filter_group, "items", "ПолеФильтрКомпонента")
        self.assertIsNotNone(field)
        self.assertEqual(field.findtext("type"), "RadioButtonField")
        self.assertEqual(field.findtext("extInfo/radioButtonsType"), "Tumbler")
        self.assertEqual(field.findtext("extInfo/columnsCount"), "6")
        self.assertEqual(field.findtext("extInfo/equalElementsWidth"), "false")
        self.assertEqual(field.findtext("dataPath/segments"), "АктивныйФильтрКомпонента")
        handlers = {
            h.findtext("event"): h.findtext("name")
            for h in field.findall("handlers")
        }
        self.assertEqual(handlers.get("OnChange"), "ПолеФильтрКомпонентаПриИзменении")

        old_right_panel = _find_by_name(self.root, "items", "ПанельКнопокСтартаСправа")
        self.assertIsNotNone(old_right_panel)
        self.assertEqual(old_right_panel.findtext("visible"), "false")

        for old_item in OLD_BUTTONS + OLD_PER_TAB_FILTERS:
            self.assertIsNone(_find_by_name(self.root, "items", old_item), f"Old item {old_item} still exists")

    def test_attribute_handler_and_choice_list_population(self) -> None:
        attr = _find_by_name(self.root, "attributes", "АктивныйФильтрКомпонента")
        self.assertIsNotNone(attr)
        for cmd in OLD_COMMANDS:
            self.assertIsNone(_find_by_name(self.root, "formCommands", cmd), f"Old command {cmd} still exists")
        self.assertIn("#Область ОбработчикиСобытийЭлементовШапкиФормы", self.form_bsl)
        self.assertIn("Процедура ПолеФильтрКомпонентаПриИзменении(Элемент)", self.form_bsl)
        self.assertIn("ПрименитьФильтрКомпонентаНаСервере(АктивныйФильтрКомпонента);", self.form_bsl)
        self.assertIn("ПрименитьОтборТаблицыРезультатовНаКлиенте();", self.form_bsl)
        self.assertIn("ОбновитьТаблицуСравненияСтартаНаКлиенте();", self.form_bsl)
        self.assertIn("Процедура ЗаполнитьПробыКомпонентаСтартаНаКлиенте(Знач КлючФильтра)", self.form_bsl)
        for legacy in (
            "АктивныйФильтрКомпонентаПриИзменении",
            "ПолеМаршрутФильтрКомпонента",
            "ПолеСравнениеФильтрКомпонента",
        ):
            self.assertNotIn(legacy, self.form_bsl)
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

    def test_route_builders_keep_component_scope_for_empty_results(self) -> None:
        for builder in ("ЗаполнитьМаршрутНаСервере", "ПостроитьДеревоКаталогаНаСервере"):
            with self.subTest(builder=builder):
                body = self.form_bsl.split(f"Процедура {builder}(", 1)[1].split(
                    "КонецПроцедуры", 1
                )[0]
                self.assertEqual(body.count("МаршрутДобавитьСтрокиУзлов("), 1)
                self.assertIn("УчастокАктивногоФильтраКомпонентаНаСервере()", body)
                self.assertIn("ПерваяСтрокаКомпонентаМаршрутаНаСервере()", body)

    def test_route_renders_measurement_reference_and_delta_in_separate_columns(self) -> None:
        tree = _find_by_name(self.root, "items", "ДеревоМаршрута")
        columns = {
            el.findtext("name"): el
            for el in tree.findall("items")
            if el.findtext("visible") == "true"
        }
        paths = {
            "МаршрутЗначениеФактаПоле": "МаршрутДерево.ЗамерИлиСтатус",
            "МаршрутЭталонПоле": "МаршрутДерево.ЭталонТекстом",
            "МаршрутКЭталонуПоле": "МаршрутДерево.КЭталонуТекстом",
        }
        for name, path in paths.items():
            with self.subTest(column=name):
                self.assertEqual(columns[name].findtext("dataPath/segments"), path)
        self.assertIn("МаршрутИдентификаторПрогона, ВыбранныйЭталонИД", self.form_bsl)

    def test_baseline_comparison_guards_and_avoids_duplicate_reads(self) -> None:
        start_bsl = START_BSL.read_text(encoding="utf-8-sig")
        self.assertIn("ИдПрогона = ИдЭталона Тогда", start_bsl)
        self.assertIn("КоличествоСтрокСКодом", start_bsl)
        for field in (
            "ВерсияМетодики",
            "ВерсияРеализации",
            "МасштабНагрузки",
            "МестоИсполнения",
        ):
            with self.subTest(field=field):
                self.assertIn(field, start_bsl)
        self.assertIn(
            "ОбновитьСравнениеМаршрутаСЭталономНаСервере(ДанныеМаршрута.ИзмеренияМаршрута)",
            self.form_bsl,
        )
        apply_body = self.form_bsl.split(
            "Процедура ПрименитьФильтрКомпонентаНаСервере(", 1
        )[1].split("КонецПроцедуры", 1)[0]
        self.assertIn("ЗаполнитьТаблицуСравненияЭталонаНаСервере(Ложь)", apply_body)

    def test_storage_section_renamed_to_disk_files(self) -> None:
        for module in (ROUTE_BSL, CATALOG_BSL):
            text = module.read_text(encoding="utf-8-sig")
            self.assertIn("storage|Диск (файлы)", text)
            self.assertNotIn("storage|Хранилище", text)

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
