"""Правила диагностики гостя (задача 03, 03-2.0): фикстуры и D1–D8.

Мутации M-D* — регрессионные: на старой логике (03-1.0) они давали бы
подтверждение/высокий вердикт, теперь — блок. Проверяются ВСЕ выводы
каждого случая, разрешимость всех СсылокНаФакты, единообразие run-id и
интервал по ссылкам. Живое BSL-исполнение здесь не заявляется.
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркПравилаДиагностики/Module.bsl"
CATALOG = ROOT / "edt/benchmark/src/CommonModules/БенчмаркДиагностикиBSL/Module.bsl"
DOC = ROOT / "docs/guest-rules.md"
STATS_DOC = ROOT / "docs/guest-statistics.md"

ROW_FILES = {
    "R1": "rules-r1-bsl.json", "R2": "rules-r2-collections.json",
    "R3": "rules-r3-workers.json", "R4": "rules-r4-transaction.json",
    "R5": "rules-r5-locks.json", "R6": "rules-r6-read.json",
    "R7": "rules-r7-client-call.json",
}
REQUIRED_FIELDS = {
    "Идентификатор", "КодПравила", "СтрокаГипотезы", "ВерсияПравил",
    "ИдентификаторПрогона", "Операция", "ИзмеренныйУчасток", "Значение",
    "Единица", "Бюджет", "ИнтервалНачалоUtc", "ИнтервалКонецUtc",
    "СмещениеЧасовогоПояса", "ТипСвидетельства", "СостояниеДанных", "Вердикт",
    "УверенностьЛокализации", "СтатусВнешнейГипотезы", "СсылкиНаФакты",
    "Наблюдение", "Контроль", "Противоречия", "Альтернативы", "Гипотеза",
    "КодДоступнойПроверки", "УсловиеПроведения", "ИнтерпретацияИсходов",
    "КритерийПовторногоЗамера", "ОпровергающееНаблюдение",
    "СледующаяПроверка", "Адресат", "ДиагностикаПоКомпонентуИсключена",
}
EXTERNAL_ALLOWED = {"Гипотеза", "Не определена", "Не требуется"}
RUN_ID_EXEMPT = {"M-D7-run-id-mismatch", "M-R4-no-run-id"}


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def all_cases():
    cases = []
    for row, fname in ROW_FILES.items():
        for case in load(fname)["Случаи"]:
            cases.append((row, case))
    for case in load("rules-special.json")["Случаи"]:
        cases.append((case["СтрокаГипотезы"], case))
    return cases


def case_by_id(cid):
    for _, c in all_cases():
        if c["ИдентификаторПримера"] == cid:
            return c
    raise AssertionError(cid)


def primary(case, row):
    for v in case["ОжидаемыйВывод"]["Выводы"]:
        if v["КодПравила"] == row:
            return v
    raise AssertionError("no conclusion for " + row)


def input_ids(case):
    ids = set()
    for key in ("Наблюдения", "Ступени", "Контроли"):
        for item in case["Вход"].get(key) or []:
            if item.get("Идентификатор"):
                ids.add(item["Идентификатор"])
    return ids


def input_obs(case):
    return case["Вход"].get("Наблюдения") or []


def strip_comments(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("//"))


class TestGuest03Fixtures(unittest.TestCase):
    def test_each_row_has_three_example_kinds(self):
        for row, fname in ROW_FILES.items():
            kinds = {c["ТипПримера"] for c in load(fname)["Случаи"]}
            self.assertEqual(kinds, {"положительный", "противоречивый", "неполный"}, row)

    def test_output_schema_links_and_run_id(self):
        for row, case in all_cases():
            out = case["ОжидаемыйВывод"]
            self.assertTrue(out["Доступно"], case["ИдентификаторПримера"])
            self.assertEqual(out["ВерсияПравил"], "03-2.2")
            self.assertEqual(case["Вход"]["ВерсияКонтракта"], "guest/1")
            self.assertEqual(case["Вход"]["ИдентификаторПрогона"], "run-03")
            if case["ИдентификаторПримера"] not in RUN_ID_EXEMPT:
                for o in input_obs(case):
                    self.assertEqual(o.get("ИдентификаторПрогона"), "run-03",
                                     case["ИдентификаторПримера"])
            ids = input_ids(case)
            for v in out["Выводы"]:
                self.assertTrue(REQUIRED_FIELDS <= set(v), (case["ИдентификаторПримера"], REQUIRED_FIELDS - set(v)))
                for ref in v["СсылкиНаФакты"]:
                    self.assertIn(ref, ids, (case["ИдентификаторПримера"], ref))

    def test_intervals_match_linked_observations(self):
        for row, case in all_cases():
            obs_by_id = {o["Идентификатор"]: o for o in input_obs(case)}
            for v in case["ОжидаемыйВывод"]["Выводы"]:
                linked = [obs_by_id[r] for r in v["СсылкиНаФакты"] if r in obs_by_id
                          and obs_by_id[r].get("Фаза") != "Прогрев"
                          and obs_by_id[r].get("КодМетодики") != "038"]
                if not linked:
                    continue
                self.assertEqual(v["ИнтервалНачалоUtc"], min(o["НачалоUtc"] for o in linked),
                                 case["ИдентификаторПримера"])
                self.assertEqual(v["ИнтервалКонецUtc"], max(o["КонецUtc"] for o in linked),
                                 case["ИдентификаторПримера"])

    def test_no_proven_external_cause(self):
        for row, case in all_cases():
            for v in case["ОжидаемыйВывод"]["Выводы"]:
                self.assertIn(v["СтатусВнешнейГипотезы"], EXTERNAL_ALLOWED,
                              (case["ИдентификаторПримера"], v["СтатусВнешнейГипотезы"]))
                self.assertNotIn("доказывает перегрузку гипервизора", v["Гипотеза"])
                low = v["Гипотеза"].lower()
                for phrase in ("причина доказана", "доказана причина",
                               "доказано, что задержка вызвана",
                               "доказанная причина"):
                    self.assertNotIn(phrase, low, case["ИдентификаторПримера"])
        for row in ROW_FILES:
            pos = [c for c in load(ROW_FILES[row])["Случаи"] if c["ТипПримера"] == "положительный"][0]
            v = primary(pos, row)
            self.assertEqual(v["Вердикт"], "Подтверждено", row)
            self.assertEqual(v["УверенностьЛокализации"], "Высокая", row)
            self.assertTrue(v["ДиагностикаПоКомпонентуИсключена"], row)
            self.assertIn("целиком", v["Гипотеза"], row)
            # сильная ступень в positive обязательна (guest-stats/2)
            priznaki = [s.get("ПризнакПригодности") for s in pos["Вход"].get("Ступени") or []]
            self.assertIn("Пригодна", priznaki, row)

    def test_incomplete_and_contradictory_not_confirmed(self):
        for row, fname in ROW_FILES.items():
            cases = {c["ТипПримера"]: c for c in load(fname)["Случаи"]}
            inc = primary(cases["неполный"], row)
            self.assertEqual(inc["Вердикт"], "Не определено", row)
            self.assertNotEqual(inc["УверенностьЛокализации"], "Высокая", row)
            self.assertIn("Отсутствующий контроль", inc["СледующаяПроверка"], row)
            con = primary(cases["противоречивый"], row)
            self.assertNotEqual(con["Вердикт"], "Подтверждено", row)
            self.assertTrue(con["Противоречия"], row)
            if row == "R3":
                self.assertEqual(con["Вердикт"], "В пределах бюджета в этом опыте", row)
            else:
                # жёсткое противоречие отменяет вердикт => уверенность не «Средняя» молча
                self.assertEqual(con["УверенностьЛокализации"], "Низкая", row)

    def test_all_row_conclusions_checked(self):
        # R6/R7: вторая группа (контрольная проба) тоже версифицирована в фикстуре
        for row in ("R6", "R7"):
            pos = [c for c in load(ROW_FILES[row])["Случаи"] if c["ТипПримера"] == "положительный"][0]
            vs = [v for v in pos["ОжидаемыйВывод"]["Выводы"] if v["КодПравила"] == row]
            self.assertEqual(len(vs), 2, row)
            self.assertEqual({v["Вердикт"] for v in vs},
                             {"Подтверждено", "В пределах бюджета в этом опыте"}, row)

    def test_r6_r7_primary_trace_exact(self):
        # Трассировка генерации: группа = только свои КодПробы; ступень с
        # явным линком не связывается окном с чужой группой (fallback только
        # без явных ссылок ступени и без явной ступени у группы).
        for row, meth in (("R6", "054"), ("R7", "070")):
            pos = [c for c in load(ROW_FILES[row])["Случаi"] if c["ТипПримера"] == "положительный"][0] if False else [c for c in load(ROW_FILES[row])["Случаи"] if c["ТипПримера"] == "положительный"][0]
            obs = pos["Вход"]["Наблюдения"]
            own = [o for o in obs if o["КодМетодики"] == meth]
            own_ids = [o["Идентификатор"] for o in own]
            steps = pos["Вход"]["Ступени"]
            linked_steps = [s["Идентификатор"] for s in steps
                            if set(s.get("СсылкиНаНаблюдения") or []) & set(own_ids)]
            self.assertEqual(len(linked_steps), 1, row)
            ctrls = [c["Идентификатор"] for c in pos["Вход"]["Контроли"]
                     if set(c.get("СсылкиНаНаблюдения") or []) & set(own_ids)
                     or set(c.get("КонтролируетНаблюдения") or []) & set(own_ids)]
            expected_links = own_ids + ctrls + linked_steps
            v = primary(pos, row)
            self.assertEqual(v["СсылкиНаФакты"], expected_links, row)
            self.assertEqual(v["ИнтервалНачалоUtc"], min(o["НачалоUtc"] for o in own), row)
            self.assertEqual(v["ИнтервалКонецUtc"], max(o["КонецUtc"] for o in own), row)
            # вторая группа: свои наблюдения и своя ступень, без чужих
            others = [o for o in obs if o["КодМетодики"] != meth]
            other_ids = [o["Идентификатор"] for o in others]
            v2 = [x for x in pos["ОжидаемыйВывод"]["Выводы"] if x["КодПравила"] == row][1]
            self.assertEqual([r for r in v2["СсылкиНаФакты"] if r in own_ids], [], row)
            linked2 = [s["Идентификатор"] for s in steps
                       if set(s.get("СсылкиНаНаблюдения") or []) & set(other_ids)]
            self.assertEqual(v2["СсылкиНаФакты"], other_ids + ctrls + linked2, row)

    def test_mutations_and_specials(self):
        checks = {
            "S1-budget-masking": lambda v: v["Вердикт"] == "Подтверждено" and any("не маскирует" in t for t in v["Противоречия"]),
            "S3-same-timer": lambda v: v["Вердикт"] == "Не определено" and "независимых повторов отклонения: 1" in v["Наблюдение"],
            "M-D2-declared-repeats": lambda v: v["Вердикт"] == "Не определено" and any("повторы не создаются декларацией" in t for t in v["Противоречия"]),
            "M-D1-limited-step": lambda v: v["Вердикт"] == "Не определено" and v["УверенностьЛокализации"] == "Средняя" and any("Ограниченно пригодна" in t or "ограниченно пригодна" in t for t in v["Противоречия"]),
            "M-D1-absent-priznak": lambda v: v["Вердикт"] == "Не определено" and any("не «Пригодна»" in t for t in v["Противоречия"]),
            "M-D3-shared-timer": lambda v: v["Вердикт"] == "Не определено" and v["УверенностьЛокализации"] == "Низкая" and any("общем ключе таймера" in t for t in v["Противоречия"]),
            "M-D4-volume-mismatch": lambda v: v["Вердикт"] == "Не определено" and any("Объём пары не равен" in t for t in v["Противоречия"]),
            "M-D4-overlap-false": lambda v: v["Вердикт"] == "Не определено" and any("ПерекрытиеПодтверждено = Ложь" in t for t in v["Противоречия"]),
            "M-D4-deficit-absent": lambda v: v["Вердикт"] == "Не определено" and any("дефицит работников не наблюдён" in t for t in v["Противоречия"]),
            "M-D6-error-blockers": lambda v: v["Вердикт"] == "Не определено" and any("Целостность группы нарушена" in t for t in v["Противоречия"]),
            "M-D6-warmup-excluded": lambda v: v["Вердикт"] == "Подтверждено" and "прогрева исключено: 1" in v["Наблюдение"],
            "M-D6-unit-mismatch": lambda v: v["Вердикт"] == "Не определено" and any("Разнобой единиц" in t and "«мс» против «нс»" in t for t in v["Противоречия"]),
            "M-D7-run-id-mismatch": lambda v: v["Вердикт"] == "Не определено" and any("не равен прогону входа" in t for t in v["Противоречия"]),
            "S6-interrupted": lambda v: v["Вердикт"] == "Подтверждено" and v["УверенностьЛокализации"] == "Средняя",
            "S5-tx-timer-resolution": lambda v: v["ТипСвидетельства"] == "Недостаточная точность" and "ДлительностьМс > 1" in v["ОпровергающееНаблюдение"] and "ДлительностьМс > 0" not in v["ОпровергающееНаблюдение"].replace("ДлительностьМс > 1", ""),
            "M-R3-no-razlichimy-field": lambda v: v["Вердикт"] == "Не определено" and "060 быстрее 059 по ролям" not in v["Гипотеза"] and "не обнаружен" not in v["Гипотеза"].split("По сравнению ступеней 02")[-1],
            "M-R3-version-mismatch": lambda v: v["Вердикт"] == "Не определено" and any("guest-stats/1" in x and "не засчитано" in x for x in v["Противоречия"]),
            "M-R3-ids-absent": lambda v: v["Вердикт"] == "Не определено" and any("Привязка сравнения к ступеням не задана" in x for x in v["Противоречия"]),
            "M-R3-unknown-step-id": lambda v: v["Вердикт"] == "Не определено" and any("step-tx-999" in x and "не разрешим" in x for x in v["Противоречия"]),
            "M-R4-no-run-id": lambda v: v["Вердикт"] == "Не определено" and v["УверенностьЛокализации"] == "Низкая" and any("не задан: принадлежность прогону не подтверждена" in x for x in v["Противоречия"]),
            "M-R4-within-side-volume": lambda v: v["Вердикт"] == "Не определено" and v["УверенностьЛокализации"] == "Низкая" and any("Объём внутри стороны пары разнится" in x for x in v["Противоречия"]),
        }
        for cid, pred in checks.items():
            case = case_by_id(cid)
            self.assertTrue(pred(primary(case, case["СтрокаГипотезы"])), cid)

    def test_mixed_and_unmapped(self):
        case = case_by_id("S2-mixed-059-bsl")
        self.assertEqual({v["КодПравила"] for v in case["ОжидаемыйВывод"]["Выводы"]}, {"R1", "R4"})
        case = case_by_id("M-D8-unmapped-036")
        unm = case["ОжидаемыйВывод"]["НеотображённыеНаблюдения"]
        self.assertEqual(len(unm), 1)
        self.assertEqual(unm[0]["КодПробы"], "FILE_RANDOM_READ")
        self.assertEqual(unm[0]["КодМетодики"], "036")
        self.assertEqual(unm[0]["Бюджет"], 100)
        self.assertTrue(any("Неотображённое наблюдение" in t for t in case["ОжидаемыйВывод"]["Противоречия"]))

    def test_tx_sign_mapping(self):
        # без сравнения 02: направление не выводится, Δ медиан игнорируется
        v = primary(case_by_id("S4-tx-no-comparison-02"), "R4")
        self.assertEqual(v["Вердикт"], "Не определено")
        self.assertEqual(v["УверенностьЛокализации"], "Средняя")
        self.assertNotIn("060 быстрее 059 по ролям", v["Гипотеза"])
        # недостаточно данных — НЕ «ЭффектНеОбнаружен»
        v = primary(case_by_id("S4b-tx-insufficient-data"), "R4")
        self.assertEqual(v["Вердикт"], "Не определено")
        self.assertIn("не установлен и не опровергнут", v["Гипотеза"])
        self.assertNotIn("не обнаружен", v["Гипотеза"].split("не установлен")[0][-60:])
        # роли и направление из сравнения работают в positive
        v = primary(case_by_id("R4-positive"), "R4")
        self.assertIn("060 быстрее 059 по ролям A=059, B=060", v["Гипотеза"])
        # вход не содержит выдуманного признака
        for _, c in all_cases():
            for s in c["Вход"].get("Ступени") or []:
                self.assertNotIn("ПризнакРазличимостиTX", s)
                self.assertNotIn("Пригодность", {k for k in s if k != "ПризнакПригодности"})

    def test_tx_triage_mapping(self):
        pos = primary(case_by_id("R4-triage-positive"), "R4")
        self.assertEqual(pos["Вердикт"], "Подтверждено")
        self.assertEqual(pos["УверенностьЛокализации"], "Высокая")
        self.assertIn("060 быстрее 059 по ролям A=059, B=060", pos["Гипотеза"])
        self.assertEqual(pos["ИнтервалНачалоUtc"], "2026-12-13T10:00:00")
        self.assertEqual(pos["ИнтервалКонецUtc"], "2026-12-13T10:06:00")
        self.assertEqual(len(pos["СсылкиНаФакты"]), 9)
        self.assertTrue(any("Ключи данных TX_TRIAGE адаптером не переданы" in x for x in pos["Противоречия"]))
        self.assertIn("прямых наблюдений в группе: 6", pos["Наблюдение"])
        inc = primary(case_by_id("R4-triage-incomplete"), "R4")
        self.assertEqual(inc["Вердикт"], "Не определено")
        self.assertEqual(inc["УверенностьЛокализации"], "Низкая")
        mm = primary(case_by_id("R4-triage-volume-mismatch"), "R4")
        self.assertEqual(mm["Вердикт"], "Не определено")
        self.assertEqual(mm["УверенностьЛокализации"], "Низкая")
        self.assertTrue(any("Объём пары не равен" in x for x in mm["Противоречия"]))
        # вход triage: КодМетодики 000, ключей нет — маппинг по точному коду пробы
        for o in case_by_id("R4-triage-positive")["Вход"]["Наблюдения"]:
            self.assertEqual(o["КодМетодики"], "000")
            self.assertNotIn("КлючДанных", o)

    def test_038_structure_and_sync(self):
        no = primary(case_by_id("S7-038-no-binding"), "R4")
        self.assertNotIn("FILE_FLUSH_ACK", no["КодДоступнойПроверки"])
        self.assertTrue(any("исключён из прямых и повторов" in t for t in no["Противоречия"]))
        self.assertIn("прямых наблюдений в группе: 4", no["Наблюдение"])
        yes = primary(case_by_id("S8-038-bound"), "R4")
        self.assertIn("FILE_FLUSH_ACK", yes["КодДоступнойПроверки"])
        self.assertIn("прокси временного файла гостя", yes["УсловиеПроведения"])
        wrong = primary(case_by_id("M-D5-038-wrong-day"), "R4")
        self.assertNotIn("FILE_FLUSH_ACK", wrong["КодДоступнойПроверки"])
        self.assertTrue(any("не синхронен" in t for t in wrong["Противоречия"]))


class TestGuest03ModuleStatic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = MODULE.read_text(encoding="utf-8")
        cls.code = strip_comments(cls.text)

    def test_pure_analysis_no_probe_launch(self):
        self.assertNotIn("БенчмаркРаннер.", self.code)
        self.assertNotIn("ВыполнитьПоКоду", self.code)
        self.assertNotIn("ЗапускБенчмарка", self.code)
        self.assertNotIn("ВыполнитьПолныйПрогон", self.code)

    def test_no_array_constructor_with_elements(self):
        for line in self.code.splitlines():
            self.assertNotIn("Новый Массив(", line)

    def test_versions_exports_and_stats_contract(self):
        for needle in ('Возврат "guest/1"', '"03-2.2"', "Функция СформироватьВыводПоФактам",
                       "Функция ПолучитьПравилаГипотез", "ПризнакПригодности",
                       "СравненияСтупеней", "РольA", "РазницаМедианМс",
                       "НедостаточноДанных", "guest-stats/2"):
            self.assertIn(needle, self.code if "guest-stats/2" not in needle else self.text)
        self.assertNotIn("03-1.0", self.text)

    def test_repeats_only_by_keys_and_independence_definition(self):
        self.assertNotIn("МаксимумПовторовВНаблюдении", self.code)
        self.assertIn('ВРег(СокрЛП(Строка(БенчмаркЯдро.ЗначениеПоляСтруктуры(Наблюдение, "ИсточникТаймера", ""))))', self.code)
        self.assertIn("повторы не создаются декларацией", self.code)
        self.assertIn("Декларация = Истина", self.code)
        self.assertIn("КлючиОтклонений.Найти(КлючКонтроля)", self.code)

    def test_field_reads_delegated_to_core(self):
        # simplify-миграция: локальный ПолучитьПоле удалён, все прежние места
        # чтения полей (90 вызовов до миграции, вкл. тела обёрток) идут в Ядро
        # с явным умолчанием у каждого вызова; обёртки сохранены.
        self.assertNotIn("Функция ПолучитьПоле", self.code)
        self.assertNotIn("ПолучитьПоле(", self.code)
        self.assertEqual(self.code.count("БенчмаркЯдро.ЗначениеПоляСтруктуры("), 90)
        self.assertIn("Функция ПолучитьМассивПоля(", self.code)
        self.assertIn("Функция ЧислоПоля(", self.code)
        self.assertEqual(
            self.code.count("Значение = БенчмаркЯдро.ЗначениеПоляСтруктуры(Источник, Имя, Неопределено);"), 2)

    def test_gates_present(self):
        for needle in ("Объём пары не равен", "ПерекрытиеПодтверждено = Ложь",
                       "Фактический дефицит работников не наблюдён",
                       "Целостность группы нарушена", "Разнобой единиц",
                       "не равен прогону входа", "Привязка038",
                       "УстройствоИлиMount", "ЖурналСУБДПодтверждён",
                       "не синхронен по времени", "НеотображённыеНаблюдения",
                       "ИнтервалНачалоUtc", "ДлительностьМс > 1",
                       "БлокируетСильныйВердикт"):
            self.assertIn(needle, self.code)
        self.assertNotIn("ДлительностьМс > 0", self.code)

    def test_fixture_texts_match_module_rules(self):
        for _, case in all_cases():
            for v in case["ОжидаемыйВывод"]["Выводы"]:
                self.assertIn(v["ИнтерпретацияИсходов"], self.text, case["ИдентификаторПримера"])
                self.assertIn(v["ОпровергающееНаблюдение"], self.text, case["ИдентификаторПримера"])
                self.assertIn(v["Адресат"], self.text, case["ИдентификаторПримера"])

    def test_check_codes_exist_in_catalog(self):
        catalog = CATALOG.read_text(encoding="utf-8")
        codes = set(re.findall(r'"\d{3}\|([A-Z_0-9]+)\|', catalog))
        for _, case in all_cases():
            for v in case["ОжидаемыйВывод"]["Выводы"]:
                for code in v["КодДоступнойПроверки"].split(";"):
                    self.assertIn(code.strip(), codes, (case["ИдентификаторПримера"], code))

    def test_docs_cover_contract_and_stats_is_real(self):
        doc = DOC.read_text(encoding="utf-8")
        stats = STATS_DOC.read_text(encoding="utf-8")
        self.assertIn("guest-stats/2", stats)
        for needle in ("03-2.2", "ПризнакПригодности", "Ограниченно пригодна",
                       "СравнитьСтупени", "НедостаточноДанных", "targetPath",
                       "Привязка038", "ДлительностьМс > 1"):
            self.assertIn(needle, doc)
        # «02 ещё каркас» убран: вход — фактический guest-stats/2 (08 может быть каркасом)
        self.assertNotIn("02 ещё каркас", doc)
        self.assertNotIn("задача 02, ещё не реализована", doc)
        self.assertNotIn('"пригодно"', doc)


if __name__ == "__main__":
    unittest.main()
