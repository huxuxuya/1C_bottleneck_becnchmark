"""Static contract checks for the JSON run exchange (iteration 2, phase 4).

Закрепляет в раннере контракт экспорта/импорта прогонов. Круговой перенос
(export∘import) доказывает обратимость и полноту сериализации при валидации
полей, но не семантическую корректность относительно независимого источника:
систематическая ошибка, симметричная в обе стороны (например, одинаковая
нормализация чисел в экспорте и импорте), прошла бы round-trip незамеченной.
Различающее наблюдение — независимый внешний эталон (Тест_ОбменJSON_ВнешнийЭталон
и фикстура tools/fixtures/benchmark-run-sample.json).

1. СформироватьJSONПрогона — экспорт сохранённого прогона в JSON-строку
   схемы «BenchmarkRun/1»; прогон не найден — исключение с ясным текстом.
2. ЗагрузитьПрогонИзJSON — строгая валидация (битый JSON, чужая версия
   схемы, пропущенные поля/типы — отказ в поле Ошибка), дубликат
   идентификатора отклоняется без перезаписи, успех — запись строк регистра
   под тем же идентификатором.
3. Паспорта систем переносятся байт-в-байт (ДанныеJSON не валидируется).
4. Новые YAxUnit-модули обмена зарегистрированы и посчитаны в guard'ах.

Уровень проверки: контракт исходников (статика). Живое поведение проверяется
YAxUnit-тестами Тест_ОбменJSON_КруговойПеренос и Тест_ОбменJSON_БитыйJSON.
"""

from pathlib import Path
import json
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
RUNNER_PATH = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"
)
TEST_CONFIG_PATH = ROOT / "edt/BenchmarkTests/src/Configuration/Configuration.mdo"
YAXUNIT_CONFIG_PATH = ROOT / "tools/yaxunit.json"
BUILD_SCRIPT_PATH = ROOT / "tools/scripts/build-and-test.sh"

NEW_TEST_MODULES = (
    "Тест_ОбменJSON_КруговойПеренос",
    "Тест_ОбменJSON_БитыйJSON",
    "Тест_ОбменJSON_ВнешнийЭталон",
)


class JsonExchangeContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = RUNNER_PATH.read_text(encoding="utf-8")

    def test_export_and_import_are_declared_with_exact_signatures(self) -> None:
        self.assertIn(
            "Функция СформироватьJSONПрогона(Знач ИдентификаторПрогона) Экспорт",
            self.runner,
        )
        self.assertIn(
            "Функция ЗагрузитьПрогонИзJSON(Знач ДанныеJSON) Экспорт",
            self.runner,
        )

    def test_runner_has_no_fake_keywords_and_fixed_string_helpers(self) -> None:
        # Регрессионный guard: «ИлиЕсли» не является ключевым оператором BSL —
        # живой прогон YAxUnit падал на компиляции из-за этого оператора.
        self.assertNotIn("ИлиЕсли", self.runner)
        # Построение JSON-пары «ключ»:значение использует удвоение кавычек BSL,
        # а не экранирование обратным слэшем (в BSL обратный слэш не escapes).
        self.assertIn('"""" + ЭкранироватьДляJSON(Пара.Ключ) + """:"', self.runner)
        # СтрЗаменить вызывается тремя аргументами (десятичная запятая -> точка).
        self.assertNotIn('СтрЗаменить(Текст, ",");', self.runner)
        self.assertIn('СтрЗаменить(Текст, ",", ".");', self.runner)

    def test_export_uses_schema_marker_and_raises_when_run_missing(self) -> None:
        self.assertIn('"BenchmarkRun/1"', self.runner)
        signature = re.search(
            r"Функция СформироватьJSONПрогона\(.*?\n(.*?)КонецФункции",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(signature, "СформироватьJSONПрогона must exist")
        body = signature.group(1)
        self.assertIn(
            'ВызватьИсключение "Прогон с идентификатором " + ИдентификаторПрогона',
            body,
            "missing run must raise an exception with an explicit text",
        )
        self.assertIn("не найден", body)
        self.assertIn("Результаты.Количество() = 0", body)
        self.assertIn('"ПаспортаСистем"', body)
        self.assertIn('"Результаты"', body)

    def test_import_returns_struct_and_validates_strictly(self) -> None:
        signature = re.search(
            r"Функция ЗагрузитьПрогонИзJSON\(.*?\n(.*?)\nКонецФункции",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(signature, "ЗагрузитьПрогонИзJSON must exist")
        body = signature.group(1)
        for inserted in (
            'Результат.Вставить("Успешно", Ложь)',
            'Результат.Вставить("Ошибка", "")',
            'Результат.Вставить("ИдентификаторПрогона", "")',
            'Результат.Вставить("КоличествоЗаписано", 0)',
        ):
            self.assertIn(
                inserted,
                body,
                "import must return the fixed four-property structure",
            )
        self.assertIn("JSON прогона обмена повреждён", body)
        self.assertIn("Неподдерживаемая версия схемы обмена прогона", body)
        self.assertIn("нет идентификатора прогона", body)
        self.assertIn("не является строкой", body)
        self.assertIn("нет массива результатов", body)
        self.assertIn(
            '"Прогон с идентификатором " + ИдентификаторПрогона + " уже существует"',
            body,
            "duplicate identifier must be rejected without overwrite",
        )
        self.assertIn("МенеджерЗаписи.Записать(Истина)", body)
        self.assertIn("ТекстОтказаЭлементаРезультата", body)

    def test_passports_are_transferred_byte_for_byte(self) -> None:
        self.assertIn(
            "ЗаписатьПаспортСистемыПриИмпорте",
            self.runner,
            "import must restore passports under the same run identifier",
        )
        self.assertIn(
            "МенеджерЗаписи.ДанныеJSON = ДанныеJSONПаспорта",
            self.runner,
            "passport JSON must be written verbatim, without validation",
        )
        self.assertIn('"Клиент,Сервер"', self.runner)

    def test_new_exchange_test_modules_are_registered_and_counted(self) -> None:
        config = ET.parse(TEST_CONFIG_PATH).getroot()
        modules = {element.text for element in config if element.text}
        yaxunit = json.loads(YAXUNIT_CONFIG_PATH.read_text(encoding="utf-8"))

        for module_name in NEW_TEST_MODULES:
            self.assertIn(f"CommonModule.{module_name}", modules)
            self.assertIn(module_name, yaxunit["filter"]["modules"])
            module_dir = ROOT / "edt/BenchmarkTests/src/CommonModules" / module_name
            source = (module_dir / "Module.bsl").read_text(encoding="utf-8")
            self.assertIn(
                f'.ДобавитьСерверныйТест("{module_name}")',
                source,
            )
            self.assertIn(f"Процедура {module_name}() Экспорт", source)
            mdo = ET.parse(module_dir / f"{module_name}.mdo").getroot()
            self.assertEqual(mdo.findtext("name"), module_name)
            self.assertEqual(mdo.findtext("server"), "true")
            self.assertRegex(mdo.get("uuid") or "", r"^[0-9a-f-]{36}$")

        expected = sum(
            len(re.findall(
                r"Добавить(?:Серверный|Клиентский)Тест\(",
                (ROOT / "edt/BenchmarkTests/src/CommonModules" / module / "Module.bsl")
                .read_text(encoding="utf-8"),
            ))
            for module in yaxunit["filter"]["modules"]
        )
        self.assertEqual(expected, 216)
        script = BUILD_SCRIPT_PATH.read_text(encoding="utf-8")
        self.assertIn(f'"${{MIN_YAXUNIT_TESTS:-{expected}}}"', script)

    def test_external_reference_fixture_is_handcrafted_and_embedded_byte_for_byte(self) -> None:
        fixture_path = ROOT / "tools/fixtures/benchmark-run-sample.json"
        self.assertTrue(fixture_path.is_file(), "external reference fixture must exist in the repository")
        fixture_text = fixture_path.read_text(encoding="utf-8")

        # Фикстура создана вручную (вне раннера) и соответствует схеме обмена.
        data = json.loads(fixture_text)
        self.assertEqual(data.get("СхемаОбмена"), "BenchmarkRun/1")
        self.assertIsInstance(data.get("ИдентификаторПрогона"), str)
        self.assertTrue(data["ИдентификаторПрогона"].strip())

        # Дробные значения метрик (то, что нормализация/округление изменило бы).
        metric_values = [element["ЗначениеМетрики"] for element in data["Результаты"]]
        self.assertIn(12.345, metric_values)
        self.assertIn(0.007, metric_values)

        # UTC-метки в строгом ISO 8601 виде.
        iso_pattern = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
        self.assertRegex(data["НачалоUtc"], iso_pattern)
        self.assertRegex(data["КонецUtc"], iso_pattern)
        for element in data["Результаты"]:
            self.assertRegex(element["ДатаПрогона"], iso_pattern)

        # Битый JSON в серверном паспорте, валидный — в клиентском.
        passports = data["ПаспортаСистем"]
        self.assertLessEqual(len(passports["Клиент"]), 1024)
        self.assertLessEqual(len(passports["Сервер"]), 1024)
        json.loads(passports["Клиент"])  # должен быть валидным
        with self.assertRaises(Exception):
            json.loads(passports["Сервер"])  # намеренно битый

        # Тест-модуль встраивает фикстуру байт-в-байт (кавычки удвоены по
        # правилам BSL-литералов); расхождение литерала с файлом = дрейф.
        module_source = (
            ROOT / "edt/BenchmarkTests/src/CommonModules"
            / "Тест_ОбменJSON_ВнешнийЭталон" / "Module.bsl"
        ).read_text(encoding="utf-8")
        match = re.search(r'JSONЭталона = "(.*)";\s*$', module_source, re.MULTILINE)
        self.assertIsNotNone(match, "test module must embed the fixture literal")
        self.assertEqual(match.group(1).replace('""', '"'), fixture_text)

    def test_existing_runner_exports_are_untouched(self) -> None:
        for export_signature in (
            "Функция ОценитьПоказатель(",
            "Функция ВыполнитьПолныйПрогон(",
            "Функция РассчитатьСводкуПоРезультатам(",
            "Функция ПолучитьРезультатыПрогона(",
            "Процедура ОчиститьРезультатыПрогона(",
        ):
            self.assertIn(export_signature, self.runner)

        # Coupling-assertion: тест внешнего эталона читает Запись.ДатаПрогона
        # из таблицы результатов, поэтому запрос ПолучитьРезультатыПрогона
        # обязан выбирать эту колонку (иначе тест падает в рантайме).
        self.assertIn("ДатаПрогона КАК ДатаПрогона", self.runner)


if __name__ == "__main__":
    unittest.main()
