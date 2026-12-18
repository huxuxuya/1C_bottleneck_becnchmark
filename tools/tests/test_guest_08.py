"""Статические проверки матрицы взаимного влияния (задача 08).

Проверяется только текст модуля BSL:
- БенчмаркВлияниеНагрузок/Module.bsl.

Зеркальные Python-модели логики (evaluate_cell, build_matrix,
compare_steps, controls_for_03) и прогоны по синтетическим фикстурам
influence-* удалены: они проверяли собственную копию логики и вручную
посчитанные ожидания, а не BSL, и не могли поймать расхождение с кодом 1С.
Оставлены:
- статические guard'ы: версии и экспорты, границы с 06 и 02;
- маркеры честности клиентского контроля и перекрытия окон;
- конструкции ревью D1-D8 в тексте BSL;
- структурные проверки текста (нет заглушек, опечаток и лишних копий).

Живая матрица этим файлом не запускается.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE = (ROOT / "edt/benchmark/src/CommonModules"
          / "БенчмаркВлияниеНагрузок/Module.bsl")


# --------------------------------------------------------------------------
# Статика BSL и контракт 03
# --------------------------------------------------------------------------

def strip_comments(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("//"))


class Guest08StaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = MODULE.read_text(encoding="utf-8")
        cls.code = strip_comments(cls.text)

    def test_exports_versions_and_no_stub_marker(self):
        self.assertNotIn("КАРКАС задачи 00", self.text)
        for needle in ('Возврат "guest/1"', '"guest-influence/1"',
                       "Функция СформироватьМатрицуВлияния",
                       "Функция ОценитьЯчейкуМатрицы(",
                       "Функция СформироватьКонтролиДляПравил03",
                       "СтупеньГодитсяДляВывода"):
            self.assertIn(needle, self.text)

    def test_pure_analysis_no_load_launch_and_boundary_with_06(self):
        self.assertNotIn("БенчмаркРаннер.", self.code)
        self.assertNotIn("ВыполнитьПоКоду", self.code)
        self.assertNotIn("ВыполнитьПолныйПрогон", self.code)
        self.assertNotIn("ЗапуститьСтупень", self.code)
        for needle in ("принимает ГОТОВЫЕ серии от вызывающего",
                       "Сам нагрузки не запускает",
                       "общее пересечение окон работников по 06",
                       "ОдновременноРаботало = Неопределено"):
            self.assertIn(needle, self.text)

    def test_threshold_delegated_to_02_not_duplicated(self):
        # минимум два вызова СравнитьСтупени: эффект и восстановление фона
        self.assertGreaterEqual(
            self.code.count("БенчмаркСтатистикаНагрузки.СравнитьСтупени"), 2)
        self.assertIn("guest-stats/2", self.text)
        self.assertNotIn("0.10", self.code)
        self.assertNotIn("МинимальныйОтносительныйЭффект", self.code)

    def test_client_and_overlap_honesty_markers(self):
        low = self.text.lower()
        self.assertIn("серверная имитация клиента запрещена", low)
        self.assertIn("srvr", low)
        self.assertIn("проба 027", low)
        for needle in ("НетПерекрытия", "ФонНеВосстановился",
                       "СтопСледующийСценарий", "СерияСомнительна",
                       "ПерекрытиеПодтверждено",
                       "ОтклонениеПовторяетсяВКонтроле",
                       "ОтклонениеОтсутствуетВКонтроле",
                       "КонтролируетНаблюдения", "НезависимыйКонтроль"):
            self.assertIn(needle, self.text)

    def test_d1_bsl_fitness_precheck_not_inverted_exact_lines(self):
        # Критическая инверсия ревью: без «Не» хорошие ступени шли в
        # НетДанных, а непригодные — в сравнение. Assert дословно по BSL.
        self.assertIn("ИначеЕсли Не СтупеньГодитсяДляВывода(СтупеньДо) Тогда",
                      self.code)
        self.assertIn("ИначеЕсли Не СтупеньГодитсяДляВывода(СтупеньВоВремя) Тогда",
                      self.code)
        self.assertNotIn("ИначеЕсли СтупеньГодитсяДляВывода(СтупеньДо)",
                         self.code)
        self.assertNotIn("ИначеЕсли СтупеньГодитсяДляВывода(СтупеньВоВремя)",
                         self.code)

    def test_d2_d3_d5_bsl_constructions_present(self):
        # D2: объём ДО/ПОСЛЕ в восстановлении; D5: insufficient-ветка
        # восстановления; D3: явное поле через Свойство (не значение).
        self.assertIn("ОбъёмыФазНеСопоставимы(СтупеньДо, СтупеньПосле)",
                      self.code)
        self.assertIn('Свойство("ОдновременноРаботало"', self.code)
        self.assertIn("ОдновременноЯвноНеопределено", self.code)
        self.assertIn("Интенсивность не передана вызывающим", self.text)

    def test_d6_header_priority_matches_code_exactly(self):
        self.assertIn("приоритет Вывод: Пропуск > НетПерекрытия (ярлык; флаги фона",
                      self.text)
        self.assertIn("сохраняются) > ФонНеВосстановился > НетДанных > conclusive",
                      self.text)

    def test_d7_d8_bsl_constructions_present(self):
        self.assertIn("КлиентскиеВызовыДоступны", self.code)
        self.assertIn("МаршрутСодержитТокенSRVR(Маршрут)", self.code)
        self.assertIn("Функция МаршрутСодержитТокенSRVR", self.text)
        self.assertIn('"CLIENT_CALL"', self.code)
        # D8: хелпер insufficient ищет в Вывод+Причина, используется >=2 раз
        self.assertIn('БенчмаркЯдро.ЗначениеПоляСтруктуры(Сравнение, "Вывод")', self.code)
        self.assertIn('БенчмаркЯдро.ЗначениеПоляСтруктуры(Сравнение, "Причина")', self.code)
        self.assertGreaterEqual(self.code.count("СравнениеНедостаточноДанных(Сравнение)"), 2)
        self.assertIn("Известная граница", self.text)

    def test_no_bare_vidnagruzka_identifier_typo(self):
        # Регрессия validate-edt (empty-checkId строка 171): голый
        # идентификатор ВидНагрузка вместо ВидНагрузки — в рантайме 1С
        # ошибка на любом структурном входе. Ищем точным токеном:
        # ВидНагрузки содержит подстроку ВидНагрузка, поэтому границы
        # слова обязательны с обеих сторон.
        bare = re.findall(r"(?<![\w])ВидНагрузка(?![\w])", self.text)
        self.assertEqual(bare, [])
        # присваивание и чтение — одно имя (строки СформироватьМатрицыВлияния)
        self.assertIn('ВидНагрузки = БенчмаркЯдро.ЗначениеПоляСтруктуры(Вход, "ВидНагрузки")',
                      self.code)
        self.assertIn('(ВидНагрузки = Неопределено, "", Строка(ВидНагрузки))',
                      self.code)

    def test_field_and_number_helpers_delegate_to_core_no_local_copies(self):
        # Simplify-миграция: ПолеСтруктуры -> БенчмаркЯдро.ЗначениеПоляСтруктуры,
        # ЭтоЧисло -> БенчмаркЯдро.ЭтоЧисло; локальных определений не осталось,
        # все вызовы квалифицированы. МаршрутSRVR — исключение: остаётся
        # локальным экспортом, его зовёт форма.
        self.assertNotIn("Функция ПолеСтруктуры", self.text)
        self.assertNotIn("Функция ЭтоЧисло", self.text)
        self.assertIn("БенчмаркЯдро.ЗначениеПоляСтруктуры(", self.code)
        self.assertIn("БенчмаркЯдро.ЭтоЧисло(", self.code)
        self.assertEqual(
            re.findall(r"(?<![\w.])ПолеСтруктуры\s*\(", self.code), [])
        self.assertEqual(
            re.findall(r"(?<![\w.])ЭтоЧисло\s*\(", self.code), [])
        self.assertIn(
            "Функция МаршрутСодержитТокенSRVR(Знач МаршрутВРег) Экспорт",
            self.text)

    def test_no_array_constructor_with_elements(self):
        for line in self.code.splitlines():
            self.assertNotIn("Новый Массив(", line)


if __name__ == "__main__":
    unittest.main()
