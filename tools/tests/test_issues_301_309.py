"""Regression tests for GitHub issues #301-#309."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
BM_ROOT = ROOT / "edt/benchmark/src"

BG_MODULE = BM_ROOT / "CommonModules/БенчмаркЗапускФоновыеЗадания/Module.bsl"
LAUNCH_MODULE = BM_ROOT / "CommonModules/БенчмаркЗапуск/Module.bsl"
STORAGE_MODULE = BM_ROOT / "CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"
PRES_MODULE = BM_ROOT / "CommonModules/БенчмаркФормаПредставлениеКлиентСервер/Module.bsl"
FORM_MODULE = BM_ROOT / "DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
FORM_XML = BM_ROOT / "DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
SCREENSHOT_SCRIPT = ROOT / "tools/scripts/update-readme-screenshots.py"
README_MD = ROOT / "README.md"


class TestIssues301To309(unittest.TestCase):
    def test_bsl_files_preserve_utf8_bom(self) -> None:
        for path in (BG_MODULE, LAUNCH_MODULE, STORAGE_MODULE, PRES_MODULE, FORM_MODULE):
            raw = path.read_bytes()
            self.assertTrue(
                raw.startswith(b"\xef\xbb\xbf"),
                f"{path.relative_to(ROOT)} must preserve UTF-8 BOM",
            )

    def test_form_xml_well_formed_and_ids_unique(self) -> None:
        root = ET.parse(FORM_XML).getroot()

        def direct_id(node: ET.Element) -> str | None:
            for child in node:
                if child.tag.endswith("}id") or child.tag == "id":
                    if child.text and child.text.strip().isdigit():
                        return child.text.strip()
            return None

        # 1. All UI item/sub-element IDs inside <items> and <autoCommandBar> share one item ID namespace
        item_ids: list[str] = []
        for top_tag in ("items", "autoCommandBar"):
            for branch in root:
                if branch.tag == top_tag or branch.tag.endswith(f"}}{top_tag}"):
                    for el in branch.iter():
                        if el.tag.endswith("}id") or el.tag == "id":
                            if el.text and el.text.strip().isdigit():
                                item_ids.append(el.text.strip())
        item_dups = {k: v for k, v in Counter(item_ids).items() if v > 1}
        self.assertEqual(item_dups, {}, f"Duplicate item <id> values in Form.form: {item_dups}")

        # 2. Top-level <attributes> IDs + per-attribute <columns> IDs
        attr_ids: list[str] = []
        for attr in root:
            if attr.tag == "attributes" or attr.tag.endswith("}attributes"):
                aid = direct_id(attr)
                if aid is not None:
                    attr_ids.append(aid)
                col_ids = [
                    cid
                    for col in attr
                    if col.tag == "columns" or col.tag.endswith("}columns")
                    for cid in [direct_id(col)]
                    if cid is not None
                ]
                col_dups = {k: v for k, v in Counter(col_ids).items() if v > 1}
                self.assertEqual(col_dups, {}, f"Duplicate column <id> values in attribute: {col_dups}")
        attr_dups = {k: v for k, v in Counter(attr_ids).items() if v > 1}
        self.assertEqual(attr_dups, {}, f"Duplicate attribute <id> values in Form.form: {attr_dups}")

        # 3. <formCommands> IDs
        cmd_ids = [
            cid
            for cmd in root
            if cmd.tag == "formCommands" or cmd.tag.endswith("}formCommands")
            for cid in [direct_id(cmd)]
            if cid is not None
        ]
        cmd_dups = {k: v for k, v in Counter(cmd_ids).items() if v > 1}
        self.assertEqual(cmd_dups, {}, f"Duplicate formCommand <id> values in Form.form: {cmd_dups}")

    def test_issue_301_cold_start_excludes_builtin_references_and_shows_provenance(self) -> None:
        bg_src = BG_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("ИсключатьВстроенныеЭталоны = Истина", bg_src)
        self.assertIn("БенчмаркЭталоны.СписокЭталонов()", bg_src)
        self.assertIn("НЕ РезультатыПрогонов.ИдентификаторПрогона В (&ИДВстроенныхЭталонов)", bg_src)
        self.assertIn("Прогон.ПометкаУдаления = ЛОЖЬ", bg_src)

        launch_src = LAUNCH_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("ИсключатьВстроенныеЭталоны = Истина", launch_src)

        storage_src = STORAGE_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("Функция СведенияПрогонаДляРазбора(", storage_src)
        self.assertIn("Встроенный эталон:", storage_src)

        form_xml = FORM_XML.read_text(encoding="utf-8")
        self.assertRegex(
            form_xml,
            r"<name>ПолеНижняяСтрокаСостояния</name>[\s\S]{0,400}<visible>true</visible>",
        )

    def test_issue_302_compact_measurement_table_and_working_details_action(self) -> None:
        form_xml = FORM_XML.read_text(encoding="utf-8")
        self.assertRegex(
            form_xml,
            r"<name>ТаблицаЗамеровУзла</name>[\s\S]{0,1200}<verticalStretch>true</verticalStretch>",
        )
        self.assertRegex(
            form_xml,
            r"<name>ТаблицаЗамеровУзла</name>[\s\S]{0,1600}<heightInTableRows>7</heightInTableRows>",
        )

        form_src = FORM_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("Функция ФорматироватьКомпактныйПоказательЗамера(", form_src)
        self.assertIn("ФактТекст = ФорматироватьКомпактныйПоказательЗамера(", form_src)
        self.assertIn("ЭталонТекст = ФорматироватьКомпактныйПоказательЗамера(", form_src)
        m = re.search(
            r"Процедура ОткрытьГостевыеДетали\(Команда\)[\s\S]*?КонецПроцедуры",
            form_src,
        )
        self.assertIsNotNone(m)
        self.assertIn("Элементы.ПолеМаршрутДетали.Видимость = Истина;", m.group(0))
        self.assertIn("ТекущийЭлемент = Элементы.ТаблицаЗамеровУзла;", m.group(0))

    def test_issue_303_history_selection_opens_run_in_diagnosis_and_has_action_bar(self) -> None:
        form_xml = FORM_XML.read_text(encoding="utf-8")
        for element_name in (
            "ГруппаДействияИсторииСтарта",
            "КнопкаИсторияОткрытьРазбор",
            "КнопкаИсторияСделатьЭталоном",
            "КнопкаИсторияЗаметка",
            "КнопкаИсторияУдалить",
            "ОткрытьВыбранныйПрогонВРазборе",
        ):
            self.assertIn(f"<name>{element_name}</name>", form_xml)

        form_src = FORM_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("Процедура ОткрытьВыбранныйПрогонВРазборе(Команда)", form_src)
        self.assertIn("СинхронизироватьПрогонДиагнозаСВыбраннымНаСтартеНаКлиенте(", form_src)
        self.assertIn("ОткрытьПрогонВДиагнозеНаСервере(", form_src)

    def test_issue_304_history_delta_not_cross_host_or_for_builtin_and_columns_widened(self) -> None:
        storage_src = STORAGE_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("ИзвлечьХостИзСнимкаОкружения(", storage_src)
        self.assertIn("ХостПрогона", storage_src)
        self.assertIn("Если ЭтоВстроенныйЭталонПоИД(ИдПрогона) Тогда", storage_src)
        self.assertIn('ЗапПред.Свойство("ХостПрогона", ХостПред)', storage_src)

        root = ET.parse(FORM_XML).getroot()
        for col_name, min_width in (
            ("СтартИсторияКолонкаПрофиль", 11),
            ("СтартИсторияКолонкаИзменение", 22),
        ):
            col = next((el for el in root.iter() if el.findtext("name") == col_name), None)
            self.assertIsNotNone(col, f"{col_name} missing from Form.form")
            width = int(col.findtext(".//width") or "0")
            self.assertGreaterEqual(width, min_width, f"{col_name} width too narrow: {width}")

    def test_issue_305_overall_verdict_banner_visible_above_tree(self) -> None:
        form_xml = FORM_XML.read_text(encoding="utf-8")
        self.assertIn("<name>ПолеРазборСводкаПрогона</name>", form_xml)
        self.assertRegex(
            form_xml,
            r"<name>ПолеРазборСводкаПрогона</name>[\s\S]{0,400}<visible>true</visible>",
        )
        form_src = FORM_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("Процедура ОбновитьШапкуСводкиРазбораНаСервере(", form_src)
        self.assertIn("Элементы.ПолеРазборСводкаПрогона.Заголовок =", form_src)

    def test_issue_306_file_ib_node_copy_avoids_rphost_and_separate_1c_server(self) -> None:
        pres_src = PRES_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("Знач ЭтоФайловаяИБ = Ложь", pres_src)
        self.assertIn("Углубить CPU: локальный замер", pres_src)
        self.assertIn("В файловой ИБ клиент и база работают в одном процессе", pres_src)

        form_xml = FORM_XML.read_text(encoding="utf-8")
        self.assertIn("<name>ТекущийРежимФайловый</name>", form_xml)

        form_src = FORM_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("ТекущийРежимФайловый = ЭтоФайловаяИБ;", form_src)
        self.assertIn("Если ТекущийРежимФайловый = Истина Тогда", form_src)

    def test_issue_307_filter_labels_distinguish_component_and_status(self) -> None:
        form_xml = FORM_XML.read_text(encoding="utf-8")
        self.assertRegex(
            form_xml,
            r"<name>ПодписьФильтраКомпонента</name>[\s\S]{0,500}<value>Участок:</value>",
        )
        self.assertIn("<name>ПодписьОтбораСостояния</name>", form_xml)
        self.assertRegex(
            form_xml,
            r"<name>ПодписьОтбораСостояния</name>[\s\S]{0,500}<value>Статус:</value>",
        )

    def test_issue_308_preflight_cleanup_note_and_extra_tests_menu(self) -> None:
        pres_src = PRES_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("очищаются автоматически", pres_src)

        root = ET.parse(FORM_XML).getroot()
        menu = next(
            (el for el in root.iter() if el.findtext("name") == "МенюДопТесты"),
            None,
        )
        self.assertIsNotNone(menu, "МенюДопТесты popup group missing from Form.form")
        title_val = next(
            (v.text for t in menu.findall("title") for v in t.findall("value")),
            None,
        )
        self.assertEqual(title_val, "Доп. тесты")

    def test_issue_309_readme_and_screenshot_script_match_two_tab_ui(self) -> None:
        script_src = SCREENSHOT_SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("ui-files-native.png", script_src)
        self.assertNotIn("Сравнение и эталоны", script_src)
        self.assertIn("form-1440x900-measurements.png", script_src)

        readme_src = README_MD.read_text(encoding="utf-8")
        self.assertNotIn("ui-files-native.png", readme_src)
        self.assertNotIn("ui-details.png", readme_src)


if __name__ == "__main__":
    unittest.main()
