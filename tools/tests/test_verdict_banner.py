"""Static regression checks for the diagnosis verdict banner and link strip."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
FORM_PATH = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
MODULE_PATH = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
RANNER_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"


class VerdictBannerTests(unittest.TestCase):
    def test_index_is_described_as_relative_to_budget(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertNotIn("из 100", module, "the open index must not be worded as 'out of 100'")
        self.assertIn("к бюджету", module)
        self.assertIn("100 = ровно в бюджете", module)
        # Timestamp/history anchors are also asserted by test_benchmark_form_command.
        self.assertIn("Прогон от ", module)
        # D5: «проверок: N» переименовано в «записей результата: N (включая
        # контекстные и ошибки)» — единый регистр, честное имя сущности.
        self.assertIn("записей результата: ", module)

    def test_summary_exposes_status_and_structured_bottleneck(self) -> None:
        source = RANNER_PATH.read_text(encoding="utf-8")
        self.assertIn('Вставить("ОбщийБалл"', source)
        self.assertIn('Вставить("КоличествоОцениваемыхПроб"', source)
        for field in (
            "МинимальныйИндекс",
            "ИндексУзкогоМеста",
            "КодУзкогоМеста",
            "НаименованиеУзкогоМеста",
            "СтатусСтенда",
            "НедостающиеКоды",
        ):
            self.assertIn(field, source, f"summary must return {field}")

        # Аддитивность: НедостающиеКоды добавлены в конец списка полей структуры,
        # порядок существующих полей не изменён; коды собираются из уже
        # существующего набора ОбязательныеКоды, без дублирования списка.
        self.assertIn('Вставить("НедостающиеКоды"', source)
        self.assertIn('Вставить("НедостающиеПроверки"', source)
        self.assertIn("НедостающиеКоды.Добавить(Код)", source)

        for status in (
            "Сбалансирован",
            "Есть замедление",
            "Критическое узкое место",
            "Неполный прогон",
        ):
            self.assertIn(status, source, f"summary must classify status {status}")

    def test_verdict_colors_are_set_at_runtime_not_via_style(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        # Волна 2, фаза 1: цвета состояний задаёт единственная ПалитраСостояния,
        # применяется к элементам в рантайме (Новый Цвет), не через style:TextColor.
        self.assertIn("Функция ПалитраСостояния(", module)
        self.assertIn("Элементы.ПлашкаВердикт.ЦветФона = Палитра.Фон;", module)
        self.assertIn("Элементы.ПлашкаВердикт.ЦветТекста = Палитра.Текст;", module)
        # Шрифт плашки задаётся в рантайме (не через style формы). Точка
        # назначения связана с источником: прямое построение ИЛИ объект,
        # который в этом же модуле создаётся через Новый Шрифт( (кэш шрифта
        # не привязывает тест к способу его хранения).
        font_assignment = re.search(
            r"Элементы\.ПлашкаВердикт\.Шрифт\s*=\s*([^;]+);", module
        )
        self.assertIsNotNone(
            font_assignment,
            "вердикт-плашка обязана получать шрифт в рантайме",
        )
        font_expr = font_assignment.group(1).strip()
        if not font_expr.startswith("Новый Шрифт("):
            self.assertRegex(
                font_expr,
                r"^[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z0-9_]*$",
                "шрифт плашки должен назначаться выражением-источником из модуля",
            )
            self.assertRegex(
                module,
                re.escape(font_expr) + r"\s*=\s*Новый Шрифт\(",
                "объект шрифта плашки должен создаваться через Новый Шрифт(",
            )

        form = FORM_PATH.read_text(encoding="utf-8")
        self.assertNotIn("style:TextColor", form, "8.5.1.1529 rejects style:TextColor")
        self.assertNotIn("<textColor>", form, "declare no colours in Form.form; set them at runtime")

    def test_link_cards_are_wired_and_colored_at_runtime(self) -> None:
        form = FORM_PATH.read_text(encoding="utf-8")
        for name in ("ГруппаЗвеньев", "ЗвеноКлиент", "ЗвеноКанал", "ЗвеноСервер", "ЗвеноСУБД"):
            self.assertIn(f"<name>{name}</name>", form)
        self.assertNotIn("<name>ПолосаЗвеньев</name>", form, "text strip replaced by cards")

        module = MODULE_PATH.read_text(encoding="utf-8")
        # D3: флаг частичного прогона прокидывается в карточки звена.
        self.assertIn("Процедура ОбновитьКарточкиЗвеньев(НеполныйПрогон = Ложь)", module)
        self.assertIn("Процедура ЗаполнитьКарточкуЗвена(", module)
        self.assertIn("Элементы.ГруппаЗвеньев.Видимость = Истина;", module)
        for link in ('"Клиент"', '"Клиент ↔ сервер"', '"Сервер 1С"', '"Сервер 1С ↔ СУБД"'):
            self.assertIn(f"Счетчики.Получить({link})", module)
        # Окраска карточек — через единую точку применения палитры (волна 2).
        self.assertIn("Процедура ПрименитьПалитруКЭлементу(", module)
        self.assertIn("Элемент.ЦветФона = Палитра.Фон;", module)
        self.assertIn("Элемент.ЦветТекста = Палитра.Текст;", module)

    def test_score_column_shows_value_or_dash(self) -> None:
        form = FORM_PATH.read_text(encoding="utf-8")
        self.assertIn("<name>БаллОтображение</name>", form)
        self.assertIn("<segments>Результаты.БаллОтображение</segments>", form)

        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn('НоваяСтрока.БаллОтображение = Формат(НоваяСтрока.Баллы, "ЧДЦ=1")', module)
        self.assertIn('НоваяСтрока.БаллОтображение = "—"', module)

    def test_coverage_share_column_is_computed(self) -> None:
        form = FORM_PATH.read_text(encoding="utf-8")
        self.assertIn("<name>ДоляПрямых</name>", form)
        self.assertIn("<segments>ПокрытиеПоЗвеньям.ДоляПрямых</segments>", form)

        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn("СтрокаПокрытия.ДоляПрямых = Окр(", module)

    def test_verdict_details_chain_and_collapsible_coverage(self) -> None:
        form = FORM_PATH.read_text(encoding="utf-8")
        self.assertIn("<name>ВердиктДетали</name>", form)
        self.assertIn("<name>ГруппаПокрытиеПодробно</name>", form)
        self.assertIn("<behavior>Collapsible</behavior>", form)
        self.assertIn("<collapsed>true</collapsed>", form)
        for arrow in ("Стрелка1", "Стрелка2", "Стрелка3"):
            self.assertIn(f"<name>{arrow}</name>", form)

        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn("Элементы.ВердиктДетали.Заголовок = СтрСоединить(СтрокиГлавногоРезультата, Символы.ПС);", module)

    def test_operation_status_line_does_not_duplicate_verdict(self) -> None:
        form = FORM_PATH.read_text(encoding="utf-8")
        self.assertIn("<name>СтатусШапки</name>", form)

        module = MODULE_PATH.read_text(encoding="utf-8")
        # Прогресс N/M живёт в поле выполнения, а не дублируется в
        # СтатусШапки; СтатусШапки показывает только предупреждения.
        self.assertIn("Элементы.ПолеГостьПрогрессВыполнения.Заголовок = ТекстПрогресса;", module)
        self.assertIn("Элементы.СтатусШапки.Заголовок =\n\t\t\tСтрСоединить(ТекстыПредупреждений, Символы.ПС);", module)
        self.assertIn("Элементы.СтатусШапки.Видимость = Ложь;", module)
        self.assertNotIn('Элементы.СтатусШапки.Заголовок = "Статус: " + Сводка.СтатусСтенда;', module)

    def test_bsl_and_042_commands_show_progress_and_block(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        for proc in ("ВыполнитьВсеДиагностикиBSL", "ВыполнитьПробу042"):
            block = re.search(rf"Процедура\s+{proc}\(Команда\).*?КонецПроцедуры", module, re.S)
            self.assertIsNotNone(block, f"{proc} not found")
            body = block.group(0)
            self.assertIn("УстановитьКнопкиПрогонаДоступны(Ложь)", body)
            self.assertIn("УстановитьКнопкиПрогонаДоступны(Истина)", body)
            self.assertIn('Элементы.ПаспортСреды.Заголовок = "Идёт', body)

    def test_system_passport_panel_is_present_and_wired(self) -> None:
        form = FORM_PATH.read_text(encoding="utf-8")
        self.assertIn("<name>ГруппаПаспортСистемы</name>", form)
        self.assertIn("<name>ПаспортСистемыТекст</name>", form)
        # Ids must stay unique — EDT silently ignores duplicates.
        # formCommands have a separate id namespace; check element ids only.
        ids = re.findall(r"<id>(\d+)</id>", form)
        element_ids = [i for i in ids if int(i) >= 100]
        duplicates = {i for i in element_ids if element_ids.count(i) > 1}
        self.assertFalse(duplicates, f"duplicate form element ids: {duplicates}")

        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn("Процедура ОбновитьПаспортСистемыНаСервере()", module)
        self.assertIn("Функция ОписатьПаспортСистемы(", module)
        self.assertIn("Элементы.ПаспортСистемыТекст.Заголовок = ЗаголовокПаспорта;", module)
        # Panel refreshes on form open and after native CPU runs save passports.
        self.assertGreaterEqual(module.count("ОбновитьПаспортСистемыНаСервере();"), 3)

    def test_state_palette_is_single_source(self) -> None:
        # Волна 2, фаза 1: «цвет = ровно одно состояние». RGB-пары состояний
        # должны жить только в ПалитраСостояния; дубли в Module.bsl —
        # источник рассинхрона (было: два независимых набора в
        # УстановитьЦветаВердикта и ЗаполнитьКарточкуЗвена).
        module = MODULE_PATH.read_text(encoding="utf-8")
        palette = re.search(
            r"Функция ПалитраСостояния\(.*?КонецФункции", module, re.S
        )
        self.assertIsNotNone(palette, "ПалитраСостояния not found")
        palette_body = palette.group(0)
        self.assertEqual(palette_body.count("Новый Цвет("), 8)  # 4 пары Фон+Текст
        # Вне тела палитры — ни одного прямого конструирования цвета
        # состояний: только через ПалитраСостояния.
        outside = module.replace(palette_body, "")
        self.assertNotIn("Новый Цвет(226, 243, 226)", outside)
        self.assertNotIn("Новый Цвет(255, 245, 208)", outside)
        self.assertNotIn("Новый Цвет(255, 226, 226)", outside)
        self.assertNotIn("Новый Цвет(240, 240, 240)", outside)
        # И потребители используют единую точку применения.
        self.assertIn("ПрименитьПалитруКЭлементу", outside)
        self.assertIn("ПалитраСостояния(", outside)

    def test_extended_native_run_repoints_form_run_id(self) -> None:
        # Панель паспорта и таблица читают регистры по ИдентификаторуПрогона
        # формы; расширенный нативный прогон обязан перепривязать его к
        # своему ID до обновлений, иначе панель показывает fallback,
        # хотя паспорт уже сохранён (runtime-баг на Bench086, 10.12.2026).
        module = MODULE_PATH.read_text(encoding="utf-8")
        block = re.search(
            r"Процедура ЗавершитьСборНативныхДиагностикИПаспортаCPU\(.*?КонецПроцедуры",
            module,
            re.S,
        )
        self.assertIsNotNone(block, "ЗавершитьСборНативныхДиагностикИПаспортаCPU not found")
        # Перепривязка к своему ID прогона нативных диагностик; точное
        # имя переменной (CPU/ЦП) — деталь реализации, связка обязательна.
        self.assertRegex(
            block.group(0),
            r"ИдентификаторПрогона\s*=\s*ИдентификаторНативногоПрогона\w+;",
        )

    def test_comparison_uses_explicit_saved_run_link(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        form = FORM_PATH.read_text(encoding="utf-8")
        self.assertIn("ИсходныйПрогонДляСравнения", module)
        self.assertIn("КодОперацииДляСравнения", module)
        self.assertIn("СформироватьСравнениеПрогонаПоID", module)
        self.assertIn("ПросматриваемыйПрогонДляСравнения", form)
        self.assertIn("Form.Command.ОткрытьСравнениеСохранённогоПрогона", form)
        self.assertNotIn("База: последний сопоставимый полный прогон", module)


if __name__ == "__main__":
    unittest.main()
