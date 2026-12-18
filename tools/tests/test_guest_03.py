"""Статические проверки правил диагностики гостя (задача 03, 03-2.2).

Проверяются реальные артефакты репозитория:
- Module.bsl общего модуля БенчмаркПравилаДиагностики (версии, экспорты,
  гейты, делегирование чтения полей в Ядро);
- каталог доступных проверок БенчмаркДиагностикиBSL и документы
  docs/guest-rules.md и docs/guest-statistics.md;
- согласованность текстов фикстур guest с правилами модуля и каталогом.

Фикстурные ожидания и Python-зеркало логики удалены: они проверяли
собственную копию ожиданий, а не BSL, и не могли поймать расхождение с
кодом 1С. Семантика случаев проверяется в test_guest_acceptance.py по
живому выводу. Живое BSL-исполнение здесь не заявляется.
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


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def all_cases():
    """Все случаи фикстур: (строка гипотезы, случай) — только для сверки
    текстов фикстур с реальным BSL и каталогом."""
    cases = []
    for row, fname in ROW_FILES.items():
        for case in load(fname)["Случаи"]:
            cases.append((row, case))
    for case in load("rules-special.json")["Случаи"]:
        cases.append((case["СтрокаГипотезы"], case))
    return cases


def strip_comments(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("//"))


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
