"""Check the Start page's command wiring without starting a 1C session."""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


FORM_DIR = (Path(__file__).resolve().parents[2] /
            "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма")


class BenchmarkStartForm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.form = ET.parse(FORM_DIR / "Form.form").getroot()
        cls.module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")

    def test_start_actions_reach_form_handlers(self):
        start = next(item for item in self.form.iter("items")
                     if item.findtext("name") == "СтраницаСтарт")
        commands = {item.findtext("name"): item.findtext("action/handler/name")
                    for item in self.form.findall("formCommands")}
        expected = {
            "КнопкаСтартЗапустить": "ВыполнитьПрогон",
            "КнопкаСтартОстановить": "ОстановитьПрогон",
            "КнопкаСтартДиагноз": "ОткрытьИсториюПрогонов",
            "КнопкаСтартКЭталонам": "ОткрытьСравнениеИЭталоны",
        }
        for button, command in expected.items():
            with self.subTest(button=button):
                matches = [item for item in start.iter("items")
                           if item.findtext("name") == button]
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0].findtext("commandName"),
                                 "Form.Command." + command)
                handler = commands.get(command)
                self.assertTrue(handler, command)
                self.assertRegex(self.module, rf"(?im)^Процедура\s+{re.escape(handler)}\s*\(")

    def test_diagnosis_loads_latest_run_before_navigation(self):
        handler = re.search(r"(?is)Процедура\s+ОткрытьИсториюПрогонов\s*\([^)]*\)"
                            r"(.*?)КонецПроцедуры", self.module)
        self.assertIsNotNone(handler)
        body = handler.group(1)
        load = body.index("ОткрытьПоследнийПрогонНаСервере(ИдентификаторПоследнегоПрогонаСтарта)")
        navigate = body.index("ТекущаяСтраница = Элементы.СтраницаДиагноз")
        self.assertLess(load, navigate)
        self.assertIn("ОткрытьПоследнийПрогонНаСервере()", body[load:navigate])
        loader = re.search(r"(?is)Процедура\s+ОткрытьПоследнийПрогонНаСервере\s*\([^)]*\)"
                           r"(.*?)КонецПроцедуры", self.module)
        self.assertIsNotNone(loader)
        self.assertIn("ПолучитьПоследнийИдентификаторПрогона()", loader.group(1))
        self.assertIn("ИдентификаторПрогона = ИДВыбранногоПрогона", loader.group(1))
        self.assertIn("ЗагрузитьРезультатыПрогонаНаСервере(ИдентификаторПрогона)", loader.group(1))
        display = re.search(r"(?is)Процедура\s+ОтобразитьПоследнийПрогонСтартаНаСервере\s*\([^)]*\)"
                            r"(.*?)КонецПроцедуры", self.module)
        self.assertIsNotNone(display)
        self.assertIn("ИдентификаторПоследнегоПрогонаСтарта = Запись.ИДРегистра", display.group(1))
        self.assertIn("ПолучитьРезультатыПрогона(Запись.ИДРегистра)", display.group(1))


if __name__ == "__main__":
    unittest.main()
