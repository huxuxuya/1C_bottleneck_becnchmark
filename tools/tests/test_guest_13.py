"""Статические контракты интеграции гостевой диагностики (задача 13, волна 1).

Проверяется только проводка этой волны: реквизит ДиагностикаГостяJSON
документа ПрогонИспытаний (спека 05), пресеты типов общих модулей 01-10,
экспорт/импорт гостевого блока в БенчмаркРаннер и сборка блока после
обычного прогона без автоматического запуска тяжёлого и нагрузки.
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
        self.assertEqual(len(uuids), 22,
                         "20 прежних + ДиагностикаГостяJSON + ДиагностикаГостяОшибка")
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
        # D1 (фикс 13-1): статика обогащения в раннере + честно помеченная
        # статическая симуляция правил валидатора 05 на полях вывода.
        # Живой прогон здесь не выполнялся.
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

        # Статическая симуляция (НЕ живой прогон): зеркало двух правил —
        # обогащения раннера и прерывистой ветки валидатора 05
        # (БенчмаркИсторияНагрузка:334-343: высокая уверенность запрещена,
        # Ограничения обязаны быть непустым массивом).
        def simulate_enrich(conclusions, status, adaptation):
            if status not in ("Частично завершён",
                              "Остановлен пользователем"):
                return conclusions
            for conclusion in conclusions:
                existing = conclusion.get("Ограничения")
                if isinstance(existing, list) and existing:
                    continue
                new = [t for t in conclusion.get("Противоречия", [])
                       if str(t).strip()]
                new += [t for t in adaptation if str(t).strip()]
                if not new:
                    new = ["Вывод по прерванному прогону: "
                           "ограничения не предъявлены вызывающим"]
                conclusion["Ограничения"] = new
            return conclusions

        def validator05_errors(conclusions, status):
            errors = []
            if status in ("Частично завершён", "Остановлен пользователем"):
                for conclusion in conclusions:
                    if str(conclusion.get(
                            "УверенностьЛокализации", "")
                    ).strip().upper() == "ВЫСОКАЯ":
                        errors.append("высокая уверенность")
                    limitations = conclusion.get("Ограничения")
                    if (not isinstance(limitations, list)
                            or len(limitations) == 0):
                        errors.append("пустые ограничения")
            return errors

        # Базовое воспроизведение D1: без обогащения валидатор отклоняет.
        raw = [{"Противоречия": ["Прогон прерван: уверенность снижена"],
                "УверенностьЛокализации": "Средняя"}]
        self.assertTrue(
            validator05_errors(raw, "Остановлен пользователем"))
        enriched = simulate_enrich(
            [dict(raw[0])], "Остановлен пользователем",
            ["ограничение адаптации"])
        self.assertEqual(
            enriched[0]["Ограничения"],
            ["Прогон прерван: уверенность снижена", "ограничение адаптации"])
        self.assertEqual(
            validator05_errors(enriched, "Остановлен пользователем"), [])
        # Нет источников — одна честная запись вместо пустого списка.
        fallback = simulate_enrich(
            [{"Противоречия": [], "УверенностьЛокализации": "Низкая"}],
            "Частично завершён", [])
        self.assertEqual(
            fallback[0]["Ограничения"],
            ["Вывод по прерванному прогону: "
             "ограничения не предъявлены вызывающим"])
        # Штатный статус не обогащается; существующий Ограничения цел.
        untouched = simulate_enrich(
            [{"Противоречия": ["x"]}], "Завершён", ["адаптация"])
        self.assertNotIn("Ограничения", untouched[0])
        preserved = simulate_enrich(
            [{"Ограничения": ["уже есть"], "Противоречия": ["новое"]}],
            "Остановлен пользователем", ["адаптация"])
        self.assertEqual(preserved[0]["Ограничения"], ["уже есть"])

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
        # СводкаПовторовTX + симуляция того же алгоритма разбора на
        # реальной строке Детали фикстуры full.json (не живой прогон).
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

        def parse_repeats(details: str):
            # Зеркало BSL-правил: сегмент до следующего ';', повторы через
            # '|', поля через ':', номера строго возрастают, числа целые.
            segment = ""
            marker = "tx_repeat_data="
            at = details.find(marker)
            if at < 0:
                return None
            rest = details[at + len(marker):]
            segment = rest.split(";", 1)[0].strip()
            if not segment:
                return None
            repeats = []
            previous = 0
            for fragment in segment.split("|"):
                parts = fragment.split(":")
                if len(parts) < 2:
                    return None
                try:
                    number = float(parts[0].replace(",", "."))
                    duration = float(parts[1].replace(",", "."))
                except ValueError:
                    return None
                if (number != int(number) or number <= 0
                        or number <= previous or duration < 0):
                    return None
                previous = number
                repeats.append((int(number), duration))
            return repeats or None

        def param_number(details: str, name: str):
            marker = name + "="
            at = details.find(marker)
            if at < 0:
                return None
            rest = details[at + len(marker):].split(";", 1)[0]
            try:
                return float(rest.replace(",", "."))
            except ValueError:
                return None

        fixture = json.loads(
            (ROOT / "benchmarks/fixtures/guest/full.json").read_text(
                encoding="utf-8"))
        rows = {r["КодПробы"]: r for r in fixture["Результаты"]
                if r["КодПробы"].startswith("TX_")}
        split_details = rows["TX_SPLIT_COMMIT"]["Детали"]
        self.assertEqual(
            parse_repeats(split_details),
            [(1, 42.0), (2, 38.0), (3, 47.0)])
        self.assertEqual(param_number(split_details, "work_records"), 15.0)
        batch_details = rows["TX_BATCH_COMMIT"]["Детали"]
        self.assertEqual(
            parse_repeats(batch_details),
            [(1, 27.0), (2, 24.0), (3, 29.0)])
        # Порча формата — fallback в агрегат, а не частичный разбор.
        for broken in (
            "",
            "work_records=15; planned_repeats=3",
            "tx_repeat_data=",
            "tx_repeat_data=1:42|bad",
            "tx_repeat_data=1:42|1:38",
            "tx_repeat_data=2:42|1:38",
            "tx_repeat_data=1:x",
            "tx_repeat_data=0:42",
        ):
            self.assertIsNone(parse_repeats(broken), broken)

    def test_guest13_live_module_registered_pin_221(self) -> None:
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
        self.assertEqual(expected, 221)
        script = (ROOT / "tools/scripts/build-and-test.sh").read_text(
            encoding="utf-8")
        self.assertIn(f'"${{MIN_YAXUNIT_TESTS:-{expected}}}"', script)

    def test_ladder_explicit_function_contracts(self) -> None:
        # Лестница предела (статика + зеркало плана; НЕ живой прогон):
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

        # Зеркало грубой лестницы: удвоение + обязательный точный лимит
        # профиля (некратные лимиты 3 и 6 проверяются явно).
        def plan(limit):
            stages, current = [], 1
            while current <= limit:
                stages.append(current)
                current *= 2
            if stages[-1] != limit:
                stages.append(limit)
            return stages

        self.assertEqual(plan(1), [1])
        self.assertEqual(plan(2), [1, 2])
        self.assertEqual(plan(3), [1, 2, 3])
        self.assertEqual(plan(4), [1, 2, 4])
        self.assertEqual(plan(6), [1, 2, 4, 6])
        self.assertEqual(plan(8), [1, 2, 4, 8])
        for limit in (1, 2, 3, 6, 8):
            self.assertEqual(plan(limit)[-1], limit,
                             "точный лимит профиля включён всегда")
            self.assertTrue(all(s <= limit for s in plan(limit)),
                            "ступень выше лимита не добавляется")

        # Зеркало уточнения: существующая точка 07 - половинное деление
        # строго между концами скобки; соседние ступени уточнять нечем.
        def refine_point(last_ok, first_bad):
            if first_bad <= last_ok + 1:
                return None
            point = (last_ok + first_bad) // 2
            return point if last_ok < point < first_bad else last_ok + 1

        self.assertIsNone(refine_point(2, 3))
        self.assertEqual(refine_point(2, 4), 3)
        self.assertEqual(refine_point(4, 8), 6)
        # Симуляция фаз при статусах «середина в бюджете»: 2..8 -> 5 -> 6
        # -> 7 соседняя; предел уточнений 3 при этом не превышен.
        last_ok, first_bad, points = 2, 8, []
        for _ in range(3):
            point = refine_point(last_ok, first_bad)
            if point is None:
                break
            points.append(point)
            last_ok = point
        self.assertEqual(points, [5, 6, 7])
        self.assertIsNone(refine_point(last_ok, first_bad))

        # Зеркало повторов пограничной: одиночный годный повтор описательно
        # «ВБюджете», но границу 07 не подтверждает - нужен второй повтор
        # (гейты подтверждения 07 тестирует test_guest_07, здесь - доводка).
        def border_topups(existing):
            return max(0, 2 - existing)

        self.assertEqual(border_topups(0), 2)
        self.assertEqual(border_topups(1), 1)
        self.assertEqual(border_topups(2), 0)

        # Зеркало бюджета: ступень запускается только если остатка за
        # вычетом резерва финального расчёта хватает на допустимое окно;
        # остаток за вычетом резерва передаётся снимку ступени как предел.
        def may_run(remaining_sec, window_sec, reserve_sec=0):
            return remaining_sec - reserve_sec >= window_sec

        self.assertFalse(may_run(59, 60))
        self.assertTrue(may_run(60, 60))
        self.assertTrue(may_run(120, 60))
        self.assertFalse(may_run(0, 60))
        self.assertFalse(may_run(119, 60, 60))
        self.assertTrue(may_run(120, 60, 60))

        # Зеркало суммарного капа кандидата и соседней точки уточнения:
        # попытки кандидата не сбрасываются между фазами (потолок 4),
        # отказавший кандидат не повторяется, точка при отказе - соседняя.
        attempts, refused = {}, set()

        def try_candidate(workers):
            if workers in refused:
                return "skip"
            if attempts.get(workers, 0) >= 4:
                return "cap"
            attempts[workers] = attempts.get(workers, 0) + 1
            return "run"

        self.assertEqual([try_candidate(2) for _ in range(6)],
                         ["run", "run", "run", "run", "cap", "cap"])
        refused.add(4)
        self.assertEqual(try_candidate(4), "skip")

        def pick_point(last_ok, first_bad, tried):
            if first_bad <= last_ok + 1:
                return None
            base = (last_ok + first_bad) // 2
            width = first_bad - last_ok - 1
            for delta in range(width + 1):
                for cand in ((base + delta,) if delta == 0
                             else (base + delta, base - delta)):
                    if last_ok < cand < first_bad and cand not in tried:
                        return cand
            return None

        self.assertEqual(pick_point(2, 8, set()), 5)
        self.assertEqual(pick_point(2, 8, {5}), 6)
        self.assertEqual(pick_point(2, 8, {5, 6}), 4)
        self.assertEqual(pick_point(2, 8, {5, 6, 4}), 7)
        self.assertIsNone(pick_point(2, 3, set()))

        # Зеркало отбора в ряд 07: отказ допуска и отсутствие Ступени 02
        # в ряд не попадают, но остаются записями с причиной.
        def build_row(attempts):
            row, records, skipped = [], [], []
            for workers, status, has_step in attempts:
                records.append((workers, status))
                if status == "ОтказДопуска":
                    skipped.append(workers)
                elif has_step:
                    row.append(workers)
            return row, records, skipped

        row, records, skipped = build_row(
            [(1, "Выполнена", True), (2, "ОтказДопуска", False)])
        self.assertEqual(row, [1])
        self.assertEqual(skipped, [2])
        self.assertEqual(len(records), 2)
        row, _records, skipped = build_row([(1, "ОтказДопуска", False)])
        self.assertEqual(row, [])
        self.assertEqual(skipped, [1],
                         "пустой ряд - отказ лестницы, не пустой успех")

    def test_p0_intervals_restored_only_from_saved_marks(self) -> None:
        # P0 (статика + симуляция зеркала адаптера; НЕ живой прогон):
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

        # Симуляция зеркала ИнтервалИзСтрокиРезультата (строки — ISO-метки
        # формата хранения после форматирования МоментВСтрокуUTC).
        from datetime import datetime

        fmt = "%Y-%m-%dT%H:%M:%S"

        def conv(value):
            if not isinstance(value, str) or not value.strip():
                return ""
            try:
                parsed = datetime.strptime(value.strip(), fmt)
            except ValueError:
                return ""
            if parsed == datetime(1, 1, 1):
                return ""  # D3: строковый ноль — отсутствие метки
            return parsed.strftime(fmt)

        def resolve(row):
            # Зеркало D2/D3: источник, фолбэк пары целиком пустой/мусорной.
            pairs = [("НачалоUtc", "КонецUtc", "Строки"),
                     ("ДатаНачалаUTC", "ДатаЗавершенияUTC", "Дата"),
                     ("ДатаНачалаТекущейПробы", "ДатаЗавершенияТекущейПробы",
                      "Дата")]
            for a, b, source in pairs:
                start, end = conv(row.get(a, "")), conv(row.get(b, ""))
                if not start and not end:
                    continue
                if a == "ДатаНачалаUTC" and row.get("ИсточникИнтервала"):
                    source = row["ИсточникИнтервала"]
                exact = bool(start and end) and \
                    source != "ПопыткиПробОгибающая"
                return start, end, exact, source
            return "", "", False, "Пусто"

        # Сохранённые метки (формат ПопыткиПроб/строки в памяти) — те же.
        self.assertEqual(
            resolve({"ДатаНачалаUTC": "2026-12-14T10:01:00",
                     "ДатаЗавершенияUTC": "2026-12-14T10:01:02"}),
            ("2026-12-14T10:01:00", "2026-12-14T10:01:02", True, "Дата"))
        # Legacy без меток — пустой интервал, не «сейчас».
        self.assertEqual(resolve({"КодПробы": "CPU_FIXED_PACKAGE"}),
                         ("", "", False, "Пусто"))
        # Одиночная дата прогона интервалом не становится.
        self.assertEqual(resolve({"ДатаПрогона": "2026-12-14T10:00:00"}),
                         ("", "", False, "Пусто"))
        # Частичная метка — частичный интервал, Точный=Ложь.
        self.assertEqual(
            resolve({"ДатаНачалаUTC": "2026-12-14T10:01:00"}),
            ("2026-12-14T10:01:00", "", False, "Дата"))
        # Огибающая попыток: даты фактические, но Точный=Ложь (D2-источник).
        self.assertEqual(
            resolve({"ДатаНачалаUTC": "2026-12-14T10:01:00",
                     "ДатаЗавершенияUTC": "2026-12-14T10:03:00",
                     "ИсточникИнтервала": "ПопыткиПробОгибающая"}),
            ("2026-12-14T10:01:00", "2026-12-14T10:03:00", False,
             "ПопыткиПробОгибающая"))
        # D3: мусорная первая пара целиком не блокирует валидную вторую.
        self.assertEqual(
            resolve({"НачалоUtc": "garbage", "КонецUtc": "also-trash",
                     "ДатаНачалаUTC": "2026-12-14T10:01:00",
                     "ДатаЗавершенияUTC": "2026-12-14T10:01:02"}),
            ("2026-12-14T10:01:00", "2026-12-14T10:01:02", True, "Дата"))
        # D3: строковый ноль — отсутствие; фолбэк на следующую пару.
        self.assertEqual(
            resolve({"НачалоUtc": "0001-01-01T00:00:00",
                     "КонецUtc": "0001-01-01T00:00:00",
                     "ДатаНачалаUTC": "2026-12-14T10:01:00",
                     "ДатаЗавершенияUTC": "2026-12-14T10:01:02"}),
            ("2026-12-14T10:01:00", "2026-12-14T10:01:02", True, "Дата"))
        self.assertEqual(
            resolve({"НачалоUtc": "0001-01-01T00:00:00"}),
            ("", "", False, "Пусто"))
        # Частичная валидная пара по-прежнему частична (не фолбэк).
        self.assertEqual(
            resolve({"НачалоUtc": "2026-12-14T10:01:00",
                     "ДатаНачалаUTC": "2026-12-14T09:00:00",
                     "ДатаЗавершенияUTC": "2026-12-14T09:00:02"}),
            ("2026-12-14T10:01:00", "", False, "Строки"))

        # D1/D2: TX-агрегат — блочный интервал, Точный=Ложь, источник назван;
        # повторы — Пусто. Поле ИсточникИнтервала в наблюдении: валидатор 05
        # поля наблюдения не ограничивает (только Идентификатор и
        # ИдентификаторПрогона) — whitelist отсутствует, поле проходит.
        self.assertIn('"ИсточникИнтервала"', adapter)
        self.assertIn('"БлочныйИнтервалTXПары"', adapter)
        self.assertIn(
            'НаблюдениеПовтора.Вставить("ИсточникИнтервала", "Пусто")', adapter)
        self.assertIn("точный интервал пробы не сохранён", adapter)
        self.assertIn(
            "Интервал восстановлен огибающей ",
            adapter)
        history = (
            ROOT / "edt/benchmark/src/CommonModules"
            / "БенчмаркИсторияНагрузки" / "Module.bsl"
        ).read_text(encoding="utf-8")
        validator05 = function_body(history, "ВалидироватьДиагностикуГостя")
        self.assertIn("ИзвестныеИдентификаторы[ИдНаблюдения] = Истина",
                      validator05)
        self.assertNotIn("ИсточникИнтервала", validator05)
        # D4: битый JSON паспорта не даёт Истина (статика + зеркало).
        self.assertIn("ПрочитатьJSON(ЧтениеПаспорта, Ложь)", assembly)
        self.assertIn("Сохранённый паспорт не разбирается: ", assembly)
        self.assertIn("причина не сохранена", assembly)
        self.assertNotIn("компонента в этом прогоне не подключилась", assembly)

        def native_decision(text_json):
            if not text_json:
                return False, "причина не сохранена"
            try:
                parsed = json.loads(text_json)
            except ValueError:
                return False, "Сохранённый паспорт не разбирается"
            if not isinstance(parsed, dict):
                return False, "Сохранённый паспорт не разбирается"
            return True, ""

        self.assertEqual(native_decision('{"schemaVersion":1}'), (True, ""))
        self.assertFalse(native_decision('{"schemaVersion":1')[0])
        self.assertFalse(native_decision('[1,2]')[0])
        self.assertFalse(native_decision("")[0])

        # TX: агрегатная строка с интервалом, повторы из tx_repeat_data —
        # длительности сохраняются, интервал повтора пуст (правило адаптера).
        fixture = json.loads(
            (ROOT / "benchmarks/fixtures/guest/full.json").read_text(
                encoding="utf-8"))
        tx_row = next(r for r in fixture["Результаты"]
                      if r["КодПробы"] == "TX_SPLIT_COMMIT")
        self.assertIn("tx_repeat_data=", tx_row["Детали"])
        repeat_durations = [42, 38, 47]
        for duration in repeat_durations:
            self.assertIsInstance(duration, int)
        # Зеркало правила обнуления повтора в адаптере — статик-пины выше;
        # здесь фиксируем вход: в tx_repeat_data только длительности.
        segment = tx_row["Детали"].split("tx_repeat_data=", 1)[1]
        segment = segment.split(";", 1)[0]
        for fragment in segment.split("|"):
            self.assertEqual(len(fragment.split(":")), 6)
        # D1 зеркало обеих веток: разбор успешен -> повторы с пустым
        # интервалом и источником Пусто; разбор не удался -> агрегат
        # с блочным интервалом пары, Точный=Ложь, источник назван.
        def tx_observation(row, repeats):
            start, end, exact, source = resolve(row)
            if repeats:
                return [(d, "", "", False, "Пусто") for d in repeats]
            return [(row.get("ЗначениеМетрики"), start, end, False,
                     "БлочныйИнтервалTXПары")]

        tx_interval_row = dict(tx_row)
        tx_interval_row["ДатаНачалаUTC"] = "2026-12-14T10:02:00"
        tx_interval_row["ДатаЗавершенияUTC"] = "2026-12-14T10:02:30"
        self.assertEqual(
            tx_observation(tx_interval_row, [42, 38, 47]),
            [(42, "", "", False, "Пусто"), (38, "", "", False, "Пусто"),
             (47, "", "", False, "Пусто")])
        self.assertEqual(
            tx_observation(tx_interval_row, []),
            [(tx_row["ЗначениеМетрики"], "2026-12-14T10:02:00",
              "2026-12-14T10:02:30", False, "БлочныйИнтервалTXПары")])

    def test_autostep_allowlist_rebuild_and_adapter_simulation(self) -> None:
        # P1 автошаг (статика + зеркальная симуляция; НЕ живой прогон):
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

        # Зеркало allowlist автошага (НЕ живой прогон).
        load_deny = {"BACKGROUND_QUEUE", "TX_LOCK_KEY", "TX_LOCK_WIDTH",
                     "REGISTER_CONTENTION", "RPHOST_SKEW"}

        def choose_step(steps, passport_ok, existing_codes,
                        decision="План", status="Завершён", closed=None):
            if closed is None:
                closed = plan_codes
            if status != "Завершён":
                return None, [("автошаг не исполнён",
                               f"статус {status}: только «Завершён»")]
            if decision != "План":
                return None, [("автошаг не исполнён", "решение не План")]
            skipped = []
            for step in steps:
                reason = ""
                if step["profile"] != "guest-fast-single":
                    reason = "профиль не guest-fast-single"
                elif not step["cancel"]:
                    reason = "не Отменяемый"
                elif not step["codes"]:
                    reason = "пустой КодыПроверок"
                elif not (isinstance(step["limit"], (int, float))
                          and step["limit"] > 0):
                    reason = "нет положительного лимита"
                elif len(set(step["codes"])) != len(step["codes"]):
                    reason = "дубль кода внутри шага"
                else:
                    is_pair = (
                        step.get("rule") == "R4"
                        and set(step["codes"]) == {
                            "TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"})
                    for code in step["codes"]:
                        if code in load_deny:
                            reason = f"{code} нагрузочный"
                        elif code.startswith("TX_") and not is_pair:
                            reason = (f"{code}: парный механизм TX "
                                      "не подключён к автошагу")
                        elif code not in closed:
                            reason = f"{code} allowlist замкнут на 09"
                        elif code not in passport_ok:
                            reason = f"{code} нет в паспорте"
                        elif not passport_ok[code]:
                            reason = f"{code} недоступен по паспорту"
                        elif len(code) > 20:
                            reason = f"{code} длиннее ключа 20"
                        elif is_pair and ({"TX_TRIAGE_SINGLE",
                                           "TX_TRIAGE_BATCH"}
                                          & set(existing_codes)):
                            reason = ("TX_TRIAGE_SINGLE/TX_TRIAGE_BATCH "
                                      "уже есть в строках прогона")
                        elif not is_pair and code in existing_codes:
                            reason = f"{code} уже есть в строках прогона"
                        if reason:
                            break
                if reason:
                    skipped.append((step["id"], reason))
                    continue
                return step["id"], skipped
            return None, skipped

        def step(sid, codes, **kw):
            base = {"id": sid, "profile": "guest-fast-single",
                    "cancel": True, "limit": 30, "codes": codes,
                    "rule": ""}
            base.update(kw)
            return base

        steps = [
            step("P09-R3-BACKGROUND_QUEUE", ["BACKGROUND_QUEUE"], limit=60),
            step("P09-R4-TX_SINGLE_COMMIT+TX_BATCH_COMMIT",
                 ["TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"], rule="R4"),
            step("P09-R1-RPHOST_SATURATION+SESSION_COLD_CALL",
                 ["RPHOST_SATURATION", "SESSION_COLD_CALL"]),
            step("P09-R2-PROCESS_MEM_GROWTH+SESSION_MEM_PROXY",
                 ["PROCESS_MEM_GROWTH", "SESSION_MEM_PROXY"]),
        ]
        passport_ok = {
            "BACKGROUND_QUEUE": False,  # фон вызывающим не предъявлен
            "TX_SINGLE_COMMIT": True, "TX_BATCH_COMMIT": True,
            "RPHOST_SATURATION": True, "SESSION_COLD_CALL": True,
            "PROCESS_MEM_GROWTH": True, "SESSION_MEM_PROXY": True,
        }
        chosen, skipped = choose_step(
            steps, passport_ok, {"TX_BATCH_COMMIT"})
        # Ровно один шаг: R3 — нагрузочный запрет; R4 парная ветка
        # выбрана (основной TX_BATCH_COMMIT в строках пары не мешает:
        # вывод пишется кодами TX_TRIAGE_*).
        self.assertEqual(
            chosen, "P09-R4-TX_SINGLE_COMMIT+TX_BATCH_COMMIT")
        self.assertIn("нагрузочный", skipped[0][1])
        # D6: одиночные TX-коды и пара с чужим правилом запрещены.
        chosen_tx, skipped_tx = choose_step(
            [step("P09-R4-SINGLE", ["TX_SINGLE_COMMIT"], rule="R4"),
             step("P09-R1-PAIRWRONGRULE",
                  ["TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"], rule="R1"),
             step("P09-R1-OK", ["RPHOST_SATURATION"])],
            {"TX_SINGLE_COMMIT": True, "TX_BATCH_COMMIT": True,
             "RPHOST_SATURATION": True}, set())
        self.assertEqual(chosen_tx, "P09-R1-OK")
        self.assertIn("парный механизм TX не подключён", skipped_tx[0][1])
        self.assertIn("парный механизм TX не подключён", skipped_tx[1][1])
        # Пара R4: коллизия ВЫХОДНЫХ кодов и недоступность кода пары.
        chosen_col, skipped_col = choose_step(
            [step("P09-R4-TX_SINGLE_COMMIT+TX_BATCH_COMMIT",
                  ["TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"], rule="R4"),
             step("P09-R1-OK", ["RPHOST_SATURATION"])],
            {"TX_SINGLE_COMMIT": True, "TX_BATCH_COMMIT": True,
             "RPHOST_SATURATION": True}, {"TX_TRIAGE_BATCH"})
        self.assertEqual(chosen_col, "P09-R1-OK")
        self.assertIn("TX_TRIAGE_SINGLE/TX_TRIAGE_BATCH", skipped_col[0][1])
        chosen_pa, skipped_pa = choose_step(
            [step("P09-R4-TX_SINGLE_COMMIT+TX_BATCH_COMMIT",
                  ["TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"], rule="R4"),
             step("P09-R1-OK", ["RPHOST_SATURATION"])],
            {"TX_SINGLE_COMMIT": True, "TX_BATCH_COMMIT": False,
             "RPHOST_SATURATION": True}, set())
        self.assertEqual(chosen_pa, "P09-R1-OK")
        self.assertIn("недоступен по паспорту", skipped_pa[0][1])
        # D7: код вне таблицы контролей 09 замкнутым allowlist отсечён,
        # даже если паспорт его «доступен»; дубль внутри шага — пропуск.
        chosen_closed, skipped_closed = choose_step(
            [step("P09-X-DB_POINT_QUERY", ["DB_POINT_QUERY"]),
             step("P09-R1-OK", ["RPHOST_SATURATION"])],
            {"DB_POINT_QUERY": True, "RPHOST_SATURATION": True}, set())
        self.assertEqual(chosen_closed, "P09-R1-OK")
        self.assertIn("allowlist замкнут", skipped_closed[0][1])
        chosen_dup, skipped_dup = choose_step(
            [step("P09-R1-DUP",
                  ["RPHOST_SATURATION", "RPHOST_SATURATION"]),
             step("P09-R1-OK", ["SESSION_COLD_CALL"])],
            {"RPHOST_SATURATION": True, "SESSION_COLD_CALL": True}, set())
        self.assertEqual(chosen_dup, "P09-R1-OK")
        self.assertIn("дубль кода", skipped_dup[0][1])
        # Пустая таблица контролей — fail-closed целиком.
        self.assertIsNone(choose_step(
            [step("P09-R1-OK", ["RPHOST_SATURATION"])],
            {"RPHOST_SATURATION": True}, set(), closed=set())[0])
        # D3: статус-гейт — только точный «Завершён».
        for bad_status in ("Частично завершён",
                           "Остановлен пользователем", "Выполняется", ""):
            none_chosen, status_skipped = choose_step(
                steps, passport_ok, set(), status=bad_status)
            self.assertIsNone(none_chosen, bad_status)
            self.assertIn("только «Завершён»", status_skipped[0][1])
        # Нагрузочный код запрещён даже при Доступно=Истина в паспорте.
        chosen2, skipped2 = choose_step(
            [step("P09-R5-TX_LOCK_KEY", ["TX_LOCK_KEY"], limit=90),
             step("P09-R2-X", ["PROCESS_MEM_GROWTH"])],
            {"TX_LOCK_KEY": True, "PROCESS_MEM_GROWTH": True}, set())
        self.assertEqual(chosen2, "P09-R2-X")
        self.assertIn("нагрузочный", skipped2[0][1])
        # Решение не «План» и чужой профиль — без исполнения.
        self.assertIsNone(choose_step(steps, passport_ok, set(),
                                      decision="Стоп")[0])
        chosen3, skipped3 = choose_step(
            [step("P09-R1-Z", ["RPHOST_SATURATION"],
                  profile="guest-mixed")],
            {"RPHOST_SATURATION": True}, set())
        self.assertIsNone(chosen3)
        self.assertIn("guest-fast-single", skipped3[0][1])

        # Зеркало исполнения/staging: валидный замер по каждому коду,
        # иначе строк нет вовсе (ни основной прогон, ни блок не ломаются).
        def simulate_execute(codes, measurements, limit=30):
            # D5: лимит суммарный по шагу (накопление после каждого кода).
            rows = []
            total = 0
            for code in codes:
                m = measurements[code]
                status = str(m.get("status", "")).upper()
                total += m.get("elapsed", 0)
                if ("НЕДОСТУП" in status or "ОШИБ" in status
                        or not (m.get("value") or 0) > 0
                        or total > limit):
                    return False, []
                rows.append({"КодПробы": code,
                             "ЗначениеМетрики": m["value"]})
            return True, rows

        ok, rows = simulate_execute(
            ["RPHOST_SATURATION", "SESSION_COLD_CALL"],
            {"RPHOST_SATURATION": {"status": "BSL-прокси", "value": 12.5,
                                   "elapsed": 3},
             "SESSION_COLD_CALL": {"status": "BSL-прокси", "value": 1.1,
                                   "elapsed": 4}})
        self.assertTrue(ok)
        self.assertEqual(len(rows), 2)
        ok, rows = simulate_execute(
            ["TX_SINGLE_COMMIT", "TX_BATCH_COMMIT"],
            {"TX_SINGLE_COMMIT": {"status": "Прямое BSL", "value": 40,
                                  "elapsed": 2},
             "TX_BATCH_COMMIT": {"status": "Недоступно в BSL", "value": 0,
                                 "elapsed": 0}})
        self.assertFalse(ok)
        self.assertEqual(rows, [])
        # Превышение лимита пост-фактум — тоже отказ без строк.
        ok, rows = simulate_execute(
            ["RPHOST_SATURATION"],
            {"RPHOST_SATURATION": {"status": "BSL-прокси", "value": 9,
                                   "elapsed": 31}}, limit=30)
        self.assertFalse(ok)
        self.assertEqual(rows, [])
        # D5: каждый код в отдельности в лимит, сумма — нет: отказ на
        # втором коде, staging целиком отброшен; ровно лимит — проход.
        ok, rows = simulate_execute(
            ["RPHOST_SATURATION", "SESSION_COLD_CALL"],
            {"RPHOST_SATURATION": {"status": "BSL-прокси", "value": 9,
                                   "elapsed": 20},
             "SESSION_COLD_CALL": {"status": "BSL-прокси", "value": 9,
                                   "elapsed": 20}}, limit=30)
        self.assertFalse(ok)
        self.assertEqual(rows, [])
        ok, rows = simulate_execute(
            ["RPHOST_SATURATION", "SESSION_COLD_CALL"],
            {"RPHOST_SATURATION": {"status": "BSL-прокси", "value": 9,
                                   "elapsed": 20},
             "SESSION_COLD_CALL": {"status": "BSL-прокси", "value": 9,
                                   "elapsed": 10}}, limit=30)
        self.assertTrue(ok)
        self.assertEqual(len(rows), 2)

        # D1 зеркало отката записи: падение на N-й строке удаляет
        # строки ТОЛЬКО этого шага из всех регистров и памяти;
        # основная строка прогона не тронута; сбой одного удаления
        # возвращается в Проблемы дословно, память чистится всё равно.
        def simulate_rollback(memory, registers, codes, fail_at=()):
            problems = []
            for reg, keys in registers.items():
                for code in codes:
                    if (reg, code) in fail_at:
                        problems.append(f"{reg}/{code}: simulated")
                        continue
                    keys.discard(code)
            memory[:] = [r for r in memory
                         if r["КодПробы"] not in codes]
            return problems

        def fresh_state():
            regs = {name: {"CPU_FIXED_PACKAGE", "RPHOST_SATURATION",
                           "SESSION_COLD_CALL"}
                    for name in ("РезультатыПрогонов", "ПопыткиПроб",
                                 "РядыИзмерений", "ПоказателиПопыток")}
            mem = [{"КодПробы": c} for c in
                   ("CPU_FIXED_PACKAGE", "RPHOST_SATURATION",
                    "SESSION_COLD_CALL")]
            return mem, regs

        mem, regs = fresh_state()
        problems = simulate_rollback(
            mem, regs, {"RPHOST_SATURATION", "SESSION_COLD_CALL"})
        self.assertEqual(problems, [])
        self.assertEqual([r["КодПробы"] for r in mem],
                         ["CPU_FIXED_PACKAGE"])
        for keys in regs.values():
            self.assertEqual(keys, {"CPU_FIXED_PACKAGE"})
        mem, regs = fresh_state()
        problems = simulate_rollback(
            mem, regs, {"RPHOST_SATURATION"},
            fail_at={("ПоказателиПопыток", "RPHOST_SATURATION")})
        self.assertEqual(len(problems), 1)
        self.assertIn("ПоказателиПопыток/RPHOST_SATURATION", problems[0])
        self.assertIn("RPHOST_SATURATION", regs["ПоказателиПопыток"])
        self.assertEqual([r["КодПробы"] for r in mem],
                         ["CPU_FIXED_PACKAGE", "SESSION_COLD_CALL"])

        # Симуляция адаптера со строкой повтора автошага (формат строки
        # ДобавитьЗаписьПрогона): интервал — из меток контекста вокруг
        # вызова, бюджет 0 -> Неопределено, идентификатор наблюдения
        # уникален счётчиком по коду, выполненный шаг планом не repeats.
        def adapt(rows):
            counters = {}
            observations = []
            for row in rows:
                code = row["КодПробы"]
                counters[code] = counters.get(code, 0) + 1
                budget = row.get("ЦелевоеЗначение")
                observations.append({
                    "Идентификатор": f"obs-{code}-{counters[code]}",
                    "КодПробы": code,
                    "НачалоUtc": row.get("ДатаНачалаUTC", ""),
                    "КонецUtc": row.get("ДатаЗавершенияUTC", ""),
                    "Точный": bool(row.get("ДатаНачалаUTC")
                                   and row.get("ДатаЗавершенияUTC")),
                    "ИсточникИнтервала": "Дата",
                    "Бюджет": budget if isinstance(budget, (int, float))
                    and budget > 0 else None,
                    "Значение": row.get("ЗначениеМетрики"),
                })
            return observations

        main_row = {"КодПробы": "CPU_FIXED_PACKAGE",
                    "ЗначениеМетрики": 480, "ЦелевоеЗначение": 500,
                    "ДатаНачалаUTC": "2026-12-14T10:01:00",
                    "ДатаЗавершенияUTC": "2026-12-14T10:01:01",
                    "ДатаПрогона": "2026-12-14T10:00:00"}
        autostep_row = {
            "КодПробы": "RPHOST_SATURATION",
            "НаименованиеПробы": "028. Насыщение одного rphost",
            "ЗначениеМетрики": 1234.5,
            "ЦелевоеЗначение": 0,
            "ЕдиницаИзмерения": "итераций/с",
            "Статус": "Без бюджета",
            "Детали": "автошаг P09-R1-RPHOST_SATURATION+"
                      "SESSION_COLD_CALL: один последовательный пакет",
            "ДатаНачалаUTC": "2026-12-14T10:05:00",
            "ДатаЗавершенияUTC": "2026-12-14T10:05:03",
            "ДатаПрогона": "2026-12-14T10:00:00",
        }
        observations = adapt([main_row, autostep_row])
        self.assertEqual(observations[1]["Идентификатор"],
                         "obs-RPHOST_SATURATION-1")
        self.assertEqual(observations[1]["НачалоUtc"],
                         "2026-12-14T10:05:00")
        self.assertEqual(observations[1]["КонецUtc"],
                         "2026-12-14T10:05:03")
        self.assertTrue(observations[1]["Точный"])
        self.assertIsNone(observations[1]["Бюджет"])
        self.assertEqual(observations[0]["Бюджет"], 500)
        # TX_TRIAGE-строка пары: tx_repeat_data Сводки разбирается
        # адаптером в повторы (зеркало; статика ветки адаптера — выше).
        fixture_tx = json.loads(
            (ROOT / "benchmarks/fixtures/guest/full.json").read_text(
                encoding="utf-8"))
        triage_details = next(
            r["Детали"] for r in fixture_tx["Результаты"]
            if r["КодПробы"] == "TX_SPLIT_COMMIT")
        segment = triage_details.split("tx_repeat_data=", 1)[1]
        segment = segment.split(";", 1)[0]
        triage_repeats = [
            (int(f.split(":")[0]), float(f.split(":")[1]))
            for f in segment.split("|")]
        self.assertEqual(triage_repeats,
                         [(1, 42.0), (2, 38.0), (3, 47.0)])
        # Пересборка плана с ВыполненныеШаги=[id] шаг не повторяет.
        executed = {"P09-R1-RPHOST_SATURATION+SESSION_COLD_CALL"}
        replanned = [s["id"] for s in steps if s["id"] not in executed]
        self.assertNotIn(
            "P09-R1-RPHOST_SATURATION+SESSION_COLD_CALL", replanned)

    def test_tx_pair_stages_built_and_passed_to_03(self) -> None:
        # Ступени 02 для TX_TRIAGE-пары (статика + симуляция на эталоне
        # test_guest_02; НЕ живой прогон): единая точка из наблюдений
        # адаптера на первой сборке и пересборке, Ступени в блоке;
        # нет пары — пустые массивы как раньше.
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

        # Симуляция: вход строится зеркалом ТОЛЬКО отбора/перевода
        # раннера (повторы >=1, статус «ОК» при длительности > 0,
        # окно = сумма длительностей/1000); сами ступень/сравнение —
        # эталон test_guest_02, не дублируются здесь.
        try:
            from test_guest_02 import calculate_step, compare_steps
        except ImportError:  # запуск как tools.tests.*
            from tools.tests.test_guest_02 import (
                calculate_step, compare_steps)

        def stage_inputs(observations):
            picked = {"TX_TRIAGE_SINGLE": [], "TX_TRIAGE_BATCH": []}
            sums = {"TX_TRIAGE_SINGLE": 0.0, "TX_TRIAGE_BATCH": 0.0}
            for obs in observations:
                code = obs.get("КодПробы", "")
                if code not in picked or obs.get("НомерПовтора", 0) < 1:
                    continue
                duration = obs.get("ДлительностьМс")
                picked[code].append({
                    "Статус": "ОК" if isinstance(duration, (int, float))
                    and duration > 0 else obs.get("Статус", ""),
                    "ДлительностьМс": duration,
                })
                if isinstance(duration, (int, float)) and duration > 0:
                    sums[code] += duration
            return picked, sums

        def repeat_obs(code, durations):
            return [{"КодПробы": code, "НомерПовтора": i + 1,
                     "ДлительностьМс": d, "Статус": "Без бюджета",
                     "ИсточникТаймера": "tx-059" if code.endswith("SINGLE")
                     else "tx-060"}
                    for i, d in enumerate(durations)]

        observations = (
            repeat_obs("TX_TRIAGE_SINGLE", [42, 38, 47])
            + repeat_obs("TX_TRIAGE_BATCH", [27, 24, 29])
            # Агрегат строки (НомерПовтора=0) в ступень не входит.
            + [{"КодПробы": "TX_TRIAGE_SINGLE", "НомерПовтора": 0,
                "ДлительностьМс": 42, "Статус": "Без бюджета"}])
        picked, sums = stage_inputs(observations)
        self.assertEqual(len(picked["TX_TRIAGE_SINGLE"]), 3)
        self.assertEqual(len(picked["TX_TRIAGE_BATCH"]), 3)
        self.assertEqual(sums["TX_TRIAGE_SINGLE"], 127)
        self.assertEqual(sums["TX_TRIAGE_BATCH"], 80)

        def build(code):
            return calculate_step(
                picked[code], requested=1, actual=1,
                window=sums[code] / 1000, resolution=1,
                repeats=len(picked[code]), planned=3, identifier=code)

        stage_a, stage_b = (build("TX_TRIAGE_SINGLE"),
                            build("TX_TRIAGE_BATCH"))
        self.assertEqual(stage_a["ЧислоУспешных"], 3)
        self.assertEqual(stage_a["P50Мс"], 42)
        self.assertIsNone(stage_a["P95Мс"])  # n=3 < 20: P95 недоступен
        self.assertFalse(stage_a["ДоступенP95"])
        self.assertAlmostEqual(stage_a["ОкноСекунд"], 0.127)
        self.assertAlmostEqual(stage_a["ПропускнаяСпособность"],
                               3 / 0.127)
        self.assertEqual(stage_b["P50Мс"], 27)
        self.assertEqual(stage_a["ЗапрошеноРаботников"], 1)
        self.assertEqual(stage_a["ОдновременноРаботало"], 1)
        self.assertEqual(stage_a["ЗапланированоОпераций"], 3)

        comparison = compare_steps(stage_a, stage_b, 1)
        # Факт методики 02: выборка 3 < минимума 20 для квартильного
        # сравнения — «недостаточно данных», Δ медиан не публикуется,
        # хотя медианы B быстрее A на 15 мс (42 -> 27).
        self.assertEqual(stage_b["P50Мс"] - stage_a["P50Мс"], -15)
        self.assertEqual(comparison["Вывод"],
                         "недостаточно данных для сравнения")
        self.assertFalse(comparison["Различимы"])
        self.assertIsNone(comparison["РазницаМедианМс"])
        self.assertEqual(comparison["ВерсияМетодикиСтатистики"],
                         "guest-stats/2")
        # Entry для 03: выход 02 дословно + роли/привязка ступеней.
        entry = dict(comparison)
        entry.update({
            "РольA": "TX_TRIAGE_SINGLE", "РольБ": "TX_TRIAGE_BATCH",
            "ИдентификаторСтупениA": stage_a["Идентификатор"],
            "ИдентификаторСтупениБ": stage_b["Идентификатор"],
        })
        self.assertEqual(entry["ИдентификаторСтупениA"],
                         "TX_TRIAGE_SINGLE")
        self.assertEqual(entry["Вывод"],
                         "недостаточно данных для сравнения")

        # Только одна сторона — ступеней нет (пустые массивы в сборке).
        picked_one, _sums_one = stage_inputs(
            repeat_obs("TX_TRIAGE_SINGLE", [42, 38, 47]))
        self.assertEqual(len(picked_one["TX_TRIAGE_BATCH"]), 0)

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
