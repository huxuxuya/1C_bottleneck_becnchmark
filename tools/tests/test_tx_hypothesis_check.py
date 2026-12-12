"""Static regression checks for the persisted TX hypothesis check and the
comparability-protected comparison with a prior full run.

Scope is deliberately narrow: Form.form, the form Module.bsl, and static
assertions only. Live 1C behaviour (probe execution, query results, colors)
requires a running client and is NOT covered here.
"""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
FORM_PATH = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
MODULE_PATH = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"

REQUIRED_PROBE_CODES = (
    "BSL_ADAPTIVE_SPEED",
    "MEM_COLLECTION",
    "DB_POINT_QUERY",
    "TX_SPLIT_COMMIT",
    "TX_BATCH_COMMIT",
    "DB_JOIN_SORT",
    "DOC_POSTING",
)


def child_text(element: ET.Element, child_name: str) -> str | None:
    for child in element:
        if child.tag.rsplit("}", 1)[-1] == child_name:
            return child.text
    return None


def local_name(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


class TxHypothesisCheckButtonTests(unittest.TestCase):
    def test_button_exists_and_is_bound_to_declared_command_handler(self) -> None:
        root = ET.parse(FORM_PATH).getroot()
        buttons = [
            element
            for element in root.iter()
            if local_name(element) == "items"
            and child_text(element, "name") == "КнопкаПроверитьГипотезуФиксации"
        ]
        self.assertEqual(
            len(buttons), 1, "the form must have exactly one hypothesis-check button"
        )
        self.assertEqual(
            child_text(buttons[0], "commandName"),
            "Form.Command.ПроверитьГипотезуФиксации",
            "the button must target the declared form command",
        )
        tooltip_values = [
            element.text
            for element in buttons[0].iter()
            if local_name(element) == "value"
        ]
        self.assertTrue(
            any(tooltip_values), "the button must carry an explanatory tooltip"
        )

        commands = [
            command
            for command in root.findall("formCommands")
            if child_text(command, "name") == "ПроверитьГипотезуФиксации"
        ]
        self.assertEqual(
            len(commands), 1, "the form command must be declared exactly once"
        )
        handlers = [
            element
            for element in commands[0].iter()
            if local_name(element) == "handler"
        ]
        self.assertEqual(len(handlers), 1)
        self.assertEqual(
            child_text(handlers[0], "name"), "ПроверитьГипотезуФиксации"
        )

        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn(
            "Процедура ПроверитьГипотезуФиксации(Команда) Экспорт", module
        )
        # The button participates in the run-availability gate so a click
        # during a run cannot double-start measurements.
        self.assertIn(
            "Элементы.КнопкаПроверитьГипотезуФиксации.Доступность = Доступны;",
            module,
        )
        # The result label must exist and start hidden (shown only after a check).
        self.assertIn("<name>ПолеРезультатПроверкиГипотезы</name>", FORM_PATH.read_text(encoding="utf-8"))

    def test_server_point_exists_without_context_and_accepts_exact_source(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertRegex(
            module,
            r"&НаСервереБезКонтекста\s*\n\s*Функция ПроверитьГипотезуФиксацииНаСервере\("
            r"Знач ИдентификаторИсходногоПрогона,\s*Знач КодИсходнойПробы\)",
            "the hypothesis check needs a server point without context",
        )

    def test_cta_requires_direct_scored_tx_deviation(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        helper = re.search(
            r"Функция НайтиКодОтклоненияФиксации\(\)(.*?)КонецФункции",
            module,
            re.S,
        )
        self.assertIsNotNone(helper, "TX deviation selector not found")
        body = helper.group(1)
        self.assertIn('КодыФиксации.Добавить("TX_SPLIT_COMMIT")', body)
        self.assertIn('КодыФиксации.Добавить("TX_BATCH_COMMIT")', body)
        self.assertIn("БенчмаркРаннер.НайтиУникальнуюСтрокуРезультата(", body)
        self.assertIn('Классификация.ТипСвидетельства <> "Прямое измерение"', body)
        self.assertIn('СтатусВерхний <> "ЗАМЕДЛЕНИЕ"', body)
        self.assertIn('СтатусВерхний <> "УЗКОЕМЕСТО"', body)
        self.assertIn("СтрокаРезультата.Индекс <= 0", body)
        self.assertIn("СтрокаРезультата.Индекс >= 100", body)
        self.assertIn("СтрокаРезультата.Индекс < ХудшийИндекс", body)
        self.assertIn("КодПробы < КодОтклонения", body)
        ambiguity = re.search(
            r"Функция ЕстьНеоднозначныеСтрокиФиксации\(\)(.*?)КонецФункции",
            module,
            re.S,
        )
        self.assertIsNotNone(ambiguity)
        self.assertIn("НайтиУникальнуюСтрокуРезультата(", ambiguity.group(1))
        self.assertIn("КоличествоСовпадений > 1", ambiguity.group(1))

    def test_address_pair_uses_persisted_runner_and_keeps_exact_source_id(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        client = re.search(
            r"Процедура ПроверитьГипотезуФиксации\(Команда\) Экспорт(.*?)КонецПроцедуры",
            module,
            re.S,
        )
        self.assertIsNotNone(client, "client entry point not found")
        client_body = client.group(1)
        self.assertIn("КодИсходнойПробы = НайтиКодОтклоненияФиксации()", client_body)
        self.assertRegex(
            client_body,
            r"ПроверитьГипотезуФиксацииНаСервере\(\s*"
            r"ИдентификаторПрогона, КодИсходнойПробы\)",
            "the exact selected run and deviation code must be sent to the server",
        )

        block = re.search(
            r"Функция ПроверитьГипотезуФиксацииНаСервере\(Знач ИдентификаторИсходногоПрогона,\s*"
            r"Знач КодИсходнойПробы\)(.*?)КонецФункции",
            module,
            re.S,
        )
        self.assertIsNotNone(block, "server point not found")
        body = block.group(1)
        self.assertIn(
            "БенчмаркРаннер.ВыполнитьАдреснуюПаруФиксации(\n"
            "\t\tИдентификаторИсходногоПрогона, КодИсходнойПробы)",
            body,
        )
        self.assertNotIn("ВыполнитьПоКоду", body)

        reader = re.search(
            r"Функция ПолучитьАдреснуюПаруНаСервере\(Знач ИдентификаторИсходногоПрогона,\s*"
            r"Знач КодИсходнойПробы\)(.*?)КонецФункции",
            module,
            re.S,
        )
        self.assertIsNotNone(reader, "persisted-pair reader not found")
        self.assertIn(
            "БенчмаркРаннер.ПолучитьАдреснуюПаруФиксации(\n"
            "\t\tИдентификаторИсходногоПрогона, КодИсходнойПробы)",
            reader.group(1),
        )
        runner = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl").read_text(encoding="utf-8")
        plan = re.search(
            r"Функция ПланАдреснойПарыФиксации\(.*?КонецФункции",
            runner,
            re.S,
        )
        self.assertIsNotNone(plan, "persisted pair plan not found")
        self.assertIn('"source_run_id=" + ИдентификаторИсходногоПрогона', plan.group(0))
        self.assertIn('";source_probe_code=" + КодИсходнойПробы', plan.group(0))
        restore = re.search(
            r"Процедура ВосстановитьАдреснуюПаруФиксации\(\)(.*?)КонецПроцедуры",
            module,
            re.S,
        )
        self.assertIsNotNone(restore)
        self.assertRegex(
            restore.group(1),
            r"ПолучитьАдреснуюПаруНаСервере\(\s*ИдентификаторПрогона, КодИсходнойПробы\)",
        )

        display = re.search(
            r"Процедура ОтобразитьРезультатПроверкиГипотезы\(.*?КонецПроцедуры",
            module,
            re.S,
        )
        self.assertIsNotNone(display)
        self.assertIn('" · исходный прогон: " + РезультатПроверки.ИдентификаторИсходногоПрогона', display.group(0))
        self.assertIn('" / " + РезультатПроверки.КодИсходнойПробы', display.group(0))

    def test_constraint_texts_are_present(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        block = re.search(
            r"Процедура ОтобразитьРезультатПроверкиГипотезы\(.*?КонецПроцедуры",
            module,
            re.S,
        )
        self.assertIsNotNone(block, "result display procedure not found")
        body = block.group(0)
        # The persisted diagnostic is visibly tied to its source row and shows
        # equivalent workload, units, repeat count, and summary statistic.
        self.assertIn('"Сохранённая проверка отклонения «"', body)
        self.assertIn('РезультатПроверки.КодИсходнойПробы', body)
        self.assertIn("ОбъемРаботы", body)
        self.assertIn("ЕдиницаОбъема", body)
        self.assertIn("КоличествоПовторов", body)
        self.assertIn("чередующихся повторов", body)
        self.assertIn("Статистика", body)
        self.assertIn("Парные разницы (пакетная − одиночная):", body)
        # A diagnostic pair is evidence for follow-up, not a causal verdict or
        # a change to the original score.
        self.assertIn("причина задержки отдельных фиксаций пока не установлена", body)
        self.assertIn("Исходный прогон и его индекс сохранены без изменений.", body)
        runner = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl").read_text(encoding="utf-8")
        self.assertIn("source_run_id=", runner)

    def test_states_value_unavailable_and_error(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        # Unavailable and error states do not masquerade as zero-valued data.
        display_value = re.search(
            r"Функция ОписатьРезультатПары\(.*?КонецФункции", module, re.S
        )
        self.assertIsNotNone(display_value)
        body = display_value.group(0)
        self.assertIn('Если Значение = Неопределено Тогда', body)
        self.assertIn('Возврат Статус + " · значение недоступно"', body)
        self.assertNotIn('Возврат "0"', body)
        self.assertNotIn('Возврат Формат(0,', body)

        result_display = re.search(
            r"Процедура ОтобразитьРезультатПроверкиГипотезы\(.*?КонецПроцедуры",
            module,
            re.S,
        )
        self.assertIsNotNone(result_display)
        body = result_display.group(0)
        self.assertIn('Если РезультатПроверки.ЗначениеSingle <> Неопределено', body)
        self.assertIn('И РезультатПроверки.ЗначениеBatch <> Неопределено', body)
        self.assertIn(
            'И РезультатПроверки.ЕдиницаSingle = РезультатПроверки.ЕдиницаBatch Тогда',
            body,
        )
        self.assertIn(
            '"Разница не рассчитана: ни одна сторона не дала пригодного значения."',
            body,
        )
        self.assertIn('"Предварительная разница (повторы не полностью сопоставимы): "', body)
        self.assertIn('"Разница не рассчитана: единицы измерения сторон различаются."', body)
        self.assertIn('"Проверка не выполнена: " + РезультатПроверки.Причина', body)
        self.assertIn('ИдентификаторДиагностическогоПрогона', body)

        runner = (ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl").read_text(encoding="utf-8")
        restore_side = re.search(
            r"Процедура ЗаполнитьСторонуАдреснойПарыФиксации\(.*?КонецПроцедуры",
            runner,
            re.S,
        )
        self.assertIsNotNone(restore_side)
        self.assertIn('СтрокаРезультата.Статус = "Измерено"', restore_side.group(0))
        self.assertIn('СтрокаРезультата.Статус = "Частично измерено"', restore_side.group(0))
        pair_summary = re.search(
            r"Процедура СформироватьВыводАдреснойПарыФиксации\(.*?КонецПроцедуры",
            runner,
            re.S,
        )
        self.assertIsNotNone(pair_summary)
        self.assertIn('Результат.СтатусSingle = "Ошибка"', pair_summary.group(0))
        self.assertIn('нулевое значение не подставляется', pair_summary.group(0))
        self.assertIn('Сравнение не подтверждено: требуется успешный повтор обеих сторон', pair_summary.group(0))

    def test_pair_has_no_budget_bar(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        block = re.search(
            r"Процедура ОтобразитьРезультатПроверкиГипотезы\(.*?КонецПроцедуры",
            module,
            re.S,
        )
        self.assertIsNotNone(block)
        body = block.group(0)
        # ВыполнитьПоКоду has no ЦелевоеЗначение: do not draw a budget bar
        # or "к бюджету" wording for the pair itself.
        self.assertNotIn("к бюджету", body)
        self.assertNotIn("ЦелевоеЗначение", body)


class ComparisonComparabilityTests(unittest.TestCase):
    def test_candidate_query_joins_document_and_filters(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        block = re.search(
            r"Функция ПолучитьСводкуПоследнегоПолногоПрогона\(.*?КонецФункции",
            module,
            re.S,
        )
        self.assertIsNotNone(block, "summary function not found")
        body = block.group(0)
        self.assertIn("Документ.ПрогонИспытаний", body)
        self.assertIn("СОЕДИНЕНИЕ", body)
        self.assertIn("ПО ИдентификаторПрогона = ДокументПрогонИспытаний.ИдентификаторПрогона", body)
        self.assertIn('ДокументПрогонИспытаний.Статус = ""Завершён""', body)
        self.assertIn("ДокументПрогонИспытаний.МасштабНагрузки = &МасштабТекущего", body)
        self.assertIn("ДокументПрогонИспытаний.ВерсияМетодики = &ВерсияМетодикиТекущего", body)
        # Deterministic tiebreak, same as БенчмаркРаннер.ПолучитьПоследнийИдентификаторПрогона.
        self.assertIn("Дата УБЫВ", body)
        self.assertIn("ИдентификаторПрогона УБЫВ", body)
        # Candidate limit preserved.
        self.assertIn("ПЕРВЫЕ 20", body)
        self.assertIn("Просмотрено < 20", body)

    def test_only_fully_evaluated_probes_count(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        for code in REQUIRED_PROBE_CODES:
            self.assertIn(f'ОбязательныеКоды.Добавить("{code}")', module)
        self.assertIn("ПрогонПолностьюОценён", module)
        self.assertIn("Строка.Индекс > 0", module)

    def test_comparability_status_is_explicit_never_silent(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        render = re.search(r"Процедура ОтобразитьВердикт\(\).*?КонецПроцедуры", module, re.S)
        self.assertIsNotNone(render)
        body = render.group(0)
        # A result is compared only through the saved C → A link. It must not
        # silently substitute another user's latest compatible run.
        self.assertIn("ОбновитьВыборЭкспериментаНаСервере(Сводка)", body)
        self.assertNotIn("ПолучитьСводкуПоследнегоПолногоПрогона(ИдентификаторПрогона)", body)
        self.assertNotIn("База: последний сопоставимый полный прогон", body)
        self.assertIn("ПросматриваемыйПрогонДляСравнения", module)
        self.assertIn("СформироватьСравнениеПрогонаПоID", module)

    def test_platform_version_is_a_comparability_condition(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        block = re.search(
            r"Функция ПолучитьСводкуПоследнегоПолногоПрогона\(.*?КонецФункции",
            module,
            re.S,
        )
        self.assertIsNotNone(block, "summary function not found")
        body = block.group(0)
        # scoring.md: compare only when platform, DBMS and launch conditions match.
        self.assertIn("ДокументПрогонИспытаний.ВерсияПлатформы = &ВерсияПлатформыТекущего", body)
        self.assertIn("&ВерсияПлатформыТекущего", body)
        # Fallback wording must match what БенчмаркХранилищеПрогонов writes
        # ("Не определена"), not an empty string.
        self.assertIn('Возврат "Не определена"', module)
        # The verdict attributes the base's intentional factor separately.
        self.assertIn("СтрокаНамеренногоИзмененияБазы", module)
        self.assertIn("Намеренное изменение базы", module)

    def test_unit_mismatch_blocks_raw_delta_with_explicit_reason(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        block = re.search(
            r"Процедура ДобавитьСравнениеПробДоПосле\(.*?КонецПроцедуры",
            module,
            re.S,
        )
        self.assertIsNotNone(block, "before/after function not found")
        body = block.group(0)
        # A raw difference across different units is misleading: report the
        # explicit reason instead of silently mixing units.
        self.assertIn("единицы различаются", body)
        self.assertIn("сравнение недоступно", body)
        # Both sides' units are named so the reader sees what diverged.
        self.assertIn("до: ", body)
        self.assertIn("после: ", body)

    def test_raw_before_after_values_are_shown(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn("ДобавитьСравнениеПробДоПосле", module)
        self.assertIn("индекс к бюджету", module)
        self.assertIn("ЗначениеМетрики", module)
        self.assertIn("ЕдиницаИзмерения", module)

    def test_verdict_wording_is_preserved(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        # Experiment results are rendered from the saved comparison projection.
        self.assertIn("ТекстПользователю", module)
        self.assertIn("СформироватьСравнениеПрогонаПоID", module)
        self.assertIn("ИсходныйПрогонДляСравнения", module)
        self.assertIn("КодОперацииДляСравнения", module)
        self.assertIn("Индекс набора: ×", module)
        self.assertNotIn("из 100", module)


if __name__ == "__main__":
    unittest.main()
