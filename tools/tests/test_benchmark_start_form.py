"""Regressions for the history table and its comparison entry point."""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


FORM_DIR = (Path(__file__).resolve().parents[2] /
            "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма")


class BenchmarkStartForm(unittest.TestCase):
    def test_history_and_change_columns_belong_to_start(self):
        form = ET.parse(FORM_DIR / "Form.form").getroot()
        start = next(item for item in form.iter("items")
                     if item.findtext("name") == "СтраницаСтарт")
        table = next(item for item in start.iter("items")
                     if item.findtext("name") == "ТаблицаСтартИстория")
        columns = {item.findtext("dataPath/segments") for item in table.findall("items")}
        self.assertIn("СтартИстория.Дельта", columns)
        self.assertIn("СтартИстория.Изменение", columns)

    def test_history_selection_refreshes_comparison_for_chosen_run(self):
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        handler = re.search(r"(?is)Процедура\s+ТаблицаСтартИсторияВыбор\s*\([^)]*\)"
                            r"(.*?)КонецПроцедуры", module)
        self.assertIsNotNone(handler)
        body = handler.group(1)
        select = body.index("ВыбранныйЭталонИД = ТекСтрока.ИдентификаторПрогона")
        refresh = body.index("ЗаполнитьТаблицуСравненияЭталонаНаСервере()")
        navigate = body.index("ТекущаяСтраница = Элементы.СтраницаСравнение")
        self.assertLess(select, refresh)
        self.assertLess(refresh, navigate)


if __name__ == "__main__":
    unittest.main()
