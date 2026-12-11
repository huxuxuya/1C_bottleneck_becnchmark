"""Anti-regress static checks for causal text defects D1–D7 (audit benchmark-probes).

Each defect from the causal-caption audit of the first screen is pinned here as a
static contract on the form module, so a future edit cannot silently regress the
wording without failing this suite:

- D1: link card color follows the MINIMUM direct index of the link, and the state
  is duplicated in words (readable without color).
- D2: triage hint forms only when there is a signal (index < 100 or status
  Замедление/УзкоеМесто) and cites its source ("Сигнал: <probe> — индекс N% ...").
- D3: "нет данных" replaced by honest cause + next step, split between partial
  and missing-link cases; the partial flag is threaded from the summary.
- D4: partial run names the missing probe codes from the runner contract
  (Сводка.НедостающиеКоды), not just the "6 из 7" counter.
- D5: run record count is named as what it is ("записей результата ... including
  contextual and errors"), single case, timestamp with hours.
- D6: passport OS names whose OS it is and keeps the version (up to 3 tokens).
- D7: the strip duplicates the exact multiplier as text ("×N к бюджету") and the
  averaged metric is named with its method (геометрическое среднее, 100 = budget).
"""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
FORM_PATH = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
MODULE_PATH = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"


class CausalLabelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.module = MODULE_PATH.read_text(encoding="utf-8")

    def test_d1_link_card_color_follows_minimum_direct_index(self) -> None:
        # The counting structure must carry the minimum direct index.
        self.assertIn(
            'Новый Структура("Прямые,Контекст,Недоступно,Ошибки,МинИндекс",\n'
            "\t\t\t\t0, 0, 0, 0, 101)",
            self.module,
        )
        self.assertIn("Значения.МинИндекс = Результат.Индекс;", self.module)
        # Color decision uses the index thresholds, not mere presence.
        self.assertIn('ИначеЕсли Счетчики.МинИндекс < 50 Тогда\n\t\tСостояние = "Критично";', self.module)
        self.assertIn('ИначеЕсли Счетчики.МинИндекс < 100 Тогда\n\t\tСостояние = "Внимание";', self.module)
        # State is duplicated in words — readable without color.
        self.assertIn('СловоСостояния = "критично";', self.module)
        self.assertIn('СловоСостояния = "внимание";', self.module)
        self.assertIn('СловоСостояния = "в бюджете";', self.module)

    def test_d1_link_card_text_is_explicit(self) -> None:
        self.assertIn('"Прямых измерений: "', self.module)
        self.assertIn('" проверок (покрытие "', self.module)
        self.assertIn("%) — ", self.module)

    def test_d2_hint_is_gated_on_signal_and_cites_source(self) -> None:
        # Gate: hint forms only when a signal exists.
        self.assertIn(
            'ЕстьСигнал = (СтрокаРезультата.Индекс >= 0 И СтрокаРезультата.Индекс < 100)\n'
            '\t\t\t\tИли СтатусВерхний = "ЗАМЕДЛЕНИЕ"\n'
            '\t\t\t\tИли СтатусВерхний = "УЗКОЕМЕСТО";',
            self.module,
        )
        self.assertIn("Если Не ЕстьСигнал Тогда\n\t\t\t\tПродолжить;\n\t\t\tКонецЕсли;", self.module)
        # Source citation: probe name + index + action.
        self.assertIn('Сообщение = "Сигнал: " + ИмяПробы + " — индекс "', self.module)
        self.assertIn('+ Формат(СтрокаРезультата.Индекс, "ЧДЦ=0") + "% к бюджету → "\n'
                      '\t\t\t\t+ Правило.Сообщение;', self.module)
        # When no hint exists, the fallback is honest navigation, not a hint.
        self.assertIn(
            '"Нажмите на звено в таблице справа, чтобы открыть его проверки."',
            self.module,
        )

    def test_d3_no_data_texts_state_cause_and_next_step(self) -> None:
        self.assertIn('"Частичный прогон — звено не измерялось"', self.module)
        self.assertIn(
            '"Проверок звена нет в этом прогоне — запустите «Полная диагностика + индекс»"',
            self.module,
        )
        # The flag is threaded from the summary status to every card.
        self.assertIn('Процедура ОбновитьКарточкиЗвеньев(НеполныйПрогон = Ложь)', self.module)
        self.assertIn('Процедура ЗаполнитьКарточкуЗвена(Элемент, Знач Заголовок, Знач Счетчики, НеполныйПрогон = Ложь)', self.module)
        self.assertIn('ОбновитьКарточкиЗвеньев(Сводка.СтатусСтенда = "Неполный прогон");', self.module)

    def test_d4_partial_run_lists_missing_codes(self) -> None:
        # Codes come from the runner contract — no extension of the contract.
        self.assertIn("Сводка.НедостающиеКоды", self.module)
        self.assertIn('" — не хватает: " + Сводка.НедостающиеКоды', self.module)

    def test_d5_record_count_is_named_and_single_case(self) -> None:
        self.assertIn('" · записей результата: "', self.module)
        self.assertIn('" (включая контекстные и ошибки)"', self.module)
        # Single case: the old capitalised branch must be gone.
        self.assertNotIn('" Проверок: "', self.module)
        # Timestamp keeps hours.
        self.assertIn('"ДЛФ=ДТ"', self.module)

    def test_d6_passport_os_names_owner_and_keeps_version(self) -> None:
        self.assertIn('" · ОС сервера 1С: " + ОписаниеОС', self.module)
        # Up to three significant tokens of ВерсияОС, not just the first.
        self.assertIn("КоличествоТокеновОС = Мин(КускиОС.Количество(), 3);", self.module)
        # The single-token truncation must be gone.
        self.assertNotIn('КраткаяОС = ?', self.module)

    def test_d7_multiplier_is_visible_and_method_is_named(self) -> None:
        # The bar duplicates the exact multiplier as text.
        self.assertIn('"[\" + Результат + \"] ×" + Формат(Множитель, "ЧДЦ=1") + " к бюджету"', self.module)
        # The averaged metric names its method and baseline.
        self.assertIn('"Средний индекс прямых проб: ×"', self.module)
        self.assertIn('" к бюджету (геометрическое среднее "', self.module)
        self.assertIn('" проб; 100 = в бюджете, выше — быстрее)"', self.module)
        # The old "average speed" wording and the duplicate percent are gone.
        self.assertNotIn("Средняя скорость", self.module)
        self.assertNotIn('"ЧДЦ=0") + "% к бюджету"', self.module)

    def test_no_hyphenated_identifiers(self) -> None:
        # Живое подтверждение 11.12.2026: «Кол-воТокеновОС» в Module.bsl дало
        # «Ошибка инициализации модуля … (2256,5): Неопознанный оператор» —
        # дефис внутри имени парсится как минус. EDT экспорт (exit 0) это не
        # поймал; ловим статически на всём модуле.
        offenders = []
        for number, line in enumerate(self.module.splitlines(), 1):
            code = re.sub(r'"[^"]*"', '""', line)      # string literals
            code = re.sub(r"'[^']*'", "''", code)
            code = re.split(r"//", code, 1)[0]          # line comments
            if re.search(r"[А-Яа-яЁё][а-яёЁ]+-[а-яёЁ]+", code):
                offenders.append((number, line.strip()))
        self.assertEqual([], offenders, f"дефис в идентификаторах: {offenders}")

    def test_all_new_logic_stays_inside_existing_form_elements(self) -> None:
        # D1–D7 are text/logic edits only: no new form elements were required.
        form = FORM_PATH.read_text(encoding="utf-8")
        for name in ("ЗвеноКлиент", "ЗвеноКанал", "ЗвеноСервер", "ЗвеноСУБД",
                     "ВердиктДетали", "ПодсказкаВердикт", "ПаспортСреды"):
            self.assertIn(f"<name>{name}</name>", form)


if __name__ == "__main__":
    unittest.main()