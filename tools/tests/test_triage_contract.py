"""Static contracts for the persisted, source-linked 059/060 follow-up pair."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
RUNNER_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"
YAXUNIT_PATH = (
    ROOT
    / "edt/BenchmarkTests/src/CommonModules/Тест_АдреснаяПараФиксации/Module.bsl"
)


def block(source: str, declaration: str, ending: str = "КонецФункции") -> str:
    match = re.search(re.escape(declaration) + r"(.*?)" + re.escape(ending), source, re.S)
    if not match:
        raise AssertionError(f"missing BSL block: {declaration}")
    return match.group(0)


class PersistedTxTriageContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = RUNNER_PATH.read_text(encoding="utf-8")
        self.yaxunit = YAXUNIT_PATH.read_text(encoding="utf-8")

    def triage_function(self, name: str) -> str:
        return block(self.runner, f"Функция {name}(")

    def test_triage_function_is_exported_with_required_parameters(self) -> None:
        signature = re.search(
            r"Функция СформироватьТриажПоОтклонению\((.*?)\)\s*Экспорт",
            self.runner,
            re.S,
        )
        self.assertIsNotNone(signature, "triage function must be exported")
        for expected in ("ЗначениеМетрики", "ЦелевоеЗначение", "КодПробы", "СтатусПробы"):
            self.assertIn(expected, signature.group(1))

    def test_normal_error_missing_data_get_different_actions(self) -> None:
        body = self.triage_function("СформироватьТриажПоОтклонению")
        for state in ("Штатные", "Ошибочные", "Отсутствующие", "Отклонение"):
            self.assertIn(f'СостояниеДанных = "{state}"', body)
        self.assertIn("Зафиксируйте замер как эталон стенда", body)
        self.assertIn("не делайте выводов из чисел этого замера", body)
        self.assertIn("не подставляйте числа", body)

    def test_hypothesis_is_about_whole_segment_not_component(self) -> None:
        body = self.triage_function("СформироватьТриажПоОтклонению")
        self.assertIn("ЦЕЛИКОМ", body)
        self.assertIn("Результат.ДиагностикаПоКомпонентуИсключена = Истина", body)
        self.assertIn("конкретный компонент внутри участка по этому замеру не диагностируется", body)

    def test_first_iteration_uses_tx_pair_and_038_as_contextual_proxy(self) -> None:
        self.assertIn(
            'Возврат "TX_SINGLE_COMMIT;TX_BATCH_COMMIT"',
            self.triage_function("КодДоступнойПроверкиДляУчастка"),
        )
        self.assertIn(
            'Возврат "FILE_FLUSH_ACK"',
            self.triage_function("КодДоступнойПроверкиДляУчастка"),
        )
        condition = self.triage_function("УсловиеПроведенияПроверки")
        self.assertIn("контекстный BSL-замер временного файла", condition)
        self.assertIn("targetPath → mount/device", condition)
        self.assertIn("не подтверждает и не опровергает задержку WAL", condition)
        self.assertIn("один фактор за раз", condition)

    def test_triage_reuses_catalog_classifier_and_real_probe_entry_point(self) -> None:
        body = self.triage_function("СформироватьТриажПоОтклонению")
        self.assertIn("БенчмаркДиагностикиBSL.ПолучитьКаталог()", body)
        self.assertIn("БенчмаркДиагностикиBSL.КлассифицироватьКод(", body)
        self.assertIn("БенчмаркДиагностикиBSL.ВыполнитьПоКоду", self.runner)

    def test_refutation_and_remeasure_criteria_present(self) -> None:
        refutation = self.triage_function("ОпровергающееНаблюдение")
        self.assertIn("опровергается", refutation)
        body = self.triage_function("СформироватьТриажПоОтклонению")
        self.assertIn("ОпровергающееНаблюдение", body)
        self.assertIn("КритерийПовторногоЗамера", body)
        self.assertIn("одного фактора", body)

    def test_interpretation_of_outcomes_present(self) -> None:
        interpretation = self.triage_function("ИнтерпретацияИсходовПроверки")
        self.assertIn("эффект пакетирования подтверждён", interpretation)
        self.assertIn("не устанавливает причину отклонения 059", interpretation)

    def test_tx_pair_refutation_accounts_for_timer_resolution(self) -> None:
        refutation = self.triage_function("ОпровергающееНаблюдение")
        self.assertIn("1 мс", refutation)
        self.assertIn("ДлительностьМс > 0", refutation)
        self.assertIn("ниже разрешения измерения", refutation)
        interpretation = self.triage_function("ИнтерпретацияИсходовПроверки")
        self.assertIn("Форма рассчитывает числовую разницу по сохранённым повторам", interpretation)
        self.assertNotIn("раннер численного сопоставления 059/060 не делает", interpretation)
        self.assertIn("1 мс", interpretation)

    def test_038_condition_discloses_proxy_workload_and_path_limits(self) -> None:
        condition = self.triage_function("УсловиеПроведенияПроверки")
        self.assertIn("общее время открытия, записи 4 МиБ", condition)
        self.assertIn("Путь и устройство не сопоставлены с ИБ или", condition)
        self.assertIn("fsync и долговечность не подтверждены", condition)
        self.assertIn("не подтверждает и не опровергает задержку WAL", condition)
        self.assertIn("Нативную 038 рассматривайте только", condition)

    def test_038_interpretation_cannot_localize_or_exclude_wal_latency(self) -> None:
        interpretation = self.triage_function("ИнтерпретацияИсходовПроверки")
        refutation = self.triage_function("ОпровергающееНаблюдение")
        mechanism = self.triage_function("МеханизмУчастка")
        self.assertIn("не имеет бюджета для WAL/журнала СУБД", interpretation)
        self.assertIn("не подтверждает задержку WAL", interpretation)
        self.assertIn("быстрый результат её не опровергает", interpretation)
        self.assertIn("точный путь WAL, mount/device", interpretation)
        self.assertIn("не опровергает гипотезу о задержке WAL", refutation)
        self.assertIn("контекстное измерение общей операции с временным файлом", mechanism)

    def test_over_budget_sets_excess_percent(self) -> None:
        body = self.triage_function("СформироватьТриажПоОтклонению")
        self.assertIn("ПревышениеПроцентов", body)
        self.assertIn("ЗначениеМетрики / ЦелевоеЗначение - 1", body)

    def test_exact_precision_status_is_not_scored_and_has_actionable_state(self) -> None:
        summary_state = block(
            self.runner,
            "Функция СостояниеСтрокиНеполногоРезультата(",
        )
        self.assertIn('Статус = "НЕДОСТАТОЧНАЯ ТОЧНОСТЬ"', summary_state)
        scored_statuses = block(
            self.runner,
            "Функция СтатусСтрокиЯвляетсяОцениваемым(",
        )
        self.assertNotIn("НЕДОСТАТОЧНАЯ ТОЧНОСТЬ", scored_statuses)

        reason = block(self.runner, "Функция ПричинаСтрокиНеполногоРезультата(")
        self.assertIn('Статус = "НЕДОСТАТОЧНАЯ ТОЧНОСТЬ"', reason)
        self.assertIn("числовое значение не подтверждает производительность", reason)
        next_step = block(self.runner, "Функция СледующийШагДляНеполногоРезультата(")
        self.assertIn('Состояние = "Недостаточная точность"', next_step)
        self.assertIn("Увеличьте объём измеряемой серии", next_step)

        triage = self.triage_function("СформироватьТриажПоОтклонению")
        self.assertIn('СтатусВерхний = "НЕДОСТАТОЧНАЯ ТОЧНОСТЬ"', triage)

    def test_api_validates_source_and_source_code_before_running(self) -> None:
        body = block(
            self.runner,
            "Функция ВыполнитьАдреснуюПаруФиксации(",
        )
        self.assertIn('Код <> "TX_SPLIT_COMMIT" И Код <> "TX_BATCH_COMMIT"', body)
        self.assertIn("ПолучитьСсылкуПрогона", body)
        self.assertIn("СтрокаИсточника.Статус <> \"Замедление\"", body)
        self.assertIn("СтрокаИсточника.Индекс >= 100", body)
        self.assertIn("СтрокаИсточника.ЗначениеМетрики <= 0", body)
        self.assertIn("не является прямым отклонением", body)

    def test_pair_uses_source_scale_standard_workload_and_alternating_medians(self) -> None:
        body = block(self.runner, "Функция ВыполнитьАдреснуюПаруФиксации(")
        self.assertIn("Масштаб = СсылкаНаИсходныйПрогон.МасштабНагрузки", body)
        self.assertIn("ЧислоЗаписей = Макс(2, Цел(15 * Масштаб))", body)
        self.assertIn("КоличествоПовторов = 3", body)
        self.assertIn("ВыполнитьОдинПовторTXПары", body)
        self.assertIn("СводкаПовторовTX(\"TX_TRIAGE_SINGLE\"", body)
        self.assertIn("СводкаПовторовTX(\"TX_TRIAGE_BATCH\"", body)
        self.assertNotIn("ВыполнитьПоКоду", body)
        repeat = block(self.runner, "Процедура ВыполнитьОдинПовторTXПары(", ending="КонецПроцедуры")
        self.assertIn("ПервыйВПовтореTXПары(НомерПовтора)", repeat)

    def test_diagnostic_profile_persists_relation_without_scoring(self) -> None:
        body = block(self.runner, "Функция ВыполнитьАдреснуюПаруФиксации(")
        self.assertIn('"server", "tx-triage", ПланПрогона', body)
        self.assertIn(";source_run_id=", body)
        self.assertIn(";source_probe_code=", body)

        save = block(
            self.runner,
            "Процедура СохранитьРезультатАдреснойПарыФиксации(",
            ending="КонецПроцедуры",
        )
        self.assertIn("МенеджерЗаписи.ЦелевоеЗначение = 0", save)
        self.assertIn("МенеджерЗаписи.Баллы = 0", save)
        self.assertIn("МенеджерЗаписи.Индекс = 0", save)
        self.assertIn("score_weight=0", self.runner)
        self.assertNotIn("source_run_id=", save)
        self.assertNotIn("source_probe_code=", save)
        self.assertNotIn("diagnostic_run_id=", save)
        self.assertIn('";work_records=" + Строка(ЧислоЗаписей)', body)
        self.assertIn('";repeats=" + Строка(КоличествоПовторов)', body)

    def test_address_pair_delta_uses_arithmetic_absolute_value(self) -> None:
        body = block(
            self.runner,
            "Процедура СформироватьВыводАдреснойПарыФиксации(",
            ending="КонецПроцедуры",
        )
        self.assertIn("ЗначениеРазницы = Дельта;", body)
        self.assertIn("Если ЗначениеРазницы < 0 Тогда", body)
        self.assertIn("ЗначениеРазницы = -ЗначениеРазницы;", body)
        self.assertIn("Формат(ЗначениеРазницы,", body)
        self.assertNotRegex(self.runner, r"\b(?:Абс|Модуль)\s*\(")

    def test_reader_matches_source_independently_of_profile_field_order(self) -> None:
        self.assertRegex(
            self.runner,
            r'Функция ПолучитьАдреснуюПаруФиксации\(Знач ИдентификаторИсходногоПрогона,\s*'
            r'Знач КодИсходнойПробы = ""\) Экспорт',
        )
        reader = block(self.runner, "Функция НайтиПоследнийIDАдреснойПарыФиксации(")
        self.assertIn("Прогон.СнимокПлана ПОДОБНО &МаскаПрофиля", reader)
        self.assertIn("Прогон.СнимокПлана ПОДОБНО &МаскаИсточника", reader)
        self.assertIn('"%profile=tx-triage;%"', reader)
        self.assertIn('"%source_run_id="', reader)
        self.assertIn("+ КодИсходнойПробы + \"%\"", reader)
        self.assertIn('"TX_SPLIT_COMMIT"', reader)
        self.assertIn('"TX_BATCH_COMMIT"', reader)

        latest = block(
            self.runner,
            "Функция ПолучитьПоследнийИдентификаторПрогона() Экспорт",
        )
        self.assertIn("ЛЕВОЕ СОЕДИНЕНИЕ Документ.ПрогонИспытаний", latest)
        self.assertIn("НЕ ПОДОБНО &МаскаАдресногоПрофиля", latest)
        self.assertIn('"%profile=tx-triage%"', latest)

        active = block(self.runner, "Функция ПолучитьАктивныйПрогон() Экспорт")
        for field in (
            'Вставить("Идентификатор", "")',
            'Вставить("КоличествоАктивных", 0)',
            'Вставить("СостояниеПодтверждения", "Нет")',
            'Вставить("ДатаПоследнейЗаписи", Неопределено)',
            'Вставить("КоличествоЗаписано", 0)',
            'Вставить("РазмерПлана", 0)',
            'Вставить("Причина", "")',
            'Вставить("ИдентификаторФоновогоЗадания", "")',
        ):
            self.assertIn(field, active)
        self.assertIn('"Выполняется"', active)
        self.assertNotIn('"%profile=baseline%"', active)
        self.assertIn('"profile") = "tx-triage"', active)
        self.assertIn('Результат.Идентификатор = ""', active)
        self.assertIn('Результат.СостояниеПодтверждения = "Конфликт"', active)

    def test_running_legacy_without_profile_is_a_visible_unknown_blocker(self) -> None:
        active = block(self.runner, "Функция ПолучитьАктивныйПрогон() Экспорт")
        progress = block(
            self.runner,
            "Функция ПолучитьПрогрессПрогона(Знач ИдентификаторПрогона,",
        )
        self.assertNotIn("МаскаBaseline", active)
        self.assertIn('Прогон.Статус = &СтатусВыполняется', active)
        self.assertIn("ЗначениеПараметраСнимкаПлана(", active)
        self.assertIn('Выборка.СнимокПлана, "profile") = "tx-triage"', active)
        self.assertIn('"profile") <> "baseline"', progress)
        self.assertIn('Legacy-прогон не содержит явного профиля baseline', progress)
        for field in (
            "Результат.Идентификатор = ИдентификаторКандидата",
            "Результат.ДатаПоследнейЗаписи = ПрогрессКандидата.ДатаПоследнейЗаписи",
            "Результат.КоличествоЗаписано = ПрогрессКандидата.КоличествоЗаписано",
            "Результат.РазмерПлана = ПрогрессКандидата.РазмерПолногоПрогона",
            "Результат.СостояниеПодтверждения = ПрогрессКандидата.ПодтвержденностьЗадания",
        ):
            self.assertIn(field, active)

        self.assertIn(
            '.ДобавитьСерверныйТест("Тест_АктивныйПрогон_LegacyБезПрофиляБлокируетЗапуск")',
            self.yaxunit,
        )
        self.assertIn('ДокументПрогона.СнимокПлана = "schema=1.0;method=0.0.3;scale=0.05"', self.yaxunit)
        self.assertIn('ДокументПрогона.ИдентификаторФоновогоЗадания = ""', self.yaxunit)
        self.assertIn("ДокументПрогона.ФоновоеЗаданиеПодготовлено = Ложь", self.yaxunit)
        self.assertIn("АктивныйПрогон.Идентификатор).Равно(ИдентификаторПрогона)", self.yaxunit)
        self.assertIn("АктивныйПрогон.ДатаПоследнейЗаписи", self.yaxunit)

    def test_running_status_requires_exact_fresh_uuid_and_legacy_is_unknown(self) -> None:
        progress = block(
            self.runner,
            "Функция ПолучитьПрогрессПрогона(Знач ИдентификаторПрогона,",
        )
        self.assertIn('ПодтвержденностьЗадания = "Не подтверждено"', progress)
        self.assertIn('СтатусПрогона = "Не подтверждено"', progress)
        self.assertIn('ДатаПоследнейЗаписи', progress)
        self.assertIn('ИдентификаторФоновогоЗаданияПодсказка = ""', progress)
        self.assertIn('ПроверитьФоновоеЗаданиеПрогона(', progress)
        self.assertIn('КандидатыЗаданий = ПолучитьАктивныеЗаданияПрогона(ИдентификаторПрогона)', progress)
        checker = block(
            self.runner,
            "Функция ПроверитьФоновоеЗаданиеПрогона(",
        )
        self.assertIn("ФоновыеЗадания.НайтиПоУникальномуИдентификатору", checker)
        self.assertIn("Новый УникальныйИдентификатор(\n\t\t\tИдентификаторФоновогоЗадания)", checker)
        self.assertIn('ФоновоеЗадание.ИмяМетода <> "БенчмаркРаннер.ВыполнитьПрогонВФоне"', checker)
        self.assertIn('ФоновоеЗадание.Наименование <> "Бенчмарк: прогон " + ИдентификаторПрогона', checker)
        self.assertIn("СостояниеФоновогоЗадания.Активно", checker)
        self.assertIn('UUID фонового задания не сохранён (legacy-прогон)', checker)
        self.assertNotIn(".Записать()", checker)
        self.assertIn("ДокументПрогона.ФоновоеЗаданиеПодготовлено Тогда", progress)
        self.assertIn("Legacy-прогон не содержит UUID фонового задания", progress)
        legacy_start = progress.index('ПричинаЗавершения = "Legacy-прогон не содержит UUID фонового задания')
        legacy_branch = progress[legacy_start : progress.index("КонецЕсли;", legacy_start)]
        self.assertNotIn("ПолучитьАктивныеЗаданияПрогона", legacy_branch)

        terminal_sync = block(self.runner, "Функция СинхронизироватьОборванныйПрогон(")
        self.assertIn('ДокументПрогона.Статус <> "Выполняется"', terminal_sync)
        self.assertIn("Не ДокументПрогона.ФоновоеЗаданиеПодготовлено", terminal_sync)
        self.assertIn(
            "ПустаяСтрока(ДокументПрогона.ИдентификаторФоновогоЗадания)\n\t\t\tИли ДокументПрогона.ИдентификаторФоновогоЗадания <> UUIDТерминальногоЗадания",
            terminal_sync,
        )
        self.assertIn('ДокументПрогона.Статус = "Частично завершён"', terminal_sync)
        self.assertIn("СинхронизироватьОборванныйПрогон(", progress)

    def test_legacy_document_with_exact_terminal_uuid_stays_unknown_and_unmodified(self) -> None:
        progress = block(
            self.runner,
            "Функция ПолучитьПрогрессПрогона(Знач ИдентификаторПрогона,",
        )
        terminal_path = progress[
            progress.index('ИначеЕсли ПроверкаЗадания.СостояниеЗадания = "Терминально"'):
            progress.index("Иначе\n\t\t\t\t\t\tСтатусПрогона = \"Не подтверждено\"", progress.index('ИначеЕсли ПроверкаЗадания.СостояниеЗадания = "Терминально"'))
        ]
        self.assertIn("СинхронизироватьОборванныйПрогон(", terminal_path)
        self.assertIn('СтатусПрогона = "Не подтверждено"', terminal_path)

        terminal_sync = block(self.runner, "Функция СинхронизироватьОборванныйПрогон(")
        prepared_guard = terminal_sync.index("Если Не ДокументПрогона.ФоновоеЗаданиеПодготовлено Тогда")
        same_uuid_guard = terminal_sync.index("ПустаяСтрока(ДокументПрогона.ИдентификаторФоновогоЗадания)")
        write_partial = terminal_sync.index('ДокументПрогона.Статус = "Частично завершён"')
        self.assertLess(prepared_guard, same_uuid_guard)
        self.assertLess(same_uuid_guard, write_partial)
        self.assertIn("Результат.Причина = \"Legacy-документ не помечен", terminal_sync)
        self.assertIn("Результат.Причина = \"UUID документа изменился", terminal_sync)

    def test_prepare_and_enqueue_outcome_prevent_duplicate_sync_pass(self) -> None:
        prepare = block(
            self.runner,
            "Функция ПодготовитьДокументФоновогоПрогона(",
        )
        self.assertIn('"baseline"', prepare)
        self.assertIn("СоздатьПрогон(", prepare)
        self.assertIn("ДокументПрогона.ФоновоеЗаданиеПодготовлено = Истина", prepare)
        self.assertIn("уже существует", prepare)

        full = block(self.runner, "Функция ВыполнитьПолныйПрогон(")
        self.assertIn("ПолучитьСсылкуПрогона", full)
        self.assertIn('ОбъектСуществующегоПрогона.Статус <> "Выполняется"', full)
        self.assertIn('profile=baseline', full)
        self.assertIn('Не ОбъектСуществующегоПрогона.ФоновоеЗаданиеПодготовлено', full)
        self.assertIn("ИдентификаторФоновогоЗадания <> ИдентификаторФоновогоЗадания", full)

        enqueue = block(
            self.runner,
            "Функция ОпределитьИтогПостановкиФоновогоПрогона(",
        )
        self.assertIn('Новый Структура("Состояние,UUID,Причина"', enqueue)
        self.assertIn('Результат.Состояние = "Запущено"', enqueue)
        self.assertIn('ИдентификаторФоновогоЗаданияПодсказка = ""', enqueue)
        self.assertIn("Результат.UUID = ИдентификаторФоновогоЗаданияПодсказка", enqueue)
        self.assertIn("ПроверкаПодсказки = ПроверитьФоновоеЗаданиеПрогона(", enqueue)
        self.assertIn('ПолучитьФоновыеЗадания()', enqueue)
        self.assertIn("ПроверитьФоновоеЗаданиеПрогона(", enqueue)
        self.assertIn("Синхронный повтор запрещён", enqueue)
        self.assertIn('"Неизвестно", "", ""', enqueue)
        self.assertNotIn('Результат.Состояние = "НеЗапущено"', enqueue)

    def test_enqueue_race_persists_worker_uuid_and_reentry_scans_exact_active_jobs(self) -> None:
        doc = (
            ROOT
            / "edt/benchmark/src/Documents/ПрогонИспытаний/ПрогонИспытаний.mdo"
        ).read_text(encoding="utf-8")
        self.assertIn("<name>ИдентификаторФоновогоЗадания</name>", doc)
        self.assertIn("<name>ФоновоеЗаданиеПодготовлено</name>", doc)
        self.assertRegex(
            doc,
            re.compile(r"<name>ИдентификаторФоновогоЗадания</name>.*?<length>36</length>", re.S),
        )

        worker = block(self.runner, "Процедура ВыполнитьПрогонВФоне(", ending="КонецПроцедуры")
        self.assertIn("ВыполнитьПолныйПрогонСИзменением(ИдентификаторПрогона, Масштаб,", worker)
        change_wrapper = block(self.runner, "Функция ВыполнитьПолныйПрогонСИзменением(")
        self.assertIn('250, "Не определён", НамеренноеИзменение)', change_wrapper)
        full = block(self.runner, "Функция ВыполнитьПолныйПрогон(")
        self.assertRegex(
            full,
            r"Функция ВыполнитьПолныйПрогон\([\s\S]*?Знач НамеренноеИзменение = \"\"\) Экспорт",
        )
        self.assertIn("ИдентификаторФоновогоЗадания = ПолучитьUUIDТекущегоФоновогоЗадания();", full)
        self.assertLess(
            full.index("СохранитьИдентификаторФоновогоЗадания("),
            full.index("ИтерацийCPU ="),
            "worker must persist UUID before the first measurement",
        )
        self.assertIn("ДокументПрогона.ИдентификаторФоновогоЗадания = ИдентификаторФоновогоЗадания", self.runner)

        discovery = block(self.runner, "Функция ПолучитьАктивныеЗаданияПрогона(")
        self.assertIn("ФоновыеЗадания.ПолучитьФоновыеЗадания(Отбор)", discovery)
        self.assertIn("СостояниеФоновогоЗадания.Активно", discovery)
        self.assertIn('"БенчмаркРаннер.ВыполнитьПрогонВФоне"', discovery)
        self.assertIn('"Бенчмарк: прогон "', discovery)
        active = block(self.runner, "Функция ПолучитьАктивныйПрогон() Экспорт")
        self.assertIn("ПолучитьАктивныеЗаданияПрогона()", active)
        self.assertIn("Результат.КоличествоАктивных = 1", active)
        self.assertIn("fail closed", active)
        self.assertIn("Результат.ИдентификаторФоновогоЗадания = ПрогрессКандидата.ИдентификаторФоновогоЗадания", active)

    def test_yaxunit_covers_invalid_source_metadata_and_non_scored_persistence(self) -> None:
        self.assertIn(
            '.ДобавитьСерверныйТест("Тест_АдреснаяПараФиксации_СвязьИВалидация")',
            self.yaxunit,
        )
        self.assertNotIn("ДобавитьКлиентскийТест(", self.yaxunit)
        self.assertIn('"UT_RUN_DOES_NOT_EXIST", "TX_SPLIT_COMMIT"', self.yaxunit)
        self.assertIn('ИдентификаторИсточника, "DB_POINT_QUERY"', self.yaxunit)
        self.assertIn('ИдентификаторИсточника, "TX_BATCH_COMMIT"', self.yaxunit)
        self.assertIn("ДокументДиагностическогоПрогона.СнимокПлана)", self.yaxunit)
        self.assertIn('"source_run_id=" + ИдентификаторИсточника', self.yaxunit)
        self.assertIn('"source_probe_code=TX_SPLIT_COMMIT"', self.yaxunit)
        self.assertIn('"planned_repeats=3"', self.yaxunit)
        self.assertIn("ОчиститьТестовыеРезультатыАдреснойПары", self.yaxunit)
        self.assertIn(
            '.ДобавитьСерверныйТест("Тест_ПрогрессФоновогоЗадания_LegacyНеПодтверждён")',
            self.yaxunit,
        )
        self.assertIn('Прогресс.Статус).Равно("Не подтверждено")', self.yaxunit)
        self.assertIn('СохранённыйДокумент.Статус).Равно("Выполняется")', self.yaxunit)
        self.assertIn("ЗавершитьТестовыйПрогон(СсылкаНаПрогон);", self.yaxunit)
        self.assertIn("БенчмаркХранилищеПрогонов.ЗавершитьПрогон(", self.yaxunit)


if __name__ == "__main__":
    unittest.main()
