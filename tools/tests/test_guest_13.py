"""Статические контракты интеграции гостевой диагностики (задача 13, волна 1).

Проверяется только проводка этой волны по реальным артефактам репозитория:
реквизит ДиагностикаГостяJSON документа ПрогонИспытаний (спека 05), пресеты
типов общих модулей 01-10, экспорт/импорт гостевого блока в БенчмаркРаннер,
сборка блока после обычного прогона без автоматического запуска тяжёлого
и нагрузки, регистрация живого модуля Гость13 и проводка кнопки формы.

Зеркальные Python-модели BSL-логики и симуляции на синтетических входах
удалены: они проверяли собственную копию правил, а не код 1С. Оставлены
статические guard'ы по маркерам, порядку вызовов и структуре BSL/XML.
Живое поведение в ИБ здесь не проверяется (волна живого прогона).
"""

import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCUMENT_MDO = (
    ROOT / "edt/benchmark/src/Documents/ПрогонИспытаний/ПрогонИспытаний.mdo"
)
RUNNER_PATH = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"
)
MANAGER_PATH = (
    ROOT
    / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/ManagerModule.bsl"
)
FORM_MODULE_PATH = (
    ROOT
    / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
)
FORM_PATH = (
    ROOT
    / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
)

GUEST_MODULES = (
    "БенчмаркВозможностиСреды",
    "БенчмаркСтатистикаНагрузки",
    "БенчмаркПравилаДиагностики",
    "БенчмаркПрофилиНагрузки",
    "БенчмаркИсторияНагрузки",
    "БенчмаркИсполнительНагрузки",
    "БенчмаркРаботникНагрузки",
    "БенчмаркПределНагрузки",
    "БенчмаркВлияниеНагрузок",
    "БенчмаркПланДиагностики",
    "БенчмаркЗаключение",
)

def executable_bsl(path: Path) -> str:
    """Исключаем комментарии и текстовые подсказки из поиска вызовов."""
    def normalize(match: re.Match) -> str:
        token = match[0]
        if token.startswith('//'):
            return ''
        if token.startswith('"'):
            return token if token == '"БенчмаркРаннер.ВыполнитьПрогонВФоне"' or token == '""' else '"…"'
        return '(' if token.endswith('(') else ' '

    text = path.read_text(encoding="utf-8-sig")
    return re.sub(r'"(?:[^"]|"")*"|//[^\n]*|\s+\(|\s+', normalize, text)


def function_body(module_text: str, name: str) -> str:
    start = module_text.index(f"Функция {name}(")
    end = module_text.index("КонецФункции", start)
    return module_text[start:end]


def procedure_body(module_text: str, name: str) -> str:
    start = module_text.index(f"Процедура {name}(")
    end = module_text.index("КонецПроцедуры", start)
    return module_text[start:end]


