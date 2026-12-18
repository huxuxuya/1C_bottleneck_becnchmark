"""Заключение и передача администратору (задача 10) — статические проверки.

Проверяются статические артефакты модуля `БенчмаркЗаключение`, документа
docs/guest-report.md и наличие фикстур report-*: экспорт только после
санитизации и предварительного просмотра, отсутствие автоматической отправки
и записи файла, гейт заявки внешнему специалисту, безопасное чтение структур
без индексации непроверенных баз. Исполнение BSL на живых данных и
поведение Python-модели здесь не проверяются.
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "benchmarks/fixtures/guest"
MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркЗаключение/Module.bsl"
DOC = ROOT / "docs/guest-report.md"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def strip_comments(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("//"))


class BslStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = MODULE.read_text(encoding="utf-8")
        cls.code = strip_comments(cls.text)
        cls.doc = DOC.read_text(encoding="utf-8")

    def test_exports_and_pure_model(self):
        for needle in ("Функция СформироватьЗаключение(", "Функция СформироватьЗаключениеИзБлока(",
                       "Функция ПодготовитьЭкспортЗаключения(", "Функция СанитизироватьТекст(",
                       "10-1.0", "ПредпросмотрДоИсключенияПоказана"):
            self.assertIn(needle, self.text)
        for forbidden in ("HTTPСоединение", "ОтправитьПисьмо", "ЗаписатьТекстовыйФайл",
                          "ЗаписатьЗначениеВФайл", "БенчмаркРаннер.", "ВыполнитьПоКоду",
                          "Новый Массив("):
            self.assertNotIn(forbidden, self.code, forbidden)

    def test_sanitize_markers_and_no_recompute(self):
        for needle in ('"исключено: "', '"строка подключения"', '"имя пользователя"',
                       '"учётные данные"', '"содержимое документа"',
                       "автоматическая база", "не подбиралась", "явная пара A→C"):
            self.assertIn(needle, self.text)
        self.assertIn('Сравнение.АбсолютнаяРазница = БенчмаркЯдро.ЗначениеПоляСтруктуры(Сырьё, "АбсолютнаяРазница", Неопределено)', self.code)
        self.assertNotIn("ПослеЗначение - ДоЗначение", self.code)

    def test_field_reads_delegated_to_core(self):
        # simplify-миграция: локальный ПолучитьПоле удалён, все прежние места
        # чтения полей (148 вызовов до миграции, вкл. тела обёрток) идут в Ядро
        # с явным умолчанием у каждого вызова; обёртки сохранены.
        self.assertNotIn("Функция ПолучитьПоле", self.code)
        self.assertNotIn("ПолучитьПоле(", self.code)
        # 151 = 148 прежних + 3 чтения Код/Операция/Причина в СтрокиНепокрытого (D31-12/13).
        self.assertEqual(self.code.count("БенчмаркЯдро.ЗначениеПоляСтруктуры("), 151)
        self.assertIn("Функция ПолучитьМассивПоля(", self.code)
        self.assertIn("Функция ЧислоПоля(", self.code)
        self.assertEqual(
            self.code.count("Значение = БенчмаркЯдро.ЗначениеПоляСтруктуры(Источник, Имя, Неопределено);"), 2)

    def test_review_fixes_present_in_bsl(self):
        # D1: маркеры с «=»/«:»/«://» на конце не требуют второй разделитель.
        self.assertIn('ЗаканчиваетсяНа(Маркер, "=")', self.code)
        self.assertIn('ЗаканчиваетсяНа(Маркер, ":")', self.code)
        self.assertIn('ЗаканчиваетсяНа(Маркер, "://")', self.code)
        # D3: кавычечные JSON-ключи; (в) абсолютные пути; (г) денлист паспорта.
        for needle in ('"""HOSTNAME"""', '"""USERNAME"""', '"""PASSWORD"""',
                       '"""HOST"""', '"""USER"""', '"""LOGIN"""',
                       "ЗаменитьАбсолютныеПути", "СобиратьДенлистЭкспорта",
                       "ЗаменитьДенлистВТексте"):
            self.assertIn(needle, self.text, needle)
        # EDT-validate: переменная цикла «Исключение» — ключевое слово BSL,
        # дало 8 синтаксических находок QA 2026-12-13 каскадом с одной строки.
        self.assertNotIn("Для Каждого Исключение Из", self.code)
        self.assertNotIn(".Тип)", self.code)
        self.assertIn("ТипИсключения", self.code)
        # Строгий гейт заявки внешнему специалисту и дедуп краткого ответа.
        self.assertIn('Вывод.СтатусВнешнейГипотезы = "Гипотеза" И Вывод.Вердикт = "Подтверждено"',
                      self.text)
        self.assertIn("ПредставителиДляКраткогоОтвета(Выводы)", self.text)
        self.assertIn("КлючКраткойСтрокиВывода", self.text)

    def test_bsl_no_index_access_on_unchecked_bases(self):
        self.assertNotIn("Идентификаторы[Ключ]", self.code)
        self.assertNotIn("ИсточникПаспортов[КлючИсточника]", self.code)
        self.assertIn("ПараИдентификатора.Ключ", self.code)
        self.assertIn("ПараИдентификатора.Значение", self.code)
        self.assertIn("ПараИсточника.Значение", self.code)
        # Аудит: единственные индексирования в коде — защищённые Части[0]/[1]
        # (Количество()=2 выше) и скобки внутри строковых литералов-разделителей.
        allowed = ("Части[0]", "Части[1]", "()[]{}")
        offenders = [line.strip() for line in self.code.splitlines()
                     if "[" in line and not any(a in line for a in allowed)]
        self.assertEqual(offenders, [])

    def test_preview_only_after_sanitize_in_code_order(self):
        self.assertLess(self.text.index("ТекстСырой = СобратьТекстЗаключения"),
                        self.text.index("Санитизация = СанитизироватьТекст"))
        self.assertIn("ПредпросмотрПослеСанитизации", self.text)

    def test_docs_cover_rules(self):
        for needle in ("10-1.0", "ПредпросмотрДоИсключенияПоказана", "файл не пишет",
                       "автоматической отправки нет", "явная пара", "не усиливается",
                       "строка подключения", "hostname", "содержимое документа"):
            self.assertIn(needle, self.doc)

    def test_all_report_fixtures_present(self):
        for name in ("report-tx-full.json", "report-incomplete.json", "report-unavailable.json",
                     "report-no-compare.json", "report-two-deviations.json"):
            fixture = load(name)
            self.assertIn("Вход", fixture, name)
            self.assertIn("ОжидаемоеЗаключение", fixture, name)


if __name__ == "__main__":
    unittest.main()
