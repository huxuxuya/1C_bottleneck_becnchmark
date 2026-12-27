#!/usr/bin/env python3
"""Contract tests for the compact tree state filter (issue #208)."""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

from form_helpers import find_form_element


REPO_ROOT = Path(__file__).resolve().parents[2]
FORM_XML = REPO_ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
FORM_BSL = REPO_ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
PRES_BSL = REPO_ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаПредставлениеКлиентСервер/Module.bsl"


def _find_by_name(root: ET.Element, tag: str, name: str) -> ET.Element | None:
    for el in root.iter(tag):
        if el.findtext("name") == name:
            return el
    return None


def _procedure_body(module: str, kind: str, name: str) -> str:
    end_kw = "КонецФункции" if kind == "Функция" else "КонецПроцедуры"
    match = re.search(
        rf"(?is){kind}\s+{re.escape(name)}\s*\(.*?\n{end_kw}",
        module,
    )
    assert match is not None, f"не найден {kind} {name}"
    return match.group(0)


class TestTreeStateFilter(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = ET.parse(FORM_XML).getroot()
        cls.form_bsl = FORM_BSL.read_text(encoding="utf-8-sig")
        cls.pres_bsl = PRES_BSL.read_text(encoding="utf-8-sig")

    def test_state_filter_control_and_attribute(self) -> None:
        attr = _find_by_name(self.root, "attributes", "АктивныйОтборСостояния")
        self.assertIsNotNone(attr)
        self.assertEqual(attr.findtext("valueType/types"), "String")

        tree_group = _find_by_name(self.root, "items", "ГруппаМаршрутДерево")
        self.assertIsNotNone(tree_group)
        field = _find_by_name(tree_group, "items", "ПолеОтборСостояния")
        self.assertIsNotNone(field)
        self.assertEqual(field.findtext("type"), "RadioButtonField")
        self.assertEqual(field.findtext("extInfo/radioButtonsType"), "Tumbler")
        self.assertEqual(field.findtext("extInfo/columnsCount"), "4")
        self.assertEqual(field.findtext("extInfo/equalElementsWidth"), "false")
        self.assertEqual(field.findtext("dataPath/segments"), "АктивныйОтборСостояния")
        self.assertEqual(field.findtext("titleLocation"), "None")
        self.assertEqual(field.findtext("font/height"), "9.0")
        handlers = {h.findtext("event"): h.findtext("name") for h in field.findall("handlers")}
        self.assertEqual(handlers.get("OnChange"), "ПолеОтборСостоянияПриИзменении")

    def test_choices_order_and_empty_message(self) -> None:
        keys = [
            "all|Все",
            "deviations|Отклонения",
            "errors|Ошибки замера",
            "no-result|Без результата",
        ]
        positions = [self.pres_bsl.index(k) for k in keys]
        self.assertEqual(positions, sorted(positions))

        self.assertIn(
            "Функция ПолучитьПорядокОтбораСостояния() Экспорт",
            self.pres_bsl,
        )
        self.assertIn(
            "Функция НормализоватьКлючОтбораСостояния(Знач Ключ) Экспорт",
            self.pres_bsl,
        )
        self.assertIn(
            "Функция ТекстПустогоОтбораДерева(Знач КлючОтбора, Знач КлючКомпонента) Экспорт",
            self.pres_bsl,
        )
        for phrase in ("отклонений", "ошибок замера", "проверок без результата"):
            self.assertIn(phrase, self.pres_bsl)

    def test_combined_filter_shows_matching_leaves_and_parent_groups(self) -> None:
        for fn in (
            "Функция МаршрутУзелПодходитПоКомпоненту(",
            "Функция МаршрутУзелПодходитПоСостоянию(",
            "Функция МаршрутПоддеревоПодходитПодОтбор(",
        ):
            self.assertIn(fn, self.form_bsl)

        component_fn = _procedure_body(
            self.form_bsl, "Функция", "МаршрутУзелПодходитПоКомпоненту"
        )
        self.assertIn("УчастокНРег = НРег(УчастокТекст);", component_fn)
        self.assertIn("Если УчастокНРег = УчастокФильтра Тогда", component_fn)
        self.assertIn("КлючФильтраКомпонентаПоПодсистемеСтарта(", component_fn)

        state_fn = _procedure_body(
            self.form_bsl, "Функция", "МаршрутУзелПодходитПоСостоянию"
        )
        for status in (
            'КодСостояния = "Отклонение"',
            "БенчмаркЯдро.СтатусОшибка()",
            'КодСостояния = "Прервано"',
            'КодСостояния = "НеЗапускалось"',
            'КодСостояния = "Предложено"',
            "БенчмаркЯдро.СтатусНедоступно()",
            "ПометкаПустойВетки",
        ):
            self.assertIn(status, state_fn)

        build = _procedure_body(
            self.form_bsl, "Процедура", "МаршрутДобавитьСтрокиУзлов"
        )
        self.assertIn("МаршрутПоддеревоПодходитПодОтбор(", build)
        self.assertIn("УчастокФильтра", build)
        self.assertIn("ОтборСостояния", build)

    def test_empty_filter_message_label_in_tree_panel(self) -> None:
        tree_group = _find_by_name(self.root, "items", "ГруппаМаршрутДерево")
        self.assertIsNotNone(tree_group)
        label = _find_by_name(tree_group, "items", "ПолеМаршрутПустогоОтбора")
        self.assertIsNotNone(label)
        self.assertEqual(label.findtext("type"), "Label")
        self.assertEqual(label.findtext("visible"), "false")
        self.assertEqual(label.findtext("font/height"), "9.0")
        self.assertEqual(label.findtext("textColor/red"), "107")
        self.assertEqual(label.findtext("extInfo/horizontalAlign"), "Left")

        self.assertIn(
            "Процедура ОбновитьСтрокуПустогоОтбораНаСервере(Знач ВсегоУзловИсточника)",
            self.form_bsl,
        )
        self.assertIn("ТекстПустогоОтбораДерева(", self.form_bsl)
        self.assertGreaterEqual(
            self.form_bsl.count("ОбновитьСтрокуПустогоОтбораНаСервере(КартаДанных.Количество())"),
            2,
        )

    def test_toggling_state_filter_keeps_run_id_and_does_not_start_load(self) -> None:
        handler = _procedure_body(
            self.form_bsl, "Процедура", "ПолеОтборСостоянияПриИзменении"
        )
        self.assertIn("ПрименитьОтборСостоянияНаСервере(АктивныйОтборСостояния)", handler)

        server = _procedure_body(
            self.form_bsl, "Процедура", "ПрименитьОтборСостоянияНаСервере"
        )
        self.assertIn("НормализоватьКлючОтбораСостояния", server)
        self.assertIn("ОбновитьГостевойБлокНаСервере()", server)
        self.assertIn("ПостроитьДеревоКаталогаНаСервере(", server)
        self.assertNotRegex(server, r"ИдентификаторПрогона\s*=")
        for load_marker in ("ВыполнитьПрогон", "ЗапуститьПрогон", "СоздатьЗадание"):
            self.assertNotIn(load_marker, handler)
            self.assertNotIn(load_marker, server)

    def test_component_filter_and_state_filter_are_reapplied_together(self) -> None:
        apply_component = _procedure_body(
            self.form_bsl, "Процедура", "ПрименитьФильтрКомпонентаНаСервере"
        )
        self.assertIn("ОтборСостоянияДляДереваНаСервере", self.form_bsl)
        self.assertIn("Истина", apply_component)

        for build_name in ("ПостроитьДеревоКаталогаНаСервере", "ЗаполнитьМаршрутНаСервере"):
            build = _procedure_body(self.form_bsl, "Процедура", build_name)
            self.assertIn("ОтборСостоянияДляДереваНаСервере()", build)
            self.assertIn("ОбновитьСтрокуПустогоОтбораНаСервере(КартаДанных.Количество())", build)

    def test_utf8_bom_preserved(self) -> None:
        for path in (FORM_BSL, PRES_BSL):
            self.assertTrue(
                path.read_bytes().startswith(b"\xef\xbb\xbf"),
                f"Missing UTF-8 BOM: {path}",
            )


if __name__ == "__main__":
    unittest.main()
