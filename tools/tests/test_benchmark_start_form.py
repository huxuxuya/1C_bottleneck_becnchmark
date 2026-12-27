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

    def test_history_role_chooses_base_and_data_column_opens_details(self):
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        handler = re.search(
            r"(?is)Процедура\s+ТаблицаСтартИсторияВыбор\s*\([^)]*\)(.*?)КонецПроцедуры",
            module,
        )
        self.assertIsNotNone(handler)
        body = handler.group(1)
        self.assertRegex(body, r"Поле = Элементы.СтартИсторияКолонкаРоль\s+Тогда")
        self.assertIn("ВыбратьЭталонИзИстории(Неопределено);", body)
        self.assertIn("СтартПросматриваемыйИД = ТекСтрока.ИдентификаторПрогона;", body)
        self.assertIn("ЗаполнитьТаблицуСравненияЭталонаНаСервере();", body)
        self.assertIn("ОбновитьБлокСравненияСтартаПоСтроке(ТекСтрока)", body)
        self.assertIn("ТекущаяСтраница = Элементы.СтраницаСтарт", body)
        self.assertNotIn("ВыбранныйЭталонИД =", body)

        activation = re.search(
            r"(?is)Процедура\s+ТаблицаСтартИсторияПриАктивизацииСтроки\s*\([^)]*\)(.*?)КонецПроцедуры",
            module,
        )
        self.assertIsNotNone(activation)
        self.assertNotIn("ТекущаяКолонка", activation.group(1))
        self.assertIn("ОбновитьБлокСравненияСтартаПоСтроке(ТекСтрока);", activation.group(1))

    def test_both_selectors_share_reference_and_left_commands_are_visible(self):
        form = ET.parse(FORM_DIR / "Form.form").getroot()
        for name in ("ПолеСтартЭталон", "ПолеВыбранныйЭталон"):
            self.assertEqual(find_form_element(form, name).findtext("dataPath/segments"),
                             "ВыбранныйЭталонИД")
        history = find_form_element(form, "ШапкаЖурналаСтарта")
        self.assertIsNone(find_form_element(history, "КнопкаСтартСравнитьСоСтрокой"))
        self.assertIsNone(find_form_element(history, "КнопкаСтартЗакрепитьЭталон"))
        table = find_form_element(form, "ТаблицаСтартИстория")
        self.assertIsNotNone(
            find_form_element(table, "ТаблицаСтартИсторияКонтекстноеМенюВыбратьЭталон")
        )
        role = find_form_element(table, "СтартИсторияКолонкаРоль")
        self.assertEqual(role.findtext("type"), "LabelField")
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        self.assertIn("Элементы.СтартИсторияКолонкаРоль.Гиперссылка = Истина;", module)
        self.assertIn("Процедура СтартИсторияКолонкаРольНажатие(Элемент)", module)
        self.assertIn("СохранитьЗакрепленныйЭталонНаСервере(ВыбранныйИД);", module)

    def test_reference_choice_shows_name_and_date_without_platform_tail(self):
        common = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl").read_text(
            encoding="utf-8-sig")
        self.assertIn('ПредставлениеЭталона = ОписаниеЭталона.Наименование + " · " + ДатаПрогона;', common)
        self.assertIn('ИмяБазыЭталона + " · " + ДатаПрогона;', common)
        self.assertNotIn("Подсказка", common[common.index("ПолучитьИсториюПрогоновДляСтарта"):common.index("СформироватьМодельИсторииСтарта")])
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        self.assertIn("Элементы.ПолеСтартЭталон.Подсказка = ЭталонСписка.Представление;", module)

    def test_history_role_legend_is_visible_below_history(self):
        form = ET.parse(FORM_DIR / "Form.form").getroot()
        legend = find_form_element(form, "ПолеСтартПоследниеПрогоны")
        self.assertIsNotNone(legend)
        title_text = "".join(
            el.text or "" for el in legend.iter() if el.tag.endswith("value")
        )
        for token in ("★", "◆", "●"):
            self.assertIn(token, title_text)
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        self.assertIn(
            "Элементы.ПолеСтартПоследниеПрогоны.Видимость = ЕстьИсторияСтарта;",
            module,
        )

    def test_component_filter_keeps_reference_and_delta_columns(self):
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        match = re.search(
            r"(?is)Процедура\s+ЗаполнитьПробыКомпонентаСтартаНаКлиенте\s*\([^)]*\)(.*?)КонецПроцедуры",
            module,
        )
        self.assertIsNotNone(match)
        body = match.group(1)
        self.assertIn("Элементы.СтартСравнениеКолонкаЭталон.Видимость = Истина;", body)
        self.assertIn('Элементы.СтартСравнениеКолонкаДельта.Заголовок = "К эталону";', body)
        self.assertIn("Для Каждого СтрокаСравнения Из ТаблицаСравненияЭталона Цикл", body)
        self.assertIn("Стр.База =", body)
        self.assertIn("Стр.Дельта =", body)

    def test_reference_stand_description_is_shown_below_selector(self):
        form = ET.parse(FORM_DIR / "Form.form").getroot()
        group = find_form_element(form, "ГруппаСтартСравнение")
        self.assertIsNotNone(group)
        stand_label = find_form_element(group, "СтартЭталонСтендОписание")
        self.assertIsNotNone(stand_label)
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        self.assertIn("БенчмаркХранилищеПрогонов.ОписаниеСтендаПрогона(ВыбранныйИД)", module)
        self.assertIn("СтартЭталонПаспортГруппа", module)
        self.assertIn("СтартПросматриваемыйПаспортГруппа", module)
        self.assertIn("Описание стенда для этого эталона не сохранено", module)
        self.assertIn("Не удалось загрузить описание стенда", module)
        self.assertIsNotNone(find_form_element(group, "СтартЭталонПаспортГруппа"))
        self.assertIsNotNone(find_form_element(form, "СтартПросматриваемыйПаспортГруппа"))
        common = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl").read_text(
            encoding="utf-8-sig")
        self.assertIn("Функция ОписаниеСтендаПрогона(Знач ИдентификаторПрогона) Экспорт", common)
        self.assertIn("ОшибкаЧтения", common)
        self.assertIn("РегистрСведений.ПаспортаСистем", common)
        self.assertIn("СформироватьКраткуюСтрокуПаспортаУзла", common)
        self.assertIsNotNone(find_form_element(form, "СтартПросматриваемыйСтендОписание"))
        self.assertIn("ОбновитьПаспортПросматриваемогоПрогонаНаСервере(", module)

    def test_unconfirmed_state_keeps_tabs_visible_and_json_moved_to_file_menu(self):
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        match = re.search(
            r'(?is)Если\s+НовоеСостояние\s*=\s*"НеПодтверждено"\s+Тогда(.*?)ИначеЕсли',
            module,
        )
        self.assertIsNotNone(match)
        self.assertIn("Элементы.ВкладкиПульта.Видимость = Истина;", match.group(1))
        self.assertIn("Элементы.КнопкаВыполнитьПрогон.Видимость = Ложь;", match.group(1))
        form = ET.parse(FORM_DIR / "Form.form").getroot()
        compare_page = find_form_element(form, "СтраницаСравнение")
        self.assertEqual(compare_page.findtext("visible"), "false")
        self.assertIsNotNone(find_form_element(form, "КнопкаЭталонЗагрузитьJSON"))
        self.assertIsNotNone(find_form_element(form, "КнопкаЭталонЭкспортJSON"))

    def test_unconfirmed_state_has_unlock_button_and_server_handler(self):
        form = ET.parse(FORM_DIR / "Form.form").getroot()
        btn = find_form_element(form, "КнопкаСнятьБлокировкуПрогона")
        self.assertIsNotNone(btn)
        self.assertEqual(btn.findtext("commandName"), "Form.Command.СнятьБлокировкуПрогона")
        module = (FORM_DIR / "Module.bsl").read_text(encoding="utf-8-sig")
        self.assertIn("Процедура СнятьБлокировкуПрогона(Команда) Экспорт", module)
        self.assertIn("Элементы.КнопкаСнятьБлокировкуПрогона.Видимость = Истина;", module)
        self.assertIn("БенчмаркРаннерФоновыеЗадания.СнятьБлокировкуНеподтвержденныхПрогонов(", module)
        bg = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннерФоновыеЗадания/Module.bsl").read_text(
            encoding="utf-8-sig")
        self.assertIn("Функция СнятьБлокировкуНеподтвержденныхПрогонов(", bg)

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
