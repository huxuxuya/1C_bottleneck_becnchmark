"""Итерация 2, замечание #2: поле «Намеренное изменение» и сопоставимость среды.

Статический контрактный уровень (не живой 1С):
- форма содержит реквизит НамеренноеИзменение (Строка) и видимое поле ввода
  с плейсхолдером, привязанным к этому реквизиту;
- модуль формы форвардит значение в раннер именованным параметром;
- фильтр сопоставимости учитывает статус, масштаб, методику, режим ИБ,
  тип СУБД и версию платформы с точными причинами или неизвестной метаинформацией;
- «Намеренное изменение» показывается явно (текст или «не зафиксировано»);
- нормализация среды формы совпадает с хранилищем; ревизия — явный текст;
- формулировки итерации 1 сохранены.
"""

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FORM_PATH = (
    REPO / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
)
MODULE_PATH = (
    REPO / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
)
STORAGE_PATH = REPO / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"
RANNER_PATH = REPO / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


class IntentionalChangeFormTests(unittest.TestCase):
    def setUp(self):
        self.module = MODULE_PATH.read_text(encoding="utf-8")
        self.storage = STORAGE_PATH.read_text(encoding="utf-8")
        self.runner = RANNER_PATH.read_text(encoding="utf-8")
        root = ET.parse(FORM_PATH).getroot()
        self.root = root
        self.form_text = FORM_PATH.read_text(encoding="utf-8")

    def test_attribute_is_string(self):
        # Реквизит формы существует и является Строкой.
        self.assertIn("<name>НамеренноеИзменение</name>", self.form_text)
        attribute = None
        for element in self.root.iter():
            if local_name(element.tag) == "attributes":
                names = {
                    local_name(child.tag): child
                    for child in element
                }
                name_el = names.get("name")
                if name_el is not None and name_el.text == "НамеренноеИзменение":
                    attribute = element
                    break
        self.assertIsNotNone(attribute, "attribute НамеренноеИзменение not found")
        value_type = [
            child for child in attribute if local_name(child.tag) == "valueType"
        ]
        self.assertTrue(value_type)
        types = [
            child for child in value_type[0] if local_name(child.tag) == "types"
        ]
        self.assertTrue(types)
        self.assertEqual(types[0].text, "String")

    def test_input_field_is_visible_and_bound_to_attribute(self):
        field = None
        for element in self.root.iter():
            names = {local_name(child.tag): child for child in element}
            name_el = names.get("name")
            if name_el is not None and name_el.text == "ПолеНамеренноеИзменение":
                field = element
                break
        self.assertIsNotNone(field, "field ПолеНамеренноеИзменение not found")
        visible = [c for c in field if local_name(c.tag) == "visible"]
        self.assertTrue(visible)
        self.assertEqual(
            visible[0].text, "true", "the input must be visible, not hidden"
        )
        data_path = [
            c for c in field if local_name(c.tag) == "dataPath"
        ]
        self.assertTrue(data_path)
        segments = [
            c for c in data_path[0] if local_name(c.tag) == "segments"
        ]
        self.assertTrue(segments)
        self.assertEqual(segments[0].text, "НамеренноеИзменение")

    def test_placeholder_is_present(self):
        # Плейсхолдер (inputHint) задан и говорит пользователю, что писать.
        self.assertRegex(
            self.form_text,
            r"<inputHint>\s*<key>ru</key>\s*"
            r"<value>одно изменение, которое вы применили</value>",
        )

    def test_value_is_forwarded_to_runner_by_name(self):
        # Значение поля форвардится в раннер именованным параметром
        # (обратная совместимость сигнатуры_runner'а).
        self.assertRegex(
            self.module,
            r"НамеренноеИзменениеПрогона = СокрЛП\(НамеренноеИзменение\)",
        )
        self.assertRegex(
            self.module,
            r"БенчмаркРаннер\.ВыполнитьПолныйПрогон\([^)]*"
            r"НамеренноеИзменение = НамеренноеИзменениеПрогона\)",
            "the form must pass НамеренноеИзменение to the runner by name",
        )
        # Защитный фолбэк на старую сигнатуру раннера (рассинхронизация
        # доставки) — вызов без нового параметра присутствует.
        self.assertRegex(
            self.module,
            r"Если СтрНайти\(ОписаниеОшибки\(\), \"НамеренноеИзменение\"\) > 0 Тогда\s*"
            r"Итог = БенчмаркРаннер\.ВыполнитьПолныйПрогон\(ИдентификаторПрогона, МасштабЗапуска\);",
        )

    def test_runner_accepts_the_named_parameter(self):
        # Контракт раннера: необязательный параметр в конце сигнатуры.
        signature = re.search(
            r"Функция ВыполнитьПолныйПрогон\((.*?)\) Экспорт", self.runner, re.S
        )
        self.assertIsNotNone(signature)
        self.assertIn('Знач НамеренноеИзменение = ""', signature.group(1))

    def test_comparability_filter_covers_environment(self):
        # Условие JOIN учитывает статус, масштаб, методику и среду,
        # а не «тихим» пропуском.
        self.assertIn('ДокументПрогонИспытаний.Статус = ""Завершён""', self.module)
        self.assertIn('ДокументПрогонИспытаний.МасштабНагрузки = &МасштабТекущего', self.module)
        self.assertIn('ДокументПрогонИспытаний.ВерсияМетодики = &ВерсияМетодикиТекущего', self.module)
        self.assertIn("ДокументПрогонИспытаний.РежимИБ = &РежимИБТекущего", self.module)
        self.assertIn("ДокументПрогонИспытаний.ТипСУБД = &ТипСУБДТекущий", self.module)
        self.assertIn("ДокументПрогонИспытаний.ВерсияПлатформы = &ВерсияПлатформыТекущего", self.module)
        self.assertIn('УстановитьПараметр("МасштабТекущего"', self.module)
        self.assertIn('УстановитьПараметр("ВерсияМетодикиТекущего"', self.module)
        self.assertIn('УстановитьПараметр("РежимИБТекущего"', self.module)
        self.assertIn('УстановитьПараметр("ТипСУБДТекущий"', self.module)

    def test_mismatch_statuses_are_explicit(self):
        # Last-candidate mismatch is named; absent metadata identifies the field.
        helper = re.search(
            r"Функция ПричинаНесовпаденияДокументаПоСреде\(.*?КонецФункции",
            self.module,
            re.S,
        )
        self.assertIsNotNone(helper)
        body = helper.group(0)
        for reason in (
            '"Различается: статус базы — «"',
            '"Различается: масштаб нагрузки ("',
            '"Различается: версия методики ("',
            '"Различается: режим ИБ ("',
            '"Различается: тип СУБД ("',
            '"Различается: версия платформы ("',
            '"Неизвестно: в документе базы не сохранён масштаб нагрузки"',
            '"Неизвестно: в документе базы не сохранена версия методики"',
            '"Неизвестно: в документе базы не сохранён режим ИБ"',
        ):
            self.assertIn(reason, body)
        # Диагностика отличия выполняется явной функцией.
        self.assertIn(
            "Функция ПричинаНесовпаденияДокументаПоСреде(", self.module
        )

    def test_iteration_one_wording_untouched(self):
        self.assertIn(
            '"Неизвестно: прогон не имеет документа-подтверждения сопоставимости (старая запись или прогон не завершён)"',
            self.module,
        )
        self.assertIn('"Неизвестно: в документе базы не сохранён статус прогона"', self.module)
        self.assertIn("100 = ровно в бюджете", self.module)

    def test_intentional_change_is_shown_explicitly(self):
        # Явное отображение: текст или «не зафиксировано», без «тихого»
        # пропуска; доступ к свойству документа — защитный.
        self.assertIn("Намеренное изменение: не зафиксировано", self.module)
        self.assertIn('"Намеренное изменение: "', self.module)
        self.assertRegex(
            self.module,
            r"Попытка\s*ЗначениеИзменения = ОбъектПрогона\.НамеренноеИзменение;",
            "access to the attribute must be guarded by Попытка",
        )
        # Значение читается из документа базы через ссылку, а не выдумывается.
        self.assertIn("БенчмаркХранилищеПрогонов.ПолучитьСсылкуПрогона", self.module)
        self.assertIn("ОбъектПрогона = СсылкаНаПрогон.ПолучитьОбъект()", self.module)
        # Вердикт всегда показывает строку намеренного изменения.
        self.assertRegex(
            self.module,
            r"СтрокиДеталей\.Добавить\(СтрокаНамеренногоИзмененияПрогона\(ИдентификаторПрогона\)\);",
        )

    def test_environment_panel_uses_actual_values_and_explicit_revision(self):
        # Панель показывает фактические режимИБ/типСУБД и явный текст ревизии.
        self.assertIn('" · СУБД: " + СредаТекущегоПрогона.ТипСУБД', self.module)
        self.assertIn('"Среда: " + СредаТекущегоПрогона.РежимИБ', self.module)
        self.assertIn("Ревизия приложения: не определена", self.module)

    def test_environment_normalization_matches_storage(self):
        # Нормализация формы должна совпадать с хранилищем, иначе фильтр
        # сопоставимости всегда был бы ложен.
        self.assertIn('"Файловый"', self.module)
        self.assertIn('"Клиент-серверный"', self.module)
        self.assertIn('"Файловый"', self.storage)
        self.assertIn('"Клиент-серверный"', self.storage)
        self.assertIn('"Не определён средствами BSL"', self.module)
        self.assertIn('"Не определён средствами BSL"', self.storage)
        # Старая рассинхронизованная формулировка панели не осталась.
        self.assertNotIn('"Файловая ИБ"', self.module)


if __name__ == "__main__":
    unittest.main()
