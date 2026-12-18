"""Статические проверки профилей нагрузки и пределов (задача 04).

Проверяется только текст реальных файлов:
- БенчмаркПрофилиНагрузки/Module.bsl (профили, валидатор, снимок плана);
- БенчмаркРаннер/Module.bsl и БенчмаркХранилищеПрогонов/Module.bsl
  (числа TX, C3);
- benchmarks/profiles/*.json (совпадение с литералами встроенных профилей).

Зеркальные Python-модели логики (валидатор, построитель снимка, план из
снимка) и фикстурные прогоны удалены: они проверяли собственную копию
логики, а не BSL, и не могли поймать расхождение с кодом 1С.

Живой запуск 1С этим файлом не выполняется. YAxUnit-модуль
Тест_Гость04_Профили сознательно не создан — незарегистрированный файл
ломает test_yaxunit_safe_filter (прецедент 01/03).
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILES = ROOT / "benchmarks/profiles"
BSL_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркПрофилиНагрузки/Module.bsl"
RUNNER_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"
STORAGE_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"


def load_profile(name):
    return json.loads((PROFILES / name).read_text(encoding="utf-8"))


class Guest04StaticContractTests(unittest.TestCase):
    def test_tx_numbers_match_runner_and_storage_statically(self):
        runner = RUNNER_PATH.read_text(encoding="utf-8")
        storage = STORAGE_PATH.read_text(encoding="utf-8")
        bsl = BSL_PATH.read_text(encoding="utf-8")
        # раннер: объём и бюджеты адресной пары
        self.assertIn("Макс(2, Цел(15 * Масштаб))", runner)
        self.assertIn("Макс(20, 250 * Масштаб)", runner)
        self.assertIn("Макс(15, 150 * Масштаб)", runner)
        # хранилище: тот же объём пишется в work_records точки плана
        self.assertIn("Макс(2, Цел(15 * Масштаб))", storage)
        self.assertIn("work_records=", storage)
        # модуль 04: константы с явной ссылкой на владельца-раннер (C3)
        for marker in ('"ЗаписейНаЕдиницуМасштаба", 15', '"МинимумЗаписейTX", 2',
                       '"БюджетSplitНаЕдиницуМасштабаМс", 250',
                       '"МинимумБюджетаSplitМс", 20',
                       '"БюджетBatchНаЕдиницуМасштабаМс", 150',
                       '"МинимумБюджетаBatchМс", 15', '"ВладелецЧисел", "БенчмаркРаннер"'):
            self.assertIn(marker, bsl)

    def test_bsl_declares_versions_guarantees_and_no_launch(self):
        src = BSL_PATH.read_text(encoding="utf-8")
        self.assertIn('Возврат "guest/1"', src)
        self.assertIn('Возврат "guest-profiles/2"', src)
        for marker in ("Функция ПолучитьПрофиль", "Функция ПроверитьПрофиль",
                       "Функция СформироватьСнимокПлана", "Функция ПланИзСнимка",
                       "Функция РеестрКлючейСнимка", "Функция КонстантыTX",
                       "guest-fast-single", "guest-posting", "guest-mixed",
                       "ФактическийОбъёмTXЗаписей", "work_records точки плана A",
                       "СоздаватьПараллельнуюНагрузку = Ложь",
                       "Тяжёлый режим требует подтверждения изолированной тестовой ИБ",
                       # D/D6/п.8/п.3 ревью — маркеры обеих реализаций в шапке/коде
                       "ЧислоПовторов обязательно", "whitelist {мс, нс/итер}",
                       "ЕдиницаБюджета должна быть", "ПаузаМс превышает ОкноСекунд*1000",
                       "ПлановоеЧислоНаблюдений", "ОграничениеВыборки",
                       "ниже минимума P95 (guest-stats/2)",
                       "аттестация оператора, НЕ верификация",
                       "ОпределитьРежимИБ", "паспорт 01",
                       "ОтпечатокПолейСравнения не совпадает"):
            self.assertIn(marker, src)
        # захват «масштаб = сеансы» недопустим ни в тексте модуля
        self.assertNotIn("Масштаб = ЗапрошеноРаботников", src)
        # профиль сам ничего не запускает: нет вызовов фоновых заданий/исполнителя
        self.assertNotIn("ФоновыеЗадания", src)
        self.assertNotIn("БенчмаркИсполнительНагрузки", src)

    def test_core_helpers_delegated_no_local_copies(self):
        # simplify-миграция: тела ПолеСтруктуры/ЭтоЧисло/ЭтоЦелоеЧисло живут
        # только в БенчмаркЯдро (экспорты ЗначениеПоляСтруктуры/ЭтоЧисло/
        # ЭтоЦелоеЧисло); локальных определений и голых вызовов быть не
        # должно, каждый прежний вызов обязан делегировать в Ядро.
        # СоединитьСтроки НЕ мигрирует: это локальная платформенная тема
        # (СтрСоединить), определение и вызовы остаются как были.
        src = BSL_PATH.read_text(encoding="utf-8")
        for marker in ("Функция ПолеСтруктуры(", "Функция ЭтоЧисло(",
                       "Функция ЭтоЦелоеЧисло("):
            self.assertNotIn(marker, src, marker)
        for fn in ("ЗначениеПоляСтруктуры", "ЭтоЧисло", "ЭтоЦелоеЧисло"):
            self.assertIn(f"БенчмаркЯдро.{fn}(", src, fn)
        for bare in ("ПолеСтруктуры", "ЭтоЧисло", "ЭтоЦелоеЧисло"):
            self.assertIsNone(
                re.search(r"(?<![\w.])" + bare + r"\s*\(", src), bare)
        self.assertIn("Функция СоединитьСтроки(", src)
        self.assertNotIn("БенчмаркЯдро.СоединитьСтроки(", src)

    def test_no_abs_call_validate_clean_idiom(self):
        # Регрессия validate-11qa (б): «Абс» побайтно было корректным
        # кириллическим U+0410 U+0431 U+0441, но EDT этой сборки функцию
        # «Абс» не определяет (единственная empty-checkId находка модуля
        # 04). Замена на идиом принятого модуля 02 — Макс(x, -x) —
        # семантически тождественна и validate-чиста.
        src = BSL_PATH.read_text(encoding="utf-8")
        self.assertNotIn("Абс(", src)
        self.assertIn("Макс(СуммаДолей - 1, 1 - СуммаДолей) > 0.000001", src)

    @staticmethod
    def _parse_bsl_number(tok):
        tok = tok.strip()
        return int(float(tok)) if float(tok) == int(float(tok)) else float(tok)

    def test_bsl_builtin_profiles_match_json_field_by_field(self):
        """Встроенные профили BSL vs JSON, поле-в-поле.

        Разбор: НовыйПрофиль(...) и НоваяОперация(...) литералы секции
        ПолучитьПрофиль в Module.bsl сравниваются с JSON-профилем.
        Граница: парсер понимает только литеральные вызовы в текущем стиле
        (строки в кавычках, числа, Истина/Ложь) — живого BSL не исполняет.
        """
        src = BSL_PATH.read_text(encoding="utf-8")
        files = {"GUEST-FAST-SINGLE": "guest-fast-single.json",
                 "GUEST-POSTING": "guest-posting.json",
                 "GUEST-MIXED": "guest-mixed.json"}
        for bsl_code, fname in files.items():
            with self.subTest(profile=fname):
                doc = load_profile(fname)
                section_start = src.index(f'Если Код = "{bsl_code}"')
                rest = src[section_start:]
                end = rest.find('Возврат Профиль;')
                section = rest[:end]
                m = re.search(
                    r'НовыйПрофиль\("[^"]+",\s*([\d.]+),\s*([\d.]+),\s*(Истина|Ложь),'
                    r'\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),\s*([\d.]+),'
                    r'\s*([\d.]+)\)', section)
                self.assertIsNotNone(m, f"НовыйПрофиль не найден: {fname}")
                (scale, workers, parallel, window, job_limit, scale_limit,
                 data_limit, time_limit, err_share) = m.groups()
                expect = {
                    "Масштаб": self._parse_bsl_number(scale),
                    "ЗапрошеноРаботников": self._parse_bsl_number(workers),
                    "СоздаватьПараллельнуюНагрузку": parallel == "Истина",
                    "ОкноСекунд": self._parse_bsl_number(window),
                    "ПределЧислаЗаданийПрофиля": self._parse_bsl_number(job_limit),
                    "ПределМасштаба": self._parse_bsl_number(scale_limit),
                    "ПределОбъёмаДанных": self._parse_bsl_number(data_limit),
                    "ПределВремениСекунд": self._parse_bsl_number(time_limit),
                    "МаксимальнаяДоляОшибок": float(err_share),
                }
                for field, value in expect.items():
                    self.assertEqual(doc[field], value, f"{fname}.{field}")
                heavy = ("Профиль.РежимТяжёлый = Истина" in section)
                self.assertEqual(doc["РежимТяжёлый"], heavy, f"{fname}.РежимТяжёлый")
                self.assertIs(doc["ПодтвержденаИзолированнаяТестоваяИБ"], False)
                ops = re.findall(
                    r'НоваяОперация\("([^"]+)",\s*([\d.]+),\s*"([^"]+)",\s*([\d.]+),'
                    r'\s*([\d.]+),\s*"([^"]+)",\s*([\d.]+)\)', section)
                self.assertEqual(len(ops), len(doc["Операции"]), fname)
                for got, want in zip(ops, doc["Операции"]):
                    code_op, share, mode, pause, budget, unit, repeats = got
                    self.assertEqual(code_op, want["КодОперации"])
                    self.assertAlmostEqual(float(share), want["ДоляСмеси"])
                    self.assertEqual(mode, want["РежимКлючей"])
                    self.assertEqual(self._parse_bsl_number(pause), want["ПаузаМс"])
                    self.assertEqual(self._parse_bsl_number(budget), want["Бюджет"])
                    self.assertEqual(unit, want["ЕдиницаБюджета"])
                    self.assertEqual(self._parse_bsl_number(repeats),
                                     want["ЧислоПовторов"])


if __name__ == "__main__":
    unittest.main()
