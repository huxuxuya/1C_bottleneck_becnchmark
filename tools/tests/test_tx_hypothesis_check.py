"""Static regression checks for the TX hypothesis-check entry point and the
comparability-protected comparison with the last full run (iteration 1).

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

    def test_server_point_exists_without_context(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertRegex(
            module,
            r"&НаСервереБезКонтекста\s*\n\s*Функция ПроверитьГипотезуФиксацииНаСервере\(\)",
            "the hypothesis check needs a server point without context",
        )

    def test_server_point_calls_catalog_codes_directly(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        block = re.search(
            r"Функция ПроверитьГипотезуФиксацииНаСервере\(\)(.*?)КонецФункции",
            module,
            re.S,
        )
        self.assertIsNotNone(block, "server point not found")
        body = block.group(1)
        self.assertIn(
            'БенчмаркДиагностикиBSL.ВыполнитьПоКоду("TX_SINGLE_COMMIT")', body
        )
        self.assertIn(
            'БенчмаркДиагностикиBSL.ВыполнитьПоКоду("TX_BATCH_COMMIT")', body
        )
        # No TX_SPLIT_COMMIT mapping in the form: the probes module handles
        # that defensively; the form calls catalog codes directly.
        self.assertNotIn("TX_SPLIT_COMMIT", body)
        # «Неизвестный код» from ВыполнитьПоКоду is caught as an input error,
        # not surfaced as a crash.
        self.assertIn("ОшибкаВвода", body)
        self.assertIn("ОписаниеОшибки()", body)

    def test_constraint_texts_are_present(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        block = re.search(
            r"Процедура ОтобразитьРезультатПроверкиГипотезы\(.*?КонецПроцедуры",
            module,
            re.S,
        )
        self.assertIsNotNone(block, "result display procedure not found")
        body = block.group(0)
        # (а) the pair measures 10 records; the run line uses 15 at scale 1.0.
        self.assertIn("10 записей", body)
        self.assertIn("не переносится на ран-строку напрямую", body)
        # (б) hypothesis check in one session, not a system change; the user
        # applies the change and does a comparable repeat run themselves.
        self.assertIn("а не изменение системы", body)
        self.assertIn("сопоставимый повторный замер", body)
        # (в) fixed measurement order can confound; confirm independently.
        self.assertIn("порядок замеров фиксирован", body)
        self.assertIn("независимым повтором", body)

    def test_states_value_unavailable_and_error(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        # Normal state: value + unit from the probe (ЕдиницаИзмерения), not a bare number.
        self.assertIn("РезультатПробы.ЕдиницаИзмерения", module)
        # «НЕДОСТУПНО» must carry the text from Детали, never «0».
        unavailable_block = re.search(
            r"Функция ОписатьПробуАдреснойПары\(.*?КонецФункции", module, re.S
        )
        self.assertIsNotNone(unavailable_block)
        body = unavailable_block.group(0)
        self.assertIn('"НЕДОСТУПНО: " + РезультатПробы.Текст', body)
        self.assertNotIn('Возврат "0"', body)
        # Error state: ОписаниеОшибки + retry suggestion, not counted as confirmation.
        self.assertIn("Ошибка: ", body)
        self.assertIn("повторите запуск", body)
        self.assertIn("не засчитана в подтверждение гипотезы", body)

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
        self.assertIn('"Совпало"', module)
        self.assertIn(
            "Неизвестно: прогон не имеет документа-подтверждения сопоставимости "
            "(старая запись или прогон не завершён)",
            module,
        )
        self.assertIn("Различается:", module)
        # No silent skip: when there are no candidates at all the form says so.
        self.assertIn(
            "Сравнение с прошлым прогоном недоступно: в регистре нет других прогонов",
            module,
        )
        # The base (ID/date/age) or an explicit reason is shown.
        self.assertIn("ОписатьБазуСравнения", module)
        self.assertIn("ПричинаПервогоОтказа", module)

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
        # Binding wording asserted by test_verdict_banner must survive the rewrite.
        self.assertIn("к бюджету", module)
        self.assertIn("100 = ровно в бюджете", module)
        self.assertIn("К прошлому полному прогону: средний индекс ", module)
        self.assertIn("ПредыдущаяСводка <> Неопределено", module)
        self.assertNotIn("из 100", module)


if __name__ == "__main__":
    unittest.main()
