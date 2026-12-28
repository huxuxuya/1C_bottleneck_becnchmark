"""Contract tests locking in plain-Russian metadata naming and jargon-free UI vocabulary."""

from pathlib import Path
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
BM_SRC = ROOT / "edt/benchmark/src"
FORM_XML = BM_SRC / "DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
FORM_BSL = FORM_XML.with_name("Module.bsl")


class VocabularyAndMetadataNamingTests(unittest.TestCase):
    def test_no_opaque_probe_or_bsl_or_runner_names_in_benchmark_metadata(self):
        cfg = ET.parse(BM_SRC / "Configuration/Configuration.mdo").getroot()
        names = [el.text.strip() for el in cfg if el.text and "." in el.text]

        forbidden_fragments = (
            "Проба0",
            "ДиагностикиBSL",
            "СкоростьBSL",
            "БенчмаркПробы",
            "БенчмаркРаннер",
            "РеестрПроб",
            "ДиспетчерПроб",
            "ФоновыеЗаданияПроб",
            "НативныеПробы",
            "БенчмаркCLI",
            "СлужебныеПробы",
            "ПопыткиПроб",
            "РезультатыФайловойПроб042",
        )
        offenders = [n for n in names if any(f in n for f in forbidden_fragments)]
        self.assertEqual(offenders, [], f"Legacy jargon metadata names found: {offenders}")

        required_clear_names = (
            "CommonModule.БенчмаркТестПроцессораКод1С",
            "CommonModule.БенчмаркТестДискаФайлы",
            "CommonModule.БенчмаркТестСетиВызовСервера",
            "CommonModule.БенчмаркТестСУБДБлокировкаПоКлючу",
            "CommonModule.БенчмаркТестСервераПроцессы",
            "CommonModule.БенчмаркТестКлиентаФормаКлиент",
            "CommonModule.БенчмаркТестПлатформыПраваДоступа",
            "CommonModule.БенчмаркТестыБазовые",
            "CommonModule.БенчмаркТестыПодсистем",
            "CommonModule.БенчмаркРеестрТестов",
            "CommonModule.БенчмаркДиспетчерТестов",
            "CommonModule.БенчмаркЗапуск",
            "Subsystem.СлужебныеТесты",
            "InformationRegister.ПопыткиТестов",
            "InformationRegister.РезультатыТестаДиска",
            "Catalog.ТестПраваДоступаДанные",
            "Document.ТестРасширенияДокумент",
            "EventSubscription.ТестРасширенияПодписка",
            "Role.ТестПраваДоступаАдминистратор",
            "Role.ТестПраваДоступаОграниченноеЧтение",
        )
        for req in required_clear_names:
            self.assertIn(req, names, f"Missing expected clean metadata object: {req}")

    def test_form_visible_titles_avoid_opaque_jargon(self):
        root = ET.parse(FORM_XML).getroot()
        visible_texts: list[tuple[str, str]] = []

        def walk(elem):
            if elem.tag in ("attributes",):
                return
            name = elem.findtext("name") or elem.tag
            if elem.findtext("visible") == "false":
                return
            for tag in ("title", "toolTip"):
                val = elem.findtext(f"{tag}/value")
                if val and val.strip():
                    visible_texts.append((name, val.strip()))
            for ch in elem:
                walk(ch)

        walk(root)

        forbidden_ui_phrases = (
            "гостевой модели",
            "после санитизации",
            "Проба 042",
            "пробой 059/060",
            "диагностики 028–090",
            "нативных замеров CPU",
            "нативный замер",
            "процессе rphost",
            "раннер честно завершится",
            "Сырые результаты",
            "Native API",
            "Индекс ЦП (BSL)",
        )
        hits = []
        for elem_name, txt in visible_texts:
            for bad in forbidden_ui_phrases:
                if bad in txt:
                    hits.append(f"{elem_name}: {bad!r} in {txt!r}")
        self.assertEqual(hits, [], "Opaque jargon remains in visible Form.form copy:\n" + "\n".join(hits))

    def test_profile_dropdown_labels_use_plain_russian(self):
        form_bsl = FORM_BSL.read_text(encoding="utf-8-sig")
        for expected in (
            '"Быстрая проверка (7 базовых тестов, ~15 с)"',
            '"Полная проверка (базовые + доп. тесты, ~1 мин)"',
            '"Проведение документов (2 сеанса, К/С, ~3 мин)"',
            '"Нагрузочный тест (1→2→4 сеанса, К/С)"',
        ):
            self.assertIn(expected, form_bsl)


if __name__ == "__main__":
    unittest.main()
