"""Regressions for the history table and its comparison entry point."""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

from form_helpers import direct_child_items, find_form_element


FORM_DIR = (Path(__file__).resolve().parents[2] /
            "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма")
ROOT = Path(__file__).resolve().parents[2]
SERVER_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаСтартСервер/Module.bsl"


class BenchmarkStartForm(unittest.TestCase):
    def test_history_and_change_columns_belong_to_start(self):
        form = ET.parse(FORM_DIR / "Form.form").getroot()
        start = find_form_element(form, "СтраницаСтарт")
        self.assertIsNotNone(start)
        table = find_form_element(start, "ТаблицаСтартИстория")
        self.assertIsNotNone(table)
        columns = {item.findtext("dataPath/segments") for item in direct_child_items(table)}
        self.assertIn("СтартИстория.Дельта", columns)
        self.assertIn("СтартИстория.Изменение", columns)

    def test_history_selection_refreshes_comparison_for_chosen_run(self):
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        handler = re.search(
            r"(?is)Процедура\s+ТаблицаСтартИсторияВыбор\s*\([^)]*\)(.*?)КонецПроцедуры",
            module,
        )
        self.assertIsNotNone(handler)
        body = handler.group(1)
        select = re.search(r"ВыбранныйЭталонИД\s*=\s*[\w.]+\.ИдентификаторПрогона\b", body)
        refresh = re.search(r"ЗаполнитьТаблицуСравненияЭталонаНаСервере\s*\(", body)
        navigate = re.search(r"ТекущаяСтраница\s*=\s*Элементы\.СтраницаСравнение\b", body)
        self.assertIsNotNone(select)
        self.assertIsNotNone(refresh)
        self.assertIsNotNone(navigate)
        self.assertLess(select.start(), refresh.start())
        self.assertLess(refresh.start(), navigate.start())

    def test_index_rows_bound_to_nodes_and_empty_statuses(self):
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        for label in (
            "Сервер 1С · ЦП (код 1С)",
            "Сервер 1С · Память",
            "Сервер 1С ↔ СУБД · Запросы",
            "Сервер 1С ↔ СУБД · Транзакции",
            "Сервер 1С · Диск (файлы)",
            "Клиент ↔ Сервер · Сеть",
        ):
            self.assertIn(label, module)
        for old in (
            "Код 1С (ЦП)",
            "Память (коллекции)",
            "Запросы СУБД",
            "Транзакции СУБД",
            "Клиент / Сеть",
        ):
            self.assertNotIn(old, module)
        self.assertIn("Функция СтатусПустойКатегорииСтарта(", module)
        self.assertIn("вне профиля", module)
        self.assertIn("нет данных", module)
        self.assertIn("ПоляПрогона.ЗаголовокПоследнегоПрогона", module)

    def test_last_run_title_and_status_formatting_in_server_module(self):
        server = SERVER_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("Функция УзелХудшейПробыСтарта(", server)
        self.assertIn("ЗаголовокПоследнегоПрогона", server)
        self.assertIn("Сервер 1С ↔ СУБД", server)
        self.assertIn("Клиент ↔ Сервер", server)
        self.assertIn("вне профиля", server)
        self.assertIn("нет данных", server)


if __name__ == "__main__":
    unittest.main()
