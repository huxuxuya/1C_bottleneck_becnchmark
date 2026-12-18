"""Статические проверки планировщика различающих проверок (задача 09, guest-plan/1).

Зеркальная Python-модель планировщика и фикстурные прогоны удалены: они
проверяли собственную копию логики, а не BSL. Проверяется реальный текст
модуля БенчмаркПланДиагностики, каталог БенчмаркДиагностикиBSL, документация
docs/guest-plan.md и маркеры версии правил в plan-cases.json.
Живое исполнение BSL/раннера здесь не заявляется.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркПланДиагностики/Module.bsl"
CATALOG_BSL = ROOT / "edt/benchmark/src/CommonModules/БенчмаркДиагностикиBSL/Module.bsl"
DOC = ROOT / "docs/guest-plan.md"


def load_catalog():
    text = CATALOG_BSL.read_text(encoding="utf-8")
    catalog = {}
    for num, code, profile, status in re.findall(
            r'"(\d{3})\|([A-Z0-9_]+)\|[^"]*?\|([A-Z0-9_]+)\|([^"|]+)\|', text):
        catalog[code] = {"Номер": num, "Профиль": profile.strip(), "Статус": status.strip()}
    return catalog


CATALOG = load_catalog()


def _fn_body(code, name):
    m = re.search(r"(?:Функция|Процедура) " + re.escape(name) + r"\b(.*?)(?:КонецФункции|КонецПроцедуры)", code, re.S)
    assert m, name
    return m.group(1)


def strip_comments(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("//"))


class TestGuest09BslStatic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = MODULE.read_text(encoding="utf-8")
        cls.code = strip_comments(cls.raw)

    def test_planner_never_launches(self):
        for forbidden in ("ВыполнитьПоКоду", "БенчмаркИсполнительНагрузки",
                          "ТекущаяУниверсальнаяДата", "Новый УникальныйИдентификатор",
                          "ЗапускБенчмарка"):
            self.assertNotIn(forbidden, self.code, forbidden)

    def test_only_fast_profile_is_assigned_to_steps(self):
        assignments = re.findall(r'Вставить\("КодПрофиля",\s*"([^"]+)"\)', self.code)
        self.assertTrue(assignments)
        self.assertEqual(set(assignments), {"guest-fast-single"})
        self.assertIn("РежимТяжёлый", self.code)
        self.assertIn("ТребуемоеОтдельноеПодтверждение", self.code)
        self.assertIn("требуется отдельное подтверждение", self.code)

    def test_control_table_in_bsl_uses_catalog_codes(self):
        bsl_tables = re.findall(r'МассивИзСтрок\("([^"]+)"\)', self.code)
        self.assertTrue(bsl_tables)
        table_codes = [code for table in bsl_tables for code in table.split(";")]
        for expected in ("RPHOST_SATURATION", "TX_SINGLE_COMMIT", "DB_WARM_INDEX_LOOKUP",
                         "CLIENT_SERVER_CALL"):
            self.assertIn(expected, table_codes, expected)
        for code in table_codes:
            self.assertIn(code, CATALOG, code)
            self.assertIn(code, self.code, code)

    def test_catalog_unavailable_codes_block_r7(self):
        for code in ("NET_SMALL_RTT", "NET_SINGLE_FLOW", "CLIENT_SERVER_CALL"):
            self.assertEqual(CATALOG[code]["Профиль"], "UNAVAILABLE", code)

    def test_antiloop_and_038_and_alias_present(self):
        for phrase in ("ВыполненныеШаги", "без нового факта", "038 не назначается",
                       "TX_SPLIT_COMMIT", "один фактор", "guest-plan/1",
                       "БюджетВремениИсчерпан", "НетДоступногоКонтроля",
                       "ПовторБезНовогоФактаЗапрещён", "СрезанныеШаги"):
            self.assertIn(phrase, self.code, phrase)

    @staticmethod
    def _fn_body(code, name):
        return _fn_body(code, name)

    def test_d1_d9_bsl_step_carries_run_interval_confidence(self):
        body = _fn_body(self.code, "НовыйШаг")
        for field in ("ИдентификаторПрогонаИсходный", "ИнтервалНачалоUtc", "ИнтервалКонецUtc",
                      "СмещениеЧасовогоПояса", "УверенностьЛокализации", "СтатусВнешнейГипотезы"):
            self.assertIn('Вставить("%s"' % field, body, field)
        branch = _fn_body(self.code, "НоваяВетка")
        for field in ("ИнтервалНачалоUtc", "УверенностьЛокализации", "СтатусВнешнейГипотезы",
                      "ИдентификаторПрогонаИсходный"):
            self.assertIn('Вставить("%s"' % field, branch, field)

    def test_d2_suffix_assigned_to_step_itself_bsl(self):
        self.assertRegex(self.code, r"Кандидат\.Шаг\.ИдентификаторШага\s*=")

    def test_d3_canonical_combo_sorted_bsl(self):
        body = _fn_body(self.code, "КаноническаяКомбинация")
        self.assertIn("СортироватьСтроки(", body)
        self.assertGreaterEqual(self.code.count("КаноническаяКомбинация("), 3)

    def test_d4_suffix_computed_before_done_check_bsl(self):
        main = _fn_body(self.code, "СформироватьПланДиагностики")
        suffix_pos = main.find("Кандидат.Шаг.ИдентификаторШага")
        done_pos = main.find("Выполнено.Идентификаторы.Найти(ИдентификаторШага)")
        self.assertGreater(suffix_pos, -1)
        self.assertGreater(done_pos, -1)
        self.assertLess(suffix_pos, done_pos)

    def test_d5_binding_only_top_level_bsl(self):
        body = _fn_body(self.code, "Привязка038ПолнаВИсточнике")
        self.assertIn('ПолеИС(Источник, "Привязка038"', body)
        self.assertNotIn("Привязка038ПолнаВИсточнике(Вывод)", self.raw)
        self.assertIn("Привязка038ПолнаВИсточнике(Вход)", self.raw)
        self.assertIn("Привязка038", self.raw)

    def test_d6_r1_sanitize_bsl(self):
        body = _fn_body(self.code, "НовыйШаг")
        self.assertIn("СтрЗаменить(", body)
        self.assertIn("не исполняемый шаг плана", body)
        self.assertIn("и под нагрузкой", body)

    def test_d7_profile_detection_bsl(self):
        body = _fn_body(self.code, "ЗаметкиТяжёлогоПрофиля")
        for needle in ("GUEST-POSTING",
                       "параллельное проведение", "не распознан", "ПрофильНеРаспознан"):
            self.assertIn(needle, body, needle)
        # D3 (решение ведущего): пометка posting — по коду, без флага.
        self.assertNotIn("СоздаватьПараллельнуюНагрузку", body)

    def test_d8_no_early_budget_exit_bsl(self):
        self.assertNotIn("не больше нуля", self.code)
        main = _fn_body(self.code, "СформироватьПланДиагностики")
        self.assertIn("НоваяСреза(", main)

    def test_version_0322_in_bsl_doc_fixtures(self):
        # План потребляет актуальные правила 03-2.2; 03-2.1/03-2.0
        # в BSL, доке и фикстурах не остаются.
        doc = DOC.read_text(encoding="utf-8")
        raw_fixtures = (FIXTURES / "plan-cases.json").read_text(encoding="utf-8")
        for text in (self.raw, doc, raw_fixtures):
            self.assertIn("03-2.2", text)
            self.assertNotIn("03-2.1", text)
            self.assertNotIn("03-2.0", text)

    def test_doc_contract_present(self):
        doc = DOC.read_text(encoding="utf-8")
        for phrase in ("guest-plan/1", "038", "ТребуемоеОтдельноеПодтверждение",
                       "тяжёл", "интегратор", "ВыполненныеШаги"):
            self.assertIn(phrase, doc)

    def test_d0_sort_constructions_static(self):
        code = strip_comments(MODULE.read_text(encoding="utf-8"))
        self.assertNotIn("Шаг -1", code)
        for name in ("СортироватьСтроки", "СортироватьОбёртки"):
            body = _fn_body(code, name)
            self.assertIn("Пока", body, name)
            self.assertRegex(code, r"Процедура " + name + r"\b")

    def test_d1_bsl_splits_both_separators_static(self):
        body = _fn_body(strip_comments(MODULE.read_text(encoding="utf-8")), "ВыполненныеШагиЧисла")
        self.assertIn('СтрЗаменить(КодыСтр, "+"', body)
        self.assertIn('СтрРазделить(СтрокаРазбитая, ";"', body)

    def test_d2_bsl_unified_priority_static(self):
        code = strip_comments(MODULE.read_text(encoding="utf-8"))
        body = _fn_body(code, "ИсходныйПрогонПоВыводу")
        pos_top = body.find('"ИдентификаторПрогона"')
        self.assertGreater(pos_top, -1)
        order = [body.find('ТекстПоля(Вход'), body.find('ТекстПоля(Вывод'), body.find('ТекстПоля(Паспорт')]
        self.assertTrue(all(x >= 0 for x in order), order)
        self.assertEqual(order, sorted(order))
        self.assertIn("ИсходныйПрогонПоВыводу(Вход, Вывод, Паспорт)",
                      _fn_body(code, "НовыйШаг"))

    def test_d4_bsl_sanitize_robust_static(self):
        body = _fn_body(strip_comments(MODULE.read_text(encoding="utf-8")), "НовыйШаг")
        self.assertIn("ВРег(", body)
        self.assertIn("ПОД НАГРУЗКОЙ", body)
        self.assertIn("НЕ ИСПОЛНЯЕМЫЙ ШАГ ПЛАНА", body)


if __name__ == "__main__":
    unittest.main()
