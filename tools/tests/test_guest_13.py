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

# Базовые размеры формы волны 11 до волны 13: форма этой волной не тронута.
FORM_MODULE_BASELINE_LINES = 7634  # 7658 после волны 11 минус копия SRVR-гейта (simplify)
FORM_BASELINE_LINES = 3127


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
        self.assertEqual(len(uuids), 21, "20 прежних реквизитов + 1 новый")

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
        for invented in (
            'ВходПаспорта.Вставить("ФоновыеЗаданияДоступны"',
            'ВходПаспорта.Вставить("NativeAPIСерверДоступна"',
            'ВходПаспорта.Вставить("NativeAPIКлиентДоступна"',
            'ВходПаспорта.Вставить("КлиентскиеВызовыДоступны"',
        ):
            self.assertNotIn(invented, body, invented)
        guest_region = self.runner[
            self.runner.index("Функция ЗначениеПоляГостяРаннера("):]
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
            '"ТочныйИнтервалПробыСохранён", Ложь',
            '"НомерПовтора", 0',
        ):
            self.assertIn(fact, body, fact)
        self.assertNotIn("ТекущаяУниверсальнаяДата()", body,
                         "момент пробы из строки не выдумывается сейчас")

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
        self.assertIn("ИдентификаторПрогона, Ограничения);", self.runner)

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

    def test_guest13_live_module_registered_pin_216(self) -> None:
        module_dir = (
            ROOT / "edt/BenchmarkTests/src/CommonModules"
            / "Тест_Гость13_Проводка")
        source = (module_dir / "Module.bsl").read_text(encoding="utf-8")
        self.assertEqual(
            source.count(
                '.ДобавитьСерверныйТест("Тест_Гость13_Проводка")'), 1)
        for pattern in (
            "Обработки.ЗапускБенчмарка.ВыполнитьПрогон(",
            "ДиагностикаГостяJSON",
            "ПрочитатьДиагностикуГостяПрогона(",
            "ВалидироватьДиагностикуГостя(",
            '"ПланДиагностики"',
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
        self.assertEqual(expected, 216)
        script = (ROOT / "tools/scripts/build-and-test.sh").read_text(
            encoding="utf-8")
        self.assertIn(f'"${{MIN_YAXUNIT_TESTS:-{expected}}}"', script)

    def test_form_and_manager_untouched_by_this_wave(self) -> None:
        self.assertEqual(
            len(FORM_MODULE_PATH.read_text(
                encoding="utf-8-sig").splitlines()),
            FORM_MODULE_BASELINE_LINES)
        self.assertEqual(
            len(FORM_PATH.read_text(encoding="utf-8-sig").splitlines()),
            FORM_BASELINE_LINES)
        manager = MANAGER_PATH.read_text(encoding="utf-8")
        self.assertEqual(len(manager.splitlines()), 27)
        self.assertIn(
            "Возврат БенчмаркРаннер.ВыполнитьПолныйПрогон(", manager,
            "форма идёт в раннер напрямую; менеджер не требует точки вызова")


if __name__ == "__main__":
    unittest.main()
