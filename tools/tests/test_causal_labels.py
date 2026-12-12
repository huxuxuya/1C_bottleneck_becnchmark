"""Anti-regress static checks for causal text defects D1–D7 (audit benchmark-probes).

Each defect from the causal-caption audit of the first screen is pinned here as a
static contract on the form module, so a future edit cannot silently regress the
wording without failing this suite:

- D1: link cards describe saved evidence rows without implying plan completeness
  or a performance verdict, and count timer-accuracy rows separately.
- D2: triage only follows a valid direct deviation and cites its source.
- D3: "нет данных" replaced by honest cause + next step, split between partial
  and missing-link cases; the partial flag is threaded from the summary.
- D4: partial run names missing checks and their recorded cause.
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

    def test_d1_link_card_coverage_does_not_encode_performance(self) -> None:
        # Coverage counts evidence categories only; performance belongs to verdict.
        self.assertRegex(
            self.module,
            r'РезультатСтруктуры\.Вставить\("Прямые", 0\);\s*'
            r'РезультатСтруктуры\.Вставить\("Контекст", 0\);\s*'
            r'РезультатСтруктуры\.Вставить\("Недоступно", 0\);\s*'
            r'РезультатСтруктуры\.Вставить\("Точность", 0\);\s*'
            r'РезультатСтруктуры\.Вставить\("Ошибки", 0\);\s*'
            r'РезультатСтруктуры\.Вставить\("БезКлассификации", 0\);',
        )
        self.assertNotIn("МинИндекс", self.module)
        card = re.search(r"Процедура ЗаполнитьКарточкуЗвена\(.*?КонецПроцедуры", self.module, re.S)
        self.assertIsNotNone(card)
        self.assertIn('ПрименитьПалитруКЭлементу(Элемент, "Нет данных");', card.group(0))
        self.assertIn('ТекстЗвена = "Прямые измерения: "', card.group(0))

    def test_d1_link_card_text_is_explicit(self) -> None:
        self.assertIn('"Прямые измерения: "', self.module)
        self.assertIn('" из "', self.module)
        self.assertIn('" сохранённых строк ("', self.module)
        self.assertIn('"% прямых строк)"', self.module)
        self.assertIn('" · недостаточная точность: "', self.module)
        self.assertIn("состав уже сохранённых строк", self.module)
        self.assertNotIn("· покрытие", self.module)
        self.assertIn('ТекстЗвена = "Прямых измерений нет · контекст: "', self.module)

    def test_d2_hint_is_gated_on_signal_and_cites_source(self) -> None:
        triage = re.search(
            r"Функция СформироватьПодсказкуТриассаНаСервере\(\).*?КонецФункции",
            self.module,
            re.S,
        )
        self.assertIsNotNone(triage)
        body = triage.group(0)
        # Context and errors cannot trigger an action, even with stale numbers.
        self.assertIn('Классификация.ТипСвидетельства <> "Прямое измерение"', body)
        self.assertIn("СтрокаРезультата.Индекс <= 0", body)
        self.assertIn("СтрокаРезультата.Индекс >= 100", body)
        self.assertIn("СтрокаРезультата.ЗначениеМетрики <= 0", body)
        self.assertIn('СтатусВерхний <> "ЗАМЕДЛЕНИЕ"', body)
        self.assertIn('СтатусВерхний <> "УЗКОЕМЕСТО"', body)
        # Source citation: probe name + index + action.
        self.assertIn('Сообщение = "Сигнал: " + ИмяПробы + " — индекс "', body)
        self.assertIn('+ Формат(СтрокаРезультата.Индекс, "ЧДЦ=0") + "% к бюджету → "', body)
        # Guard (страховка): при незаполненном/<=0 индексе — честное «не
        # рассчитан» вместо пустой интерполяции. Истинный Null недостижим ни из
        # регистра (типизированное МенеджерЗаписи свойство приводит к 0), ни из
        # JSON-импорта (валидация отклоняет null), поэтому ветка пинится здесь
        # статик-тестом — guard не должен исчезнуть молча.
        self.assertIn("ЗначениеЗаполнено(СтрокаРезультата.Индекс)", body)
        self.assertIn('"Сигнал: " + ИмяПробы + " — индекс не рассчитан → "', body)
        # When no hint exists, the fallback is honest navigation, not a hint.
        self.assertIn('"Отклонений от бюджета нет. Детали доступны во вкладке «Детали проверок»."', self.module)

    def test_d3_no_data_texts_state_cause_and_next_step(self) -> None:
        self.assertIn('"Частичный прогон — звено не измерялось"', self.module)
        self.assertIn(
            '"Проверок звена нет в этом прогоне — нажмите «Запустить диагностику»"',
            self.module,
        )
        # The flag is threaded from the summary status to every card.
        self.assertIn('Процедура ОбновитьКарточкиЗвеньев(НеполныйПрогон = Ложь)', self.module)
        self.assertIn('Процедура ЗаполнитьКарточкуЗвена(Элемент, Знач Заголовок, Знач Счетчики, НеполныйПрогон = Ложь)', self.module)
        self.assertIn('ОбновитьКарточкиЗвеньев(Сводка.СтатусСтенда = "Неполный прогон");', self.module)

    def test_d4_partial_run_lists_missing_codes(self) -> None:
        # Structured per-probe states avoid choosing an arbitrary duplicate row.
        self.assertIn("Сводка.НедостающиеПроверки", self.module)
        self.assertIn('НедостающаяПроверка.Состояние', self.module)
        self.assertIn('НедостающаяПроверка.Причина', self.module)
        self.assertIn('НедостающаяПроверка.СледующийШаг', self.module)
        self.assertIn('"Проверка не запускалась"', self.module)
        self.assertIn('"Проверка «" + ИмяНедостающейПробы + "» не запускалась."', self.module)
        self.assertIn('"Измерение без бюджета"', self.module)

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
        # The aggregate names its statistic and baseline.
        self.assertIn('"Индекс набора: ×"', self.module)
        self.assertIn('" к бюджету; геометрическое среднее "', self.module)
        self.assertIn('" прямых проб; 100 = бюджет, выше — быстрее."', self.module)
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
