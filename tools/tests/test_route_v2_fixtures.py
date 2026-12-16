"""Wave 2 · Issue #15: проверки синтетических фикстур маршрута V2 (F01–F13).

Фикстуры лежат в ``benchmarks/fixtures/route-v2/`` и являются **синтетикой**:
они фиксируют согласованные ожидания (Issue #15, последний ответ владельца
приоритетнее) до чтения реализации. Эти тесты не заменяют живую приёмку
A01–A12, B01–B08, V01 и A06 и не проверяют саму форму: они обязаны

1) обнаружить пропущенную/переименованную/испорченную фикстуру;
2) убедиться, что обязательные поля и ожидания на месте;
3) убедиться, что негативные мутации (ослабленные ожидания) явно помечены
   как отклоняемые валидатором и не протекают в правильные ожидания.

Не ослаблять и не удалять эти проверки. Запуск::

    PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tools.tests.test_route_v2_fixtures -v
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = ROOT / "benchmarks" / "fixtures" / "route-v2"

# ID → файл; план fixtures-plan.md §2 (таблица «ID / файл-предложение / …»).
EXPECTED_FILES = {
    "F01": "01-first-entry-empty.json",
    "F02": "02-normal-7-of-7.json",
    "F03": "03-incomplete-6-of-7.json",
    "F04": "04-two-problem-branches.json",
    "F05": "05-long-conclusion.json",
    "F06": "06-group-summary-many.json",
    "F07": "07-filter-ancestors-empty.json",
    "F08": "08-time-edge.json",
    "F09": "09-progress-modes.json",
    "F10": "10-edge-cases.json",
    "F11": "11-a06-tx-pair.json",
    "F12": "12-second-user.json",
    "F13": "13-runner-params.json",
}

REQUIRED_FIELDS = (
    "Происхождение",
    "ПокрытиеПриёмки",
    "Сценарий",
    "Вход",
    "ОжидаемыйРезультат",
    "НеЗаменяетЖивое",
)

# Допустимые ID покрытия приёмки (acceptance-matrix.md, fixtures-plan.md,
# ux-release.md U4). Незнакомый ID — ошибка: покрытие нельзя выдумать.
KNOWN_COVERAGE = (
    {f"A{i:02d}" for i in range(1, 13)}
    | {f"A06-{i}" for i in range(1, 5)}
    | {f"B{i:02d}" for i in range(1, 9)}
    | {"V01"}
    | {f"V01-{i}" for i in range(1, 6)}
    | {f"V01-F{i}" for i in range(1, 5)}
    | {f"S{i}" for i in range(1, 6)}
    | {f"D{i}" for i in range(1, 15)}
    | {f"E{i}" for i in range(1, 8)}
    | {f"L{i:02d}" for i in range(1, 12)}
    | {f"R{i:02d}" for i in range(1, 10)}
)

# Минимальное число негативных мутаций (задача волны 2, п.2).
REQUIRED_MUTATIONS = {"F06": 3, "F07": 4, "F10": 7}


def load(fixture_id: str) -> dict:
    path = FIXTURES_DIR / EXPECTED_FILES[fixture_id]
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def all_fixtures() -> dict[str, dict]:
    return {fid: load(fid) for fid in EXPECTED_FILES}


class FixtureStructureTests(unittest.TestCase):
    """Состав каталога и обязательные поля каждой фикстуры."""

    def test_expected_files_exist_and_parse(self) -> None:
        self.assertTrue(FIXTURES_DIR.is_dir(), f"нет каталога {FIXTURES_DIR}")
        on_disk = sorted(p.name for p in FIXTURES_DIR.glob("*.json"))
        self.assertEqual(
            on_disk,
            sorted(EXPECTED_FILES.values()),
            "каталог route-v2 должен содержать ровно F01–F13 из fixtures-plan.md §2",
        )
        for fid in EXPECTED_FILES:
            with self.subTest(fixture=fid):
                data = load(fid)
                self.assertIsInstance(data, dict)

    def test_required_fields_and_types(self) -> None:
        for fid, data in all_fixtures().items():
            with self.subTest(fixture=fid):
                for field in REQUIRED_FIELDS:
                    self.assertIn(field, data, f"{fid}: нет обязательного поля {field}")
                self.assertEqual(
                    data["Происхождение"],
                    "Синтетика",
                    f"{fid}: синтетика обязана быть помечена строго «Синтетика»",
                )
                self.assertIsInstance(data["ПокрытиеПриёмки"], list)
                self.assertTrue(data["ПокрытиеПриёмки"], f"{fid}: покрытие пустое")
                self.assertIsInstance(data["Сценарий"], str)
                self.assertTrue(data["Сценарий"].strip())
                self.assertIsInstance(data["Вход"], dict)
                self.assertIsInstance(data["ОжидаемыйРезультат"], dict)
                self.assertIs(
                    data["НеЗаменяетЖивое"],
                    True,
                    f"{fid}: ни одна синтетическая фикстура не заменяет живое доказательство",
                )

    def test_identity_fields_match(self) -> None:
        for fid, data in all_fixtures().items():
            with self.subTest(fixture=fid):
                self.assertEqual(data.get("ID"), fid)
                self.assertEqual(data.get("Файл"), EXPECTED_FILES[fid])

    def test_coverage_ids_are_known_acceptance_ids(self) -> None:
        for fid, data in all_fixtures().items():
            with self.subTest(fixture=fid):
                unknown = set(data["ПокрытиеПриёмки"]) - KNOWN_COVERAGE
                self.assertFalse(
                    unknown,
                    f"{fid}: неизвестные ID покрытия {sorted(unknown)} — их нельзя выдумывать",
                )

    def test_no_fixture_is_marked_as_live_proof(self) -> None:
        # Синтетика не должна заявлять себя живым доказательством: слой
        # «живой …» всегда указан отдельно и только как требование.
        for fid, data in all_fixtures().items():
            with self.subTest(fixture=fid):
                self.assertEqual(data["Происхождение"], "Синтетика")
                layer = data.get("Слой", "")
                self.assertNotEqual(layer, "Живой", f"{fid}: слой не может быть «Живой»")


class ExpectationTests(unittest.TestCase):
    """Согласованные ожидания по каждой фикстуре (ответы владельца Issue #15)."""

    # --- F01: первый вход -------------------------------------------------
    def test_f01_first_entry_header_plan_and_profile_texts(self) -> None:
        data = load("F01")
        expected = data["ОжидаемыйРезультат"]
        self.assertEqual(expected["Шапка"], "Диагностика производительности")
        self.assertEqual(expected["Мета"], "План быстрой проверки · Один сеанс")
        self.assertEqual(expected["ВкладкаПоУмолчанию"], "План проверки")
        self.assertEqual(expected["ЗаголовокКолонкиДерева"], "Участие")
        self.assertEqual(expected["ОсновныхКнопокСтарта"], 1)
        self.assertEqual(expected["Обзор"]["Объём"], "Объём определится при подготовке")
        profile = expected["Участие"]
        self.assertEqual(profile["Источник"], "УзелКаталога.ВПрофиле → ВПрофилеТекстом")
        self.assertEqual(profile["Истина"], "В профиле")
        self.assertEqual(profile["Ложь"], "Вне профиля")
        self.assertEqual(profile["Неизвестно"], "Состав уточняется")
        self.assertTrue(profile["ОбязательноеПолеВПланеНеВводится"])
        self.assertTrue(profile["ПланПолныйИШагиНеДоказываютВключение"])
        self.assertTrue(expected["ТяжёлыйПрофильНеПодтверждён"])
        self.assertTrue(expected["ВыборСтрокиМеняетОписание"])
        self.assertTrue(expected["ВыборСтрокиНеМеняетПлан"])

    # --- F02: 7/7 ---------------------------------------------------------
    def test_f02_normal_run_has_no_invented_bottleneck(self) -> None:
        expected = load("F02")["ОжидаемыйРезультат"]
        self.assertEqual(expected["Шапка"], "Результаты диагностики")
        self.assertIn("Оценено 7 из 7 проверок", expected["Мета"])
        self.assertEqual(expected["СтатусВсехПроверок"], "В пределах цели")
        self.assertFalse(expected["КрасныйАкцентУНормы"])
        self.assertTrue(expected["УзкоеМестоНеВыдумано"])
        self.assertTrue(expected["ПределПользователейНеЗаявлен"])
        self.assertTrue(expected["ВетвьЖалобНаКлиентаДоступнаДляВыбора"])
        self.assertTrue(expected["ВетвьЧасовПикДоступнаДляВыбора"])

    # --- F03: 6/7 ---------------------------------------------------------
    def test_f03_partial_run_is_honest(self) -> None:
        expected = load("F03")["ОжидаемыйРезультат"]
        self.assertEqual(expected["СтатусПрогона"], "Проверка завершена частично")
        self.assertEqual(expected["ПокрытиеПоказано"], {"Проверено": 6, "Всего": 7})
        self.assertTrue(expected["ДоступныеФактыСохранены"])
        self.assertTrue(expected["ЛожныйПолныйУспехОтсутствует"])
        self.assertTrue(expected["НетФразыВсеВБюджетеПриНеполномПрогоне"])
        self.assertTrue(expected["ПропускНеРавенНулю"])

    # --- F04: две ветви ---------------------------------------------------
    def test_f04_branch_switch_keeps_run_and_launches_nothing(self) -> None:
        expected = load("F04")["ОжидаемыйРезультат"]
        self.assertTrue(expected["ВиднаВедущаяОперация"])
        self.assertTrue(expected["ВиднаВыбраннаяОперация"])
        self.assertTrue(expected["ВопросКонтрольДействиеМеняютсяВместе"])
        self.assertTrue(expected["ИдентификаторПрогона_НеМеняется"])
        self.assertTrue(expected["ГлавнаяОперация_НеМеняется"])
        self.assertTrue(expected["ВыборВетвиНеЗапускаетПроверку"])
        self.assertTrue(expected["ВозвратСохраняетВыбранныйУзел"])

    # --- F05: длинное заключение -----------------------------------------
    def test_f05_long_conclusion_limits(self) -> None:
        expected = load("F05")["ОжидаемыйРезультат"]
        short = expected["КраткаяФормулировкаВШапке"]
        self.assertEqual(short["МаксСимволов"], 140)
        self.assertEqual(short["МаксСтрок"], 2)
        self.assertTrue(short["ОтрицаниеСохраняется"])
        self.assertIn("детали", expected["ПолныйТекстГдеДоступен"])
        self.assertIn("детали", expected["ОснованиеГдеДоступно"])
        self.assertIn("не выводится", expected["ОснованиеГдеДоступно"])
        self.assertTrue(expected["ДеревоНеВытеснено"])
        self.assertTrue(expected["КомандаНеИсчезает"])
        self.assertTrue(expected["V01_F4_ПроходитБезРучныхДействий"])

    # --- F06: группа ------------------------------------------------------
    def test_f06_group_summary_predicate_and_more_button(self) -> None:
        expected = load("F06")["ОжидаемыйРезультат"]
        self.assertEqual(expected["ПолеМаршрутСводкаГруппы"], "СводкаТекстом")
        self.assertEqual(expected["УникальныхОтклоненийМаксимум"], 3)
        self.assertEqual(expected["ПриРавенстве"], "порядок дерева")
        more = expected["ЕщёN"]
        self.assertEqual(more["ВедётВ"], "Детали проверок")
        self.assertIn("ветвь выбранной группы", more["Фильтры"])
        self.assertIn("подтверждённые отклонения", more["Фильтры"])
        self.assertTrue(more["ВозвратВосстанавливает"])
        self.assertTrue(expected["ОшибкиИПробелыПокрытияОтдельно"])
        self.assertTrue(expected["ОшибкаНеСчитаетсяОтклонением"])
        self.assertTrue(expected["РазныеЕдиницыНеСравниваютсяНапряму"])

    # --- F07: фильтр ------------------------------------------------------
    def test_f07_filter_labels_predicate_and_empty_output(self) -> None:
        expected = load("F07")["ОжидаемыйРезультат"]
        self.assertIn(
            "Только в профиле", expected["ПодписиФильтраДоИВоВремя"],
        )
        self.assertIn(
            "Только в плане (только при явном подтверждённом списке плана)",
            expected["ПодписиФильтраДоИВоВремя"],
        )
        self.assertEqual(expected["ПодписьФильтраПослеЗавершения"], "Только отклонения")
        self.assertTrue(expected["ОдинФлажокВСтрокеПодДеревом"])
        self.assertEqual(expected["ПредикатОтклонения"], "подтверждённые отклонения")
        self.assertTrue(expected["ПредкиОтклоненийСохраняются"])
        self.assertTrue(expected["ОшибкаНеОтклонение"])
        self.assertTrue(expected["НедоступноНеОтклонение"])
        self.assertTrue(expected["НеПровереноНеОтклонение"])
        self.assertIn("главное видимое отклонение", expected["СкрытыйВыбранныйУзел"])
        empty = expected["ПустаяВыдача"]
        self.assertTrue(empty["КарточкаОчищена"])
        self.assertEqual(empty["Сообщение"], "Нет подходящих операций")
        self.assertTrue(empty["СбросДоступен"])
        self.assertTrue(empty["ФокусНаФильтре"])
        self.assertIn("сбрасывает флажок", expected["СмысльИлиIDСбрасывает"])
        self.assertIn("фильтр, раскрытие, выделение и фокус", expected["ОбычноеОбновлениеТогоЖеСохраняет"])
        self.assertIn("без смены смысла", expected["ОбычноеОбновлениеТогоЖеСохраняет"])
        self.assertTrue(expected["СерверныхВызововНаКликНет"])

    # --- F08: время -------------------------------------------------------
    def test_f08_time_format_utc_and_group(self) -> None:
        expected = load("F08")["ОжидаемыйРезультат"]
        self.assertEqual(
            expected["ФорматОдногоДня"], "15.12.2026 · 09:40:12–09:40:13 UTC",
        )
        self.assertIn("15.12.2026", expected["ЧерезСутки"])
        self.assertIn("16.12.2026", expected["ЧерезСутки"])
        self.assertTrue(expected["UTCTолькоПослеДостоверногоПреобразования"])
        self.assertTrue(expected["ВремяУГруппыСкрыто"])
        self.assertTrue(expected["ОбновлениеПриВыбореБезСерверногоВызова"])
        self.assertTrue(expected["ВремяПредыдущегоУзлаНеОстаётся"])
        self.assertEqual(expected["ИсточникТочности"], "ТочныйИнтервалПробыСохранён")
        self.assertIn(
            "неизвестен",
            expected["ИсточникШаблонаЧерезСутки"],
            "шаблон вывода интервала через сутки должен быть помечен как неизвестный источник",
        )

    # --- F09: прогресс ----------------------------------------------------
    def test_f09_single_progress_indicator_and_unit(self) -> None:
        expected = load("F09")["ОжидаемыйРезультат"]
        self.assertEqual(expected["ЕдинственныйИндикатор"], "ПолеГостьПрогрессВыполнения")
        source = expected["Источник"]
        self.assertIn("ОбновитьПрогрессПрогонаНадписи", source)
        self.assertIn(
            "ТекстПрогрессаОсновногоПлана(Прогресс.КоличествоЗаписано, Прогресс.РазмерПолногоПрогона)",
            source,
        )
        self.assertEqual(expected["ПриM_Больше0"], "N из M серверных шагов основного плана")
        self.assertEqual(expected["ЕдиницаПриM_Больше0"], "серверных шагов основного плана")
        self.assertIn("без процента", expected["ПриНеизвестномM"])
        self.assertIn("число сохранённых записей", expected["ПриНеизвестномM"])
        self.assertTrue(expected["СчётчикОдинРаз"])
        self.assertTrue(expected["СтатусШапки_БезДубляСчётчика"])
        self.assertTrue(expected["ГруппаГостьХодПланаНеСкладывается"])
        self.assertIn("скрыть «Далее»", expected["ТекущаяОперацияИОчередь"])

    # --- F10: E1–E7 -------------------------------------------------------
    def test_f10_edge_case_table_is_complete(self) -> None:
        expected = load("F10")["ОжидаемыйРезультат"]
        rows = expected["ТаблицаE1_E7"]
        self.assertEqual(
            [row["ID"] for row in rows],
            ["E1", "E2", "E3", "E4", "E5", "E6", "E7"],
            "таблица ответа 13 должна содержать ровно E1–E7 в порядке источника",
        )
        by_id = {row["ID"]: row for row in rows}
        self.assertIn("В пределах цели", by_id["E1"]["Показать"])
        self.assertIn("без красного акцента", by_id["E1"]["Показать"])
        self.assertIn("Ориентир не задан", by_id["E2"]["Показать"])
        self.assertIn("без процента", by_id["E2"]["Показать"])
        self.assertIn("Процент не рассчитывается", by_id["E3"]["Показать"])
        self.assertIn("без деления на ноль", by_id["E3"]["Показать"])
        self.assertIn("Несопоставимые единицы", by_id["E4"]["Показать"])
        self.assertIn("без процента", by_id["E4"]["Показать"])
        self.assertIn("Направление метрики", by_id["E5"]["Показать"])
        self.assertIn("Проверка завершена частично", by_id["E6"]["Показать"])
        self.assertIn("подтверждённое покрытие", by_id["E6"]["Показать"])
        self.assertIn("Недостаточно данных", by_id["E7"]["Показать"])
        self.assertIn("не норма", by_id["E7"]["Показать"])
        self.assertTrue(expected["НеДелитсяНаНоль"])
        self.assertTrue(expected["ПроцентНеПоказываетсяКогдаНевозможен"])
        self.assertTrue(expected["НеизвестныйСтатусНеНорма"])
        self.assertTrue(expected["СтатистикаВФормеНеПересчитывается"])

    # --- F11: контракт 059/060 -------------------------------------------
    def test_f11_tx_pair_contract_without_live_run(self) -> None:
        expected = load("F11")["ОжидаемыйРезультат"]
        self.assertTrue(expected["ОднаСвязаннаяПара"])
        self.assertTrue(expected["ОдинСерверныйСеанс"])
        self.assertEqual(expected["КодыСтрокПары"], ["TX_TRIAGE_SINGLE", "TX_TRIAGE_BATCH"])
        saved = expected["ИсходныеПоляСохранены"]
        self.assertIn("source_run_id", saved)
        self.assertIn("source_probe_code", saved)
        self.assertTrue(expected["ПараУжеВыполнена_НеСоздаётВторуюПару"])
        self.assertTrue(expected["ПовторноеНажатиеВоВремяВыполненияЗаблокировано"])
        self.assertEqual(
            expected["ВосстановлениеПослеПерезапускаПо"],
            ["source_run_id", "source_probe_code"],
        )
        self.assertEqual(expected["ПрофильРаннера"], "tx-triage")
        self.assertTrue(expected["ЖивойA06Обязателен"])
        self.assertTrue(expected["ФикстураНеЗаменяетЖивоеДоказательство"])

    # --- F12: второй пользователь ----------------------------------------
    def test_f12_second_user_has_no_fake_results(self) -> None:
        expected = load("F12")["ОжидаемыйРезультат"]
        for opening in ("ПервоеОткрытие", "ПовторноеОткрытие"):
            self.assertTrue(expected[opening]["ВидныКаталогИПлан"], opening)
            self.assertTrue(expected[opening]["ОднаКомандаСтарта"], opening)
        self.assertEqual(expected["ФиктивныхРезультатов"], 0)
        self.assertEqual(expected["ФиктивныхЗаданий"], 0)
        self.assertTrue(expected["НетЛожногоДиагноза"])
        self.assertTrue(expected["ЧужыеНастройкиФормыНеПодставляются"])
        self.assertIn("живой изолированный стенд", expected["ФактическийВторойПользователь"])

    # --- F13: параметры раннера ------------------------------------------
    def test_f13_runner_params_and_guards(self) -> None:
        expected = load("F13")["ОжидаемыйРезультат"]
        self.assertTrue(expected["ДоПодтвержденияТяжёлыйПрофильНеИспользуется"])
        self.assertTrue(expected["ДоПодтвержденияЗапускНеВыполняется"])
        main = expected["ПриПодтверждённомGuestFastSingle"]
        self.assertEqual(main["ОсновныхЗапусков"], 1)
        self.assertEqual(main["Профиль"], "guest-fast-single")
        call = main["ВызовРаннера"]
        self.assertIn("БенчмаркРаннер.ВыполнитьПолныйПрогонСИзменением(", call)
        self.assertIn("ИдентификаторПрогона", call)
        self.assertIn("МасштабЗапуска", call)
        self.assertIn("НамеренноеИзменениеПрогона", call)
        self.assertTrue(expected["ПовторноеНажатиеВоВремяВыполненияЗаблокировано"])
        self.assertTrue(expected["ГардНеподтверждённогоСостоянияБлокируетПовторныйЗапуск"])
        self.assertTrue(expected["ОбновлениеИСменаУзлаНеСоздаютПовторноеЗадание"])
        self.assertTrue(expected["КонтрактПараметровНеОслабевает"])


class NegativeMutationTests(unittest.TestCase):
    """Негативные мутации F06/F07/F10: ослабленные ожидания обязаны отклоняться."""

    def test_required_mutations_present(self) -> None:
        for fid, minimum in REQUIRED_MUTATIONS.items():
            with self.subTest(fixture=fid):
                mutations = load(fid).get("НегативныеМутации", [])
                self.assertIsInstance(mutations, list)
                self.assertGreaterEqual(
                    len(mutations),
                    minimum,
                    f"{fid}: нужно минимум {minimum} явных ослабленных вариантов ожидания",
                )

    def test_every_mutation_is_flagged_for_rejection(self) -> None:
        for fid in REQUIRED_MUTATIONS:
            mutations = load(fid)["НегативныеМутации"]
            cases = [m.get("Кейс") for m in mutations]
            self.assertEqual(len(cases), len(set(cases)), f"{fid}: кейсы мутаций уникальны")
            for mutation in mutations:
                with self.subTest(fixture=fid, case=mutation.get("Кейс")):
                    self.assertTrue(
                        mutation.get("ВалидаторДолженОтклонить") is True,
                        f"{fid}: мутация обязана быть помечена как отклоняемая валидатором",
                    )
                    self.assertTrue(str(mutation.get("ОслабленноеОжидание", "")).strip())
                    self.assertTrue(str(mutation.get("Причина", "")).strip())

    def test_weakened_expectations_do_not_leak_into_correct_expectations(self) -> None:
        # Ослабленный текст не должен встречаться в правильных ожиданиях:
        # иначе фикстура подтверждает и верный, и ослабленный вариант.
        for fid in REQUIRED_MUTATIONS:
            data = load(fid)
            correct = json.dumps(data["ОжидаемыйРезультат"], ensure_ascii=False)
            for mutation in data["НегативныеМутации"]:
                weakened = mutation["ОслабленноеОжидание"]
                with self.subTest(fixture=fid, case=mutation["Кейс"]):
                    self.assertNotIn(
                        weakened,
                        correct,
                        f"{fid}/{mutation['Кейс']}: ослабленное ожидание протекло в правильные ожидания",
                    )

    def test_required_specific_mutations(self) -> None:
        # Задача волны 2, п.2: конкретные примеры ослаблений.
        f10 = {m["Кейс"]: m for m in load("F10")["НегативныеМутации"]}
        self.assertIn("0%", f10["E3"]["ОслабленноеОжидание"], "E3: «0%» при нулевом ориентире")
        self.assertIn("Всё в бюджете", f10["E6"]["ОслабленноеОжидание"], "E6: ложный полный успех")
        self.assertIn("несопоставимых единицах", f10["E4"]["ОслабленноеОжидание"], "E4: процент при разных единицах")
        self.assertIn("В пределах цели", f10["E7"]["ОслабленноеОжидание"], "E7: неизвестный статус как норма")

        f06_text = " ".join(m["ОслабленноеОжидание"] for m in load("F06")["НегативныеМутации"])
        self.assertIn("включены в подтверждённые отклонения", f06_text, "F06: ошибка в отклонениях")
        self.assertIn("разных единицах", f06_text, "F06: прямое сравнение единиц")

        f07_text = " ".join(m["ОслабленноеОжидание"] for m in load("F07")["НегативныеМутации"])
        self.assertIn("считаются отклонением", f07_text, "F07: ошибка как отклонение")
        self.assertIn("старая карточка остаётся", f07_text, "F07: пустая выдача без очистки")
        self.assertIn("снимок выбора сохраняются", f07_text, "F07: смена ID не сбрасывает фильтр")
        self.assertIn("Предки скрываются", f07_text, "F07: предки не сохраняются")

    def test_correct_edge_rows_reject_weakened_markers(self) -> None:
        rows = {
            row["ID"]: row["Показать"]
            for row in load("F10")["ОжидаемыйРезультат"]["ТаблицаE1_E7"]
        }
        self.assertNotIn("0%", rows["E3"], "E3 не должен содержать «0%»")
        self.assertNotIn("Всё в бюджете", rows["E6"], "E6 не должен содержать ложную норму")
        self.assertNotIn("%", rows["E4"], "E4 не должен содержать процент при разных единицах")
        self.assertNotIn("В пределах цели", rows["E7"], "E7 не должен показывать неизвестный статус нормой")
        self.assertIn("не норма", rows["E7"])


if __name__ == "__main__":
    unittest.main()