class Guest13WiringTests(unittest.TestCase):
    """Статические проверки артефактов: BSL, MDO, XML формы, конфигурация."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.runner = RUNNER_PATH.read_text(encoding="utf-8")
        cls.document_root = ET.parse(DOCUMENT_MDO).getroot()

    def test_guest_attribute_registered_by_spec_05(self) -> None:
        attributes = self.document_root.findall("attributes")
        by_name = {}
        for attribute in attributes:
            by_name.setdefault(attribute.findtext("name"), []).append(attribute)
        self.assertIn("ДиагностикаГостяJSON", by_name)
        self.assertEqual(len(by_name["ДиагностикаГостяJSON"]), 1)
        attribute = by_name["ДиагностикаГостяJSON"][0]
        self.assertEqual(
            attribute.findtext("type/types"), "String")
        self.assertEqual(
            attribute.findtext("type/stringQualifiers/length"), "0",
            "длина 0 = неограниченная строка, как СнимокПлана")
        self.assertEqual(attribute.findtext("fullTextSearch"), "DontUse")
        self.assertEqual(attribute.findtext("dataHistory"), "Use")
        synonym = attribute.find("synonym/value")
        self.assertIsNotNone(synonym)
        self.assertEqual(synonym.text, "Диагностика гостя (JSON guest/1)")
        # Образец СнимокПлана не переопределён, uuid реквизитов уникальны.
        self.assertEqual(
            by_name["СнимокПлана"][0].findtext(
                "type/stringQualifiers/length"), "0")
        uuids = [a.get("uuid") for a in attributes]
        self.assertEqual(len(uuids), len(set(uuids)))
        self.assertIn("ДиагностикаГостяОшибка", by_name)
        self.assertEqual(len(by_name["ДиагностикаГостяОшибка"]), 1)
        err_attr = by_name["ДиагностикаГостяОшибка"][0]
        self.assertEqual(err_attr.findtext("type/types"), "String")
        self.assertEqual(
            err_attr.findtext("type/stringQualifiers/length"), "500")
        self.assertEqual(err_attr.get("uuid"),
                         "30000000-0000-4000-8000-000000000045")

    def test_guest_module_types_match_edt_server_preset(self) -> None:
        # Факт волны: образец БенчмаркХранилищеПрогонов (clientOrdinary=false)
        # сам не проходит common-module-type — пресет EDT SERVER в jar
        # проверки требует ровно (false, true, server, external). Гостевые
        # .mdo приведены к пресету; server+externalConnection сохранены.
        for module in GUEST_MODULES:
            mdo_path = (
                ROOT / "edt/benchmark/src/CommonModules" / module
                / f"{module}.mdo"
            )
            root = ET.parse(mdo_path).getroot()
            self.assertEqual(
                root.findtext("clientManagedApplication"), "false", module)
            self.assertEqual(
                root.findtext("clientOrdinaryApplication"), "true", module)
            self.assertEqual(root.findtext("server"), "true", module)
            self.assertEqual(
                root.findtext("externalConnection"), "true", module)

    def test_export_adds_saved_guest_block_only(self) -> None:
        body = function_body(self.runner, "СформироватьJSONПрогона")
        self.assertIn("ПрочитатьДиагностикуГостяПрогона(", body)
        self.assertIn('Вставить("ДиагностикаГостя", ЧтениеГостя.Блок)', body)
        self.assertIn("ЕстьГостевойБлок", body)
        self.assertIn("ВызватьИсключение", body,
                      "невалидный сохранённый блок прерывает экспорт, "
                      "а не теряется молча")

    def test_json_serializer_writes_undefined_as_null(self) -> None:
        body = function_body(self.runner, "ЗначениеВJSON")
        null_at = body.index("Значение = Неопределено")
        self.assertLess(null_at, body.index("ТипЗначения = ТипЗнч"))
        self.assertIn('"null"', body[null_at:])

    def test_import_rejects_guest_block_before_writing_rows(self) -> None:
        body = function_body(self.runner, "ЗагрузитьПрогонИзJSON")
        parse_at = body.index("РазобратьДиагностикуГостяИзОбмена(")
        first_write_at = body.index("МенеджерЗаписи.Записать(Истина)")
        self.assertLess(parse_at, first_write_at,
                        "разбор гостевого блока обязан идти до записи строк")
        self.assertIn("ПодлежитОтклонениюПриИмпорте", body)
        self.assertIn("Импорт отклонён для гостевого блока", body)
        save_at = body.index("СохранитьДиагностикуГостяИзОбмена(")
        self.assertLess(first_write_at, save_at,
                        "сохранение блока — после записи строк")
        self.assertIn("ОткатитьИмпортПрогона(", body,
                      "отказ сохранения откатывает написанное целиком")
        self.assertIn("СоздатьДокументИмпортаГостя(", body)

    def test_after_run_assembly_hooks_normal_and_stop_paths(self) -> None:
        self.assertEqual(
            self.runner.count(
                "ЗафиксироватьДиагностикуГостяПослеПрогона(Итог,"), 2,
            "сборка подключена в штатном завершении и в завершении по стопу")
        body = procedure_body(
            self.runner, "ЗафиксироватьДиагностикуГостяПослеПрогона")
        for call in (
            "ПолучитьПаспортСредыПоВходу(",
            "ОпределитьРежимИБ()",
            "ПолучитьКаталог()",
            "СформироватьВыводПоФактам(",
            'ПолучитьПрофиль("guest-fast-single")',
            "СформироватьПланДиагностики(",
            "СформироватьЗаключение(",
            "СформироватьСравнениеПрогонаПоID(",
            "СохранитьДиагностикуГостяПрогона(",
        ):
            self.assertIn(call, body, call)
        for section in (
            'Вставить("Паспорт", Паспорт)',
            'Вставить("Наблюдения", Наблюдения)',
            'Вставить("Выводы", Выводы)',
            'Вставить("Сравнение", СравнениеСырьё)',
            'Вставить("ПланДиагностики", ПланДиагностики)',
        ):
            self.assertIn(section, body, section)
        self.assertIn('"Остановлен пользователем", Результаты, Сводка);',
                      self.runner)

    def test_no_invented_context_flags_or_heavy_autostart(self) -> None:
        body = procedure_body(
            self.runner, "ЗафиксироватьДиагностикуГостяПослеПрогона")
        # P0: Native выводится только из строк ПаспортаСистем этого прогона;
        # фон и клиент-вызовы по-прежнему не выдумываются.
        for invented in (
            'ВходПаспорта.Вставить("ФоновыеЗаданияДоступны"',
            'ВходПаспорта.Вставить("КлиентскиеВызовыДоступны"',
        ):
            self.assertNotIn(invented, body, invented)
        self.assertIn("РегистрСведений.ПаспортаСистем", body)
        self.assertIn('ВходПаспорта.Вставить("NativeAPIСерверДоступна", Истина)', body)
        self.assertIn('ВходПаспорта.Вставить("NativeAPIКлиентДоступна", Истина)', body)
        self.assertIn("ПолучитьИнтервалыПопытокПрогона(", body)
        # Лестница предела - единственный явный вызов 06/07 в раннере и
        # находится после сборки блока; запреты ниже - про гостевую сборку
        # и автостарт, поэтому регион обрезан началом лестницы.
        ladder_at = self.runner.index(
            "// Лестница предела нагрузки (задача 13")
        guest_region = self.runner[
            self.runner.index("Функция ЗначениеПоляГостяРаннера("):ladder_at]
        for banned in (
            "БенчмаркИсполнительНагрузки.",
            "БенчмаркПределНагрузки.",
            "БенчмаркВлияниеНагрузок.",
            "ФоновыеЗадания.Выполнить",
            "guest-mixed",
            "guest-posting",
            "guest-posting\"",
        ):
            self.assertNotIn(banned, guest_region, banned)
        self.assertNotIn('Вставить("ПределНагрузки"', body)
        self.assertNotIn('Вставить("Матрица"', body)
        self.assertNotIn('Вставить("ПаспортКлиентскогоКонтроля"', body)

    def test_adapter_takes_only_facts_of_result_rows(self) -> None:
        body = function_body(self.runner, "НаблюденияГостяИзРезультатов")
        for fact in (
            "ПолучитьКодМетодикиДляПоказателя(",
            "ПолучитьКодМетрикиДляПоказателя(",
            '"Значение", ЗначениеЧислом',
            '"Бюджет", БюджетЧислом',
            "ИнтервалИзСтрокиРезультата(СтрокаРезультата)",
            "МестоИсполненияГостяПоКоду(КодПробы,",
            '"НомерПовтора", 0',
        ):
            self.assertIn(fact, body, fact)
        self.assertNotIn("ТекущаяУниверсальнаяДата()", body,
                         "момент пробы из строки не выдумывается сейчас")
        self.assertNotIn('"ДатаПрогона"', body,
                         "одиночная дата прогона — не интервал пробы (P0)")

    def test_interrupted_conclusions_enriched_with_limitations(self) -> None:
        # D1 (фикс 13-1): статика обогащения выводов прерванного прогона
        # в раннере. Живой прогон здесь не выполнялся.
        helper = function_body(
            self.runner, "ОбогатитьОграниченияВыводовПрерванногоПрогона")
        self.assertIn('СтатусПрогона <> "Частично завершён"', helper)
        self.assertIn('СтатусПрогона <> "Остановлен пользователем"', helper)
        guard_at = helper.index("Возврат 0;")
        loop_at = helper.index("Для Каждого Вывод Из Выводы Цикл")
        self.assertLess(guard_at, loop_at,
                        "обогащение только для статусов валидатора 05")
        self.assertIn('"Противоречия"', helper)
        self.assertIn("ОграниченияАдаптации", helper)
        self.assertIn('"Вывод по прерванному прогону: "', helper)
        self.assertIn('"ограничения не предъявлены вызывающим"', helper)
        self.assertIn("СуществующиеОграничения.Количество() > 0", helper,
                      "существующий непустой Ограничения не трогается")
        assembly = procedure_body(
            self.runner, "ЗафиксироватьДиагностикуГостяПослеПрогона")
        enrich_at = assembly.index(
            "ОбогатитьОграниченияВыводовПрерванногоПрогона(")
        self.assertLess(
            enrich_at,
            assembly.index("СформироватьПланДиагностики("))
        self.assertLess(
            enrich_at, assembly.index("СохранитьДиагностикуГостяПрогона("),
            "обогащение обязано идти до сохранения блока")

    def test_profile_source_wording_is_honest(self) -> None:
        # D3: снимок в сборке не парсится — источник профиля не должен
        # утверждать обратное.
        self.assertIn(
            "Код профиля фактического плана документа "
            "(baseline при создании ", self.runner)
        self.assertIn("снимок в сборке не парсится", self.runner)
        self.assertNotIn(
            "СнимокПлана документа ПрогонИспытаний (profile=baseline)",
            self.runner)

    def test_import_failure_cause_and_empty_start_not_fabricated(self) -> None:
        # D4 (статика): причина создания оболочки доходит до отказа,
        # пустое НачалоUtc не подменяется текущим моментом.
        body = function_body(self.runner, "ЗагрузитьПрогонИзJSON")
        self.assertIn(
            "ПричинаСозданияДокументаИмпорта = ОписаниеОшибки();", body)
        self.assertIn("причина создания документа: ", body)
        self.assertIn('Результат.Вставить("Ограничение", "");', body)
        self.assertIn("* Ограничение - Строка -", self.runner)
        self.assertIn("НачалоUtc в обмене пуст", body)
        self.assertIn("не фабрикуется", body)
        shell = function_body(self.runner, "СоздатьДокументИмпортаГостя")
        self.assertNotIn("ТекущаяУниверсальнаяДата()", shell,
                         "пустое начало нельзя фабриковать «сейчас»")
        self.assertIn("ИмеетНачалоОбмена", shell)
        self.assertIn("'00010101'", shell)
        self.assertIn(
            "ДокументОбъект.ДатаНачалаUTC = ДатаНачалаИмпорта;", shell)

    def test_tx_tail_adapter_restores_repeats_from_details(self) -> None:
        # TX-хвост (13-4): статика разбора tx_repeat_data формата
        # СводкаПовторовTX в адаптере и парсере раннера.
        adapter = function_body(
            self.runner, "НаблюденияГостяИзРезультатов")
        for needle in (
            '"TX_SPLIT_COMMIT"', '"TX_BATCH_COMMIT"',
            '"tx-059"', '"tx-060"', '"ИсточникТаймера"',
            '"ФактическийОбъём"', '"work_records"',
            "не восстановлены",
        ):
            self.assertIn(needle, adapter, needle)
        parser = function_body(
            self.runner, "РазобратьПовторыTXИзДеталей")
        for needle in (
            '"tx_repeat_data"', '"|"', '":"',
            '"НомерПовтора"', '"ДлительностьМс"',
        ):
            self.assertIn(needle, parser, needle)
        self.assertIn(
            "НаблюденияГостяИзРезультатов(Результаты,",
            procedure_body(
                self.runner, "ЗафиксироватьДиагностикуГостяПослеПрогона"))
        self.assertIn("ИдентификаторПрогона, Ограничения, Паспорт);", self.runner)
        self.assertIn('НаблюдениеПовтора.Вставить("НачалоUtc", "");', adapter)
        self.assertIn('НаблюдениеПовтора.Вставить("КонецUtc", "");', adapter)

    def test_guest13_live_module_registered_wiring(self) -> None:
        module_dir = (
            ROOT / "edt/BenchmarkTests/src/CommonModules"
            / "Тест_Гость13_Проводка")
        source = (module_dir / "Module.bsl").read_text(encoding="utf-8")
        self.assertEqual(
            source.count(
                '.ДобавитьСерверныйТест("Тест_Гость13_Проводка")'), 1)
        self.assertEqual(
            source.count(
                '.ДобавитьСерверныйТест("Тест_Гость13_ЛестницаПределаЖивая")'),
            1)
        self.assertEqual(
            source.count(
                '.ДобавитьСерверныйТест('
                '"Тест_Гость13_ФоновыйПрогонСохраняетБлок")'),
            1)
        for pattern in (
            "Обработки.ЗапускБенчмарка.ВыполнитьПрогон(",
            "ДиагностикаГостяJSON",
            "ПрочитатьДиагностикуГостяПрогона(",
            "ВалидироватьДиагностикуГостя(",
            '"ПланДиагностики"',
            "ВыполнитьЛестницуПределаГостя(",
            '"DB_POINT"',
            "ОпределитьРежимИБ()",
            '"ПределНагрузки"',
            "ПропущенныеСтупени",
            "ПодготовитьДокументФоновогоПрогона(",
            "БенчмаркРаннер.ВыполнитьПрогонВФоне",
            "ДиагностикаГостяJSON",
            "ОпределитьИтогПостановкиФоновогоПрогона(",
            "ДедлайнОпросаМс",
            "ТекущаяУниверсальнаяДатаВМиллисекундах()",
            "ДокументХвоста",
            "ДиагностикаГостяОшибка",
            'ЧислоПовторов", 20',
        ):
            self.assertIn(pattern, source, pattern)
        mdo = ET.parse(module_dir / "Тест_Гость13_Проводка.mdo").getroot()
        self.assertEqual(
            mdo.get("uuid"), "60000001-0000-4000-8000-000000000111")
        uuids = []
        for candidate in (
                ROOT / "edt/BenchmarkTests/src/CommonModules").glob(
                    "*/*.mdo"):
            uuids.append(
                ET.parse(candidate).getroot().get("uuid"))
        self.assertEqual(len(uuids), len(set(uuids)),
                         "uuid тест-модулей BenchmarkTests уникальны")
        config_text = (
            ROOT / "edt/BenchmarkTests/src/Configuration/Configuration.mdo"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "<commonModules>CommonModule.Тест_Гость13_Проводка"
            "</commonModules>", config_text)
        yaxunit = json.loads(
            (ROOT / "tools/yaxunit.json").read_text(encoding="utf-8"))
        self.assertIn(
            "Тест_Гость13_Проводка", yaxunit["filter"]["modules"])
        expected = sum(
            len(re.findall(
                r"Добавить(?:Серверный|Клиентский)Тест\(",
                (ROOT / "edt/BenchmarkTests/src/CommonModules" / module
                 / "Module.bsl").read_text(encoding="utf-8")))
            for module in yaxunit["filter"]["modules"])
        script = (ROOT / "tools/scripts/build-and-test.sh").read_text(
            encoding="utf-8")
        self.assertIn(f'"${{MIN_YAXUNIT_TESTS:-{expected}}}"', script,
                      "порог MIN_YAXUNIT_TESTS совпадает с числом "
                      "зарегистрированных тестов на диске")

    def test_ladder_explicit_function_contracts(self) -> None:
        # Лестница предела (статика; НЕ живой прогон):
        # явная серверная функция после сборки блока - предусловие блока
        # до нагрузки, удвоение не выше лимита, стоп/бюджет между
        # ступенями, ступень исполнителя с её ИдентификаторШага и тем же
        # ИдентификаторПрогона, Ступень 02 как есть, граница 07 и раздел
        # ПределНагрузки в блоке тем же сохранением 05.
        ladder = function_body(
            self.runner, "ВыполнитьЛестницуПределаГостя")
        for needle in (
            "ПрочитатьДиагностикуГостяПрогона(",
            "НетГостевогоБлока",
            "ПределЧислаЗаданийПрофиля",
            "ТекущиеРаботники = ТекущиеРаботники * 2",
            "ПланРаботников.Добавить(ЛимитЗаданий)",
            "СформироватьПланЛестницы(",
            "ЧислоУточненийМаксимум",
            "МинимумПовторовПограничнойСтупени",
            "ПовторПограничной",
            "РезервФинальногоРасчетаСек",
            "ПопыткиПоКандидатам",
            "ОтказанныеКандидаты",
            "ЧислоГодныхПовторовСтупени(",
            "ВыбратьТочкуУточненияЛестницы(",
            "ОстановленаПоФлагу",
            "ПревышенБюджетВремени",
            "ДедлайнЛестницыМс",
            "ПропущенныеСтупени",
            "ОтказДопуска",
            "СтупеньПослеСнятия",
            "НайтиГраницуНагрузки(",
            'БлокПрогона.Вставить("ПределНагрузки", РазделПредела)',
            "СохранитьДиагностикуГостяПрогона(",
            "ОшибкаСохраненияРаздела",
        ):
            self.assertIn(needle, ladder, needle)
        self.assertLess(
            ladder.index("ПрочитатьДиагностикуГостяПрогона("),
            ladder.index("ИсполнитьСтупеньЛестницыСФиксацией("),
            "блок проверяется до запуска нагрузки")
        self.assertLess(
            ladder.index('Вставить("ПределНагрузки", РазделПредела)'),
            ladder.index("СохранитьДиагностикуГостяПрогона("),
            "раздел вставляется до сохранения блока тем же путём 05")
        self.assertLess(
            ladder.index("НайтиГраницуНагрузки("),
            ladder.index('Вставить("ПределНагрузки", РазделПредела)'))

        step_call = function_body(self.runner, "ИсполнитьСтупеньЛестницы")
        for needle in (
            "БенчмаркИсполнительНагрузки.ЗапуститьСтупень(",
            '"ИдентификаторПрогона"',
            '"ИдентификаторШага"',
            "СнимокДляСтупениЛестницы(",
            "ПределСтупениСекунд",
        ):
            self.assertIn(needle, step_call, needle)
        gated = function_body(
            self.runner, "ИсполнитьСтупеньЛестницыСФиксацией")
        for needle in (
            "НуженОстановЛестницы(",
            "ОстатокДляСтупениСек < ОкноСтупениСекунд",
            "РезервСекунд",
            "меньше допустимого",
            "ОстатокСекунд",
            "ЧислоПовторовСтупениВРяду(РядСтупеней, РаботникиСтупени) + 1",
        ):
            self.assertIn(needle, gated, needle)
        clone = function_body(self.runner, "СнимокДляСтупениЛестницы")
        self.assertIn("СформироватьСнимокПлана(", clone,
                      "снимок ступени пересобирает владелец 04")
        self.assertNotIn("ОтпечатокПолейСравнения", clone,
                         "отпечаток раннер руками не пересчитывает")
        self.assertIn(
            "ЧислоПовторовСтупениВРяду(",
            function_body(self.runner, "ВыбратьТочкуУточненияЛестницы"))
        self.assertIn(
            "РассчитатьТочкуУточнения(",
            function_body(self.runner, "ВыбратьТочкуУточненияЛестницы"))
        good_counter = function_body(
            self.runner, "ЧислоГодныхПовторовСтупени")
        self.assertIn("КлассифицироватьПовторСтупени(", good_counter,
                      "доводка считает годные повторы по классификации 07")
        self.assertIn('"ГоденДляГраницы"', good_counter)
        self.assertIn('"ЧислоПрогревов"',
                      function_body(self.runner, "ИсполнитьСтупеньЛестницы"),
                      "ступень получает прогревы (02 исключает Фазу Прогрев)")
        # Фактическое время раздела считается после финального расчёта 07.
        final_boundary_at = ladder.rindex(
            "Граница = БенчмаркПределНагрузки.НайтиГраницуНагрузки(")
        self.assertLess(
            final_boundary_at,
            ladder.index(
                "ФактическоеВремяСекунд = (ТекущаяУниверсальнаяДатаВМиллисекундах()",
                final_boundary_at))
        repeat = function_body(self.runner, "ПовторЛестницыИзСтупени")
        self.assertIn('"Ступень"', repeat,
                      "Ступень 02 берётся из результата исполнителя как есть")
        self.assertIn('"ПослеСнятия"', repeat)
        self.assertIn('"ladder-after-w"', repeat,
                      "ID повтора включает ступень и порядковый номер")
        self.assertIn('"-r" + Строка(НомерПовтора)', repeat)
        ladder_region = self.runner[
            self.runner.index("Функция ВыполнитьЛестницуПределаГостя("):]
        self.assertNotIn("РассчитатьСтупень", ladder_region,
                         "ступень 02 раннер не пересчитывает")
        assembly = procedure_body(
            self.runner, "ЗафиксироватьДиагностикуГостяПослеПрогона")
        self.assertNotIn("ВыполнитьЛестницуПределаГостя", assembly,
                         "лестница не запускается автоматически сборкой")
        self.assertNotIn('Вставить("ПределНагрузки"', assembly)

        # Фоновое завершение (GUI-дефект guest2): вход задания гарантирует
        # блок единственной существующей фиксацией в обоих исходах;
        # второй копии сборки блока нет.
        background = procedure_body(self.runner, "ВыполнитьПрогонВФоне")
        self.assertGreaterEqual(
            background.count("ГарантироватьГостевойБлокФоновогоПрогона("), 2,
            "гарантия после основного и после исключения фонового входа")
        guarantee = function_body(
            self.runner, "ГарантироватьГостевойБлокФоновогоПрогона")
        for needle in (
            "ПрочитатьДиагностикуГостяПрогона(",
            "ЗафиксироватьДиагностикуГостяПослеПрогона(ИтогФиксации,",
            "СтрокиРезультатовИзТаблицы(",
            "ДописатьПричинуЗавершенияДокумента(",
            "Гостевой блок фонового прогона не сохранён: ",
            "Ошибка гарантии гостевого блока фонового прогона: ",
            # М1: успешная запись причины очищает Ошибка возврата,
            # иначе вызывающий допишет ту же причину второй раз.
            'РезультатГарантии.Ошибка = "";',
        ):
            self.assertIn(needle, guarantee, needle)
        # D1: склейка сохраняет первичную причину документа дословно.
        glue = function_body(
            self.runner, "ДописатьПричинуЗавершенияДокумента")
        for needle in (
            "ДокументПрогона.ПричинаЗавершения",
            'ПервичнаяПричина + " | " +',
            "Записано",
        ):
            self.assertIn(needle, glue, needle)
        # D2: возврат гаранта в ветви исключения не игнорируется.
        self.assertIn("РезультатГарантииФона.Ошибка", background)
        # Инвариант: терминальный статус - только после гаранта
        # (фиксация или явная причина), во всех ветвях фона.
        self.assertLess(
            background.index("ГарантироватьГостевойБлокФоновогоПрогона("),
            background.index("ЗавершитьПрогон("))
        self.assertIn("СтатусПрогонаЯвный", guarantee)
        comparison = function_body(
            self.runner, "ВыполнитьПрогонСравненияВФоне")
        self.assertNotIn("ЗавершитьПрогон(", comparison,
                         "сравнение не пишет терминальный статус само")
        # Тест без маскирующего ожидания JSON после терминального статуса.
        live_source = (
            ROOT / "edt/BenchmarkTests/src/CommonModules"
            / "Тест_Гость13_Проводка" / "Module.bsl"
        ).read_text(encoding="utf-8")
        self.assertIn("Инвариант терминального статуса нарушен ",
                      live_source)
        self.assertNotIn("Ждём непустого JSON", live_source)
        self.assertNotIn("ДлинаJSON", live_source)
        # GUI-гонка: терминальный статус документа пишется ПОСЛЕ гостевой
        # фиксации (хвост формы 027/078 стартует по терминальному статусу
        # и пишет тот же документ).
        full_run = function_body(self.runner, "ВыполнитьПолныйПрогон")
        self.assertLess(
            full_run.index("ЗафиксироватьДиагностикуГостяПослеПрогона(Итог,"),
            full_run.index("ЗавершитьПрогон(СсылкаНаПрогон, СтатусПрогона)"))
        stop_run = function_body(self.runner, "ЗавершитьПрогонПоСтопу")
        self.assertLess(
            stop_run.index("ЗафиксироватьДиагностикуГостяПослеПрогона(Итог,"),
            stop_run.index("ЗавершитьПрогон(СсылкаНаПрогон,"))
        # Отказ фиксации обязан попадать в реквизит ДиагностикаГостяОшибка.
        self.assertIn("ДиагностикаГостяОшибка", self.runner)
        self.assertIn(
            "ЗаписатьОшибкуДиагностикиГостя(СсылкаНаПрогон,",
            procedure_body(self.runner, "ЗафиксироватьДиагностикуГостяПослеПрогона"))
        self.assertLess(
            guarantee.index("ПрочитатьДиагностикуГостяПрогона("),
            guarantee.index("ЗафиксироватьДиагностикуГостяПослеПрогона("),
            "повторная фиксация только при фактически отсутствующем блоке")

    def test_p0_intervals_restored_only_from_saved_marks(self) -> None:
        # P0 (статика; НЕ живой прогон):
        # метки рождения строки, чтение ПопыткиПроб, место по паспорту/
        # классификатору без хардкода.
        birth = procedure_body(self.runner, "ДобавитьЗаписьПрогона")
        self.assertIn('Вставить("ДатаНачалаUTC", НачалоПопыткиUTC)', birth)
        self.assertIn('Вставить("ДатаЗавершенияUTC", КонецПопыткиUTC)', birth)
        self.assertIn("СохранитьИтогПоказателя(", birth)

        storage_path = (
            ROOT / "edt/benchmark/src/CommonModules"
            / "БенчмаркХранилищеПрогонов" / "Module.bsl")
        storage = storage_path.read_text(encoding="utf-8")
        reader = function_body(storage, "ПолучитьИнтервалыПопытокПрогона")
        self.assertIn("Экспорт", reader.split("\n")[0]
                      if "\n" in reader else reader)
        for fact in ("ПопыткиПроб.ДатаНачалаUTC", "ПопыткиПроб.ДатаЗавершенияUTC",
                     "ПопыткиПроб.Прогон = &Прогон"):
            self.assertIn(fact, reader, fact)

        interval_helper = function_body(
            self.runner, "ИнтервалИзСтрокиРезультата")
        for field in ('"НачалоUtc"', '"ДатаНачалаUTC"',
                      '"ДатаНачалаТекущейПробы"', '"ИсточникИнтервала"',
                      "ПопыткиПробОгибающая"):
            self.assertIn(field, interval_helper, field)
        self.assertNotIn('"ДатаПрогона"', interval_helper)
        self.assertNotIn("ТекущаяУниверсальнаяДата()", interval_helper)

        place_helper = function_body(
            self.runner, "МестоИсполненияГостяПоКоду")
        self.assertIn("ПолучитьКартуКлассификации", self.runner)
        self.assertIn('"неизвестно"', place_helper)
        adapter = function_body(self.runner, "НаблюденияГостяИзРезультатов")
        self.assertNotIn('Вставить("МестоИсполнения", "сервер 1С")', adapter)

        assembly = procedure_body(
            self.runner, "ЗафиксироватьДиагностикуГостяПослеПрогона")
        self.assertNotIn("НачалоUtc/КонецUtc наблюдений пусты", assembly)
        self.assertIn("ПопыткиПробОгибающая", assembly)
        # Регрессия validate-edt: ветка «строка уже с меткой» закрыта КонецЕсли
        # до следующего оператора цикла обогащения.
        self.assertIn(
            "Продолжить;\n" + "\t" * 4 + "КонецЕсли;\n"
            + "\t" * 4 + "КодСтрокиОбогащения", assembly)

    def test_autostep_allowlist_and_rebuild_wiring(self) -> None:
        # P1 автошаг (статика; НЕ живой прогон):
        # один разрешённый шаг плана 09 исполняется существующим
        # БенчмаркДиагностикиBSL.ВыполнитьПоКоду, строки пишутся тем же
        # ДобавитьЗаписьПрогона, блок пересобирается и сохраняется один
        # раз финальной версией; ошибка шага путь не ломает.
        helper = function_body(
            self.runner, "ИсполнитьРазрешённыйАвтошагГостя")
        for needle in (
            '"План"',
            'GUEST-FAST-SINGLE',
            '"Отменяемый"',
            '"ПредельноеВремяСекунд"',
            '"Доступно"',
            '"BACKGROUND_QUEUE"',
            '"TX_LOCK_KEY"',
            '"TX_LOCK_WIDTH"',
            '"REGISTER_CONTENTION"',
            '"RPHOST_SKEW"',
            'СтрДлина(КодВерх) > 20',
            'уже есть в строках прогона',
            'НуженОстановПрогона(',
            'БенчмаркДиагностикиBSL.ВыполнитьПоКоду(КодВерх)',
            'ДобавитьЗаписьПрогона(Результаты, КонтекстАвтошага, '
            'ДанныеАвтошага)',
            'КонтекстАвтошага.ДатаНачалаТекущейПробы',
            'Подготовленный.НачалоАвтошага',
            'автошаг не исполнён: ',
            'Автошаг исполнён: ',
            # D3 статус-гейт
            'СокрЛП(Строка(СтатусПрогона)) <> "Завершён"',
            # D6 явный TX-запрет по префиксу
            'СтрНайти(КодВерх, "TX_") = 1',
            'парный механизм TX не подключён к автошагу',
            # D7 замкнутый allowlist на таблицу плана 09 + дубли
            'БенчмаркПланДиагностики.ПолучитьТаблицуКонтролей()',
            'allowlist замкнут на ПолучитьТаблицуКонтролей',
            'дубль кода ',
            ' внутри шага',
            # D5 суммарный лимит по шагу
            'НакопленоСекунд = НакопленоСекунд',
            'суммарное фактическое время кодов шага',
            # D1 откат записи вызывается из фазы записи
            'ОткатитьСтрокиАвтошага(',
            'ОТКАТ ЗАПИСАННЫХ СТРОК ШАГА НЕ ЗАВЕРШЁН',
            # D4 дословное ограничение бюджета
            'строки автошага без бюджета: ПоказателиПопыток по ним '
            'недействительны, факт — в РезультатахПрогонов',
        ):
            self.assertIn(needle, helper, needle)
        # TX-ядро (P1 пары): выделено из адресной пары без изменения её
        # поведения; автошаг R4 исполняет ТОЛЬКО пару через это ядро.
        core = function_body(self.runner, "ИсполнитьЯдроTXПары")
        for needle in (
            "ПрогретьTXПару(МассивТоваров, Склад, ЧислоЗаписей,",
            "ВыполнитьОдинПовторTXПары(МассивТоваров, Склад, ЧислоЗаписей,",
            "СводкаПовторовTX(КодSingle, НаименованиеSingle,",
            "СводкаПовторовTX(КодBatch, НаименованиеBatch,",
            "НуженОстановПрогона(",
            '"ДанныеSingle"',
            '"ПовторыBatch"',
        ):
            self.assertIn(needle, core, needle)
        self.assertEqual(core.count("ВыполнитьОдинПовторTXПары("), 1)
        self.assertEqual(core.count(
            "0, КоличествоПовторов, ЧислоЗаписей, 2"), 2,
            "обе сводки — медианы с 2 прогревами на сторону")
        self.assertNotIn("СоздатьПрогон", core,
                         "ядро не создаёт документ tx-triage")
        self.assertNotIn("ДобавитьЗаписьПрогона", core,
                         "ядро не пишет строки само")
        address = function_body(
            self.runner, "ВыполнитьАдреснуюПаруФиксации")
        for needle in (
            "ИсполнитьЯдроTXПары(Данные.Товары, Данные.Склады[0],",
            '"TX_TRIAGE_SINGLE", "Адресная проверка: одиночная фиксация"',
            '"TX_TRIAGE_BATCH", "Адресная проверка: групповая фиксация"',
            "ПовторыРаздельно = ЯдроПары.ПовторыSingle;",
            "ДанныеSingle = ЯдроПары.ДанныеSingle;",
            "СтатусSingle = СтатусАдресногоЗамераTX(",
            "tx-triage",
        ):
            self.assertIn(needle, address, needle)
        self.assertNotIn("ВыполнитьПоКоду", address)
        # Ветка R4 в автошаге: только пара таблицы 09, вывод TX_TRIAGE_*.
        for needle in (
            "КодыПарыR4",
            "ЭтоПараR4Кандидата",
            "Не ЭтоПараR4Кандидата",
            "коды вывода пары TX_TRIAGE_SINGLE/",
            'ИсполнитьЯдроTXПары(СправочникиПары.Товары,',
            '"TXAUTO_"',
            "Макс(2, Цел(15 * МасштабПары))",
            "КодыПодготовленных",
        ):
            self.assertIn(needle, helper, needle)
        adapter = function_body(
            self.runner, "НаблюденияГостяИзРезультатов")
        self.assertIn('"TX_TRIAGE_SINGLE"', adapter)
        self.assertIn('"TX_TRIAGE_BATCH"', adapter)
        # D1: откат точечно по ключам шага из всех регистров записи.
        rollback = function_body(self.runner, "ОткатитьСтрокиАвтошага")
        for needle in (
            'РегистрыСведений.РезультатыПрогонов.СоздатьМенеджерЗаписи()',
            'РегистрыСведений.ПопыткиПроб.СоздатьМенеджерЗаписи()',
            'РегистрыСведений.РядыИзмерений.СоздатьМенеджерЗаписи()',
            'РегистрыСведений.ПоказателиПопыток.СоздатьМенеджерЗаписи()',
            'ЗаписьРезультата.Удалить()',
            'ЗаписьПопытки.Удалить()',
            'ЗаписьПоказателя.Удалить()',
            'Результаты.Удалить(ИндексСтроки)',
            '"Проблемы"',
            'ПолучитьКодМетрикиДляПоказателя(КодВерх)',
        ):
            self.assertIn(needle, rollback, needle)
        # D4-расследование: бюджета в паспорте 01/каталоге нет.
        passport_text = (
            ROOT / "edt/benchmark/src/CommonModules"
            / "БенчмаркВозможностиСреды" / "Module.bsl"
        ).read_text(encoding="utf-8")
        self.assertNotIn(
            "Бюджет", function_body(passport_text, "ОпределитьПроверку"))
        catalog_body = function_body(
            (ROOT / "edt/benchmark/src/CommonModules"
             / "БенчмаркДиагностикиBSL" / "Module.bsl"
             ).read_text(encoding="utf-8"),
            "ПолучитьКаталог")
        self.assertNotIn("Бюджет", catalog_body)
        # Единственный исполнитель проб в автошаге — каталожный вызов;
        # второго исполнителя/нагрузки нет (TX-повторы главного цикла и
        # исполнитель 06 сюда не притянуты).
        self.assertEqual(helper.count("ВыполнитьПоКоду("), 1)
        for banned in (
            "ВыполнитьОдинПовторTXПары",
            "ПробаФиксацияТранзакции",
            "БенчмаркИсполнительНагрузки.",
            "БенчмаркПределНагрузки.",
            "БенчмаркВлияниеНагрузок.",
            "ФоновыеЗадания.Выполнить",
            "guest-mixed",
        ):
            self.assertNotIn(banned, helper, banned)
        # Staging: исполнение всех кодов раньше записи строк (частичной
        # записи при упавшем втором коде пары нет).
        # Обе ветки (парная R4 раньше в теле, одиночная — в Иначе)
        # готовят staging до единственной фазы записи.
        self.assertLess(helper.index("ВыполнитьПоКоду(КодВерх)"),
                        helper.index(
                            "ДобавитьЗаписьПрогона(Результаты, "
                            "КонтекстАвтошага, ДанныеАвтошага)"))
        self.assertLess(helper.index("Подготовленные.Добавить"),
                        helper.index(
                            "ДобавитьЗаписьПрогона(Результаты, "
                            "КонтекстАвтошага, ДанныеАвтошага)"))
        self.assertLess(helper.index("ИсполнитьЯдроTXПары(СправочникиПары"),
                        helper.index(
                            "ДобавитьЗаписьПрогона(Результаты, "
                            "КонтекстАвтошага, ДанныеАвтошага)"))

        assembly = procedure_body(
            self.runner, "ЗафиксироватьДиагностикуГостяПослеПрогона")
        # Блок пишется ОДИН раз финальной версией (первая сборка — только
        # для плана, промежуточного сохранения нет).
        self.assertEqual(
            assembly.count("СохранитьДиагностикуГостяПрогона("), 1)
        call_at = assembly.index("ИсполнитьРазрешённыйАвтошагГостя(")
        guard_at = assembly.index("Если Автошаг.Исполнён Тогда")
        self.assertLess(call_at, guard_at)
        # Пересборка только под успешным автошагом: адаптер повторно,
        # выводы 03, план 09 с ВыполненныеШаги, сравнение явной пары;
        # заключение 10 строится после (единственный его вызов ниже).
        for needle in (
            "НаблюденияГостяИзРезультатов(Результаты,",
            '"ВыполненныеШаги"',
            "ВыполненныеШагиПовтора.Добавить(Автошаг.ИдентификаторШага)",
            "СформироватьВыводПоФактам(",
        ):
            self.assertIn(needle, assembly[guard_at:], needle)
        self.assertEqual(assembly.count(
            "НаблюденияГостяИзРезультатов(Результаты,"), 2)
        self.assertEqual(assembly.count(
            "СформироватьПланДиагностики("), 2)
        self.assertEqual(assembly.count(
            "ОбогатитьОграниченияВыводовПрерванногоПрогона("), 2)
        self.assertGreaterEqual(assembly.count(
            "СформироватьСравнениеПрогонаПоID("), 2)
        self.assertLess(assembly.index("СформироватьПланДиагностики(",
                                       guard_at),
                        assembly.index("СформироватьЗаключение("))
        self.assertLess(assembly.index("СформироватьЗаключение("),
                        assembly.index("СохранитьДиагностикуГостяПрогона("))
        self.assertIn('"АвтошагИсполнён"', assembly)
        self.assertIn('"АвтошагПричина"', assembly)
        # D3: фактический статус сборки передаётся в автошаг.
        self.assertIn(
            'ИдентификаторПрогона, СтатусПрогона, Ограничения', assembly)
        # D2: пересборка (адаптер+03+09) целиком в Попытка со снимком
        # исходной сборки; исключение восстанавливает исходные
        # переменные, обрезает ограничения пересборки и называет
        # причину; блок после этого строится из исходной сборки, а
        # единственное сохранение по-прежнему одно (пин выше).
        snapshot_at = assembly.index("ИсходныеНаблюдения = Наблюдения;")
        rebuild_try_at = assembly.index("Попытка", snapshot_at)
        self.assertLess(snapshot_at, rebuild_try_at)
        for needle in (
            "Наблюдения = ИсходныеНаблюдения;",
            "Выводы = ИсходныеВыводы;",
            "ПланДиагностики = ИсходныйПланДиагностики;",
            "пересборка после автошага не выполнена: ",
            "СрезОграниченийДоПересборки",
        ):
            self.assertIn(needle, assembly[guard_at:], needle)
        self.assertLess(
            assembly.index("пересборка после автошага не выполнена: "),
            assembly.index("СохранитьДиагностикуГостяПрогона("))

        # Факты кода плана 09/каталога на диске: все коды таблицы R1..R7
        # — каталожные и влезают в ключ РезультатыПрогонов (20).
        catalog_text = (
            ROOT / "edt/benchmark/src/CommonModules"
            / "БенчмаркДиагностикиBSL" / "Module.bsl"
        ).read_text(encoding="utf-8")
        catalog_codes = {code for _num, code in re.findall(
            r'"(\d{3})\|([A-Z][A-Z0-9_]*)\|', catalog_text)}
        plan_text = (
            ROOT / "edt/benchmark/src/CommonModules"
            / "БенчмаркПланДиагностики" / "Module.bsl"
        ).read_text(encoding="utf-8")
        controls = function_body(plan_text, "ПолучитьТаблицуКонтролей")
        plan_codes = set()
        for chunk in re.findall(r'МассивИзСтрок\("([^"]+)"\)', controls):
            plan_codes.update(c.strip() for c in chunk.split(";") if c.strip())
        self.assertTrue(plan_codes)
        self.assertLessEqual(plan_codes, catalog_codes, plan_codes)
        for code in plan_codes:
            self.assertLessEqual(len(code), 20, code)
        self.assertIn("BACKGROUND_QUEUE", plan_codes)
        self.assertIn("TX_SINGLE_COMMIT", plan_codes)

    def test_tx_pair_stages_built_and_passed_to_03(self) -> None:
        # Ступени 02 для TX_TRIAGE-пары (статика; НЕ живой прогон): единая
        # точка из наблюдений адаптера на первой сборке и пересборке,
        # Ступени в блоке; нет пары — пустые массивы как раньше.
        helper = function_body(
            self.runner, "СтупениИСравнениеTXПарыИзНаблюдений")
        for needle in (
            "БенчмаркСтатистикаНагрузки.РассчитатьСтупень(",
            "БенчмаркСтатистикаНагрузки.СравнитьСтупени(",
            '"TX_TRIAGE_SINGLE"',
            '"TX_TRIAGE_BATCH"',
            "НомерПовтораНаблюдения < 1",
            "СуммаДлительностейSingle / 1000",
            "СуммаДлительностейBatch / 1000",
            '"РольA"',
            '"РольБ"',
            '"ИдентификаторСтупениA"',
            '"ИдентификаторСтупениБ"',
            "повторы только одной стороны",
        ):
            self.assertIn(needle, helper, needle)

        assembly = procedure_body(
            self.runner, "ЗафиксироватьДиагностикуГостяПослеПрогона")
        self.assertEqual(
            assembly.count("СтупениИСравнениеTXПарыИзНаблюдений("), 2,
            "первая сборка и пересборка после автошага")
        for needle in (
            'Вход03.Вставить("Ступени", Ступени)',
            'Вход03.Вставить("СравненияСтупеней", СравненияСтупеней)',
            'Вход03Повтор.Вставить("Ступени", Ступени)',
            'Блок.Вставить("Ступени", Ступени)',
            "Ступени TX-пары не построены: ",
            "Ступени TX-пары после автошага ",
            'Вход03.Вставить("Контроли", Новый Массив)',
        ):
            self.assertIn(needle, assembly, needle)
        self.assertNotIn('Вход03.Вставить("Ступени", Новый Массив)',
                         assembly)
        self.assertNotIn('Блок.Вставить("Ступени", Новый Массив)', assembly)
        first_call = assembly.index("СтупениИСравнениеTXПарыИзНаблюдений(")
        self.assertLess(first_call, assembly.index(
            "СформироватьВыводПоФактам("))
        guard_at = assembly.index("Если Автошаг.Исполнён Тогда")
        rebuild_call = assembly.index(
            "СтупениИСравнениеTXПарыИзНаблюдений(", guard_at)
        self.assertLess(rebuild_call, assembly.index(
            "СформироватьВыводПоФактам(", guard_at))
        self.assertLess(rebuild_call, assembly.index(
            "СохранитьДиагностикуГостяПрогона("))

    def test_run_button_dispatches_to_form_handler(self) -> None:
        form = ET.parse(FORM_PATH).getroot()
        buttons = form.findall(".//items[name='КнопкаВыполнитьПрогон']")
        self.assertEqual(len(buttons), 1)
        self.assertEqual(buttons[0].findtext("commandName"), "Form.Command.ВыполнитьПрогон")
        commands = form.findall("./formCommands[name='ВыполнитьПрогон']")
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0].findtext("action/handler/name"), "ВыполнитьПрогон")
        self.assertRegex(executable_bsl(FORM_MODULE_PATH),
                         r"Процедура ВыполнитьПрогон\s*\(\s*Команда\s*\) Экспорт\b")

    def test_form_calls_runner_in_background_and_synchronously(self) -> None:
        module = executable_bsl(FORM_MODULE_PATH)
        handler = procedure_body(module, "ВыполнитьПрогон")
        self.assertRegex(handler, r"ЗапуститьПрогонВФонеНаСервере\s*\(\s*ИдентификаторПрогона\s*\)")
        background = function_body(module, "ЗапуститьПрогонВФонеНаСервере")
        self.assertRegex(background, r'ФоновыеЗадания\.Выполнить\s*\(\s*'
                                     r'"БенчмаркРаннер\.ВыполнитьПрогонВФоне"\s*,')
        self.assertRegex(handler, r"Если Команда\s*=\s*Неопределено Тогда\s+"
                                  r"ВыполнитьПрогонСинхронно\s*\(\s*\)\s*;\s*Возврат\b")
        sync = procedure_body(module, "ВыполнитьПрогонСинхронно")
        self.assertRegex(sync, r"ВыполнитьПрогонНаСервере\s*\(\s*\)")
        server = procedure_body(module, "ВыполнитьПрогонНаСервере")
        self.assertRegex(server, r"БенчмаркРаннер\.ВыполнитьПолныйПрогонСИзменением\s*\(")

    def test_manager_exports_run_and_forwards_id_and_scale(self) -> None:
        manager = function_body(executable_bsl(MANAGER_PATH), "ВыполнитьПрогон")
        self.assertRegex(manager, r'\(\s*Знач ИдентификаторПрогона\s*=\s*""\s*,\s*'
                                  r'Знач Масштаб\s*=\s*1\s*\) Экспорт\b')
        self.assertRegex(manager, r"Возврат БенчмаркРаннер\.ВыполнитьПолныйПрогон\s*\("
                                  r"\s*ИдентификаторПрогона\s*,\s*Масштаб\s*\)")


if __name__ == "__main__":
    unittest.main()
