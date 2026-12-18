"""Статические проверки модуля границы нагрузки (задача 07).

Проверяется только текст модуля BSL:
- БенчмаркПределНагрузки/Module.bsl.

Зеркальные Python-модели логики (план лестницы, половинное уточнение,
классификация повтора, насыщение, восстановление, поиск границы) и прогоны
синтетических фикстур limit-*.json удалены: они проверяли собственную копию
логики, а не BSL, и не могли поймать расхождение с кодом 1С. Сами фикстуры
остаются артефактами, их читает BSL-тест Тест_Гость07_Предел.

Оставлены статические guard'ы по маркерам, экспортам, раздельности критериев
и делегированию в БенчмаркЯдро. Живой запуск 1С этим файлом не выполняется.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIMIT_BSL = (ROOT / "edt/benchmark/src/CommonModules"
             / "БенчмаркПределНагрузки/Module.bsl")


def segment(src, start_marker, end_marker):
    start = src.index(start_marker)
    end = src.index(end_marker, start)
    return src[start:end]


class Guest07StaticBslTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.src = LIMIT_BSL.read_text(encoding="utf-8")

    def test_versions_and_exports_present(self):
        self.assertIn('Возврат "guest/1"', self.src)
        self.assertIn('Возврат "guest-limit/1"', self.src)
        for marker in ("Функция ВерсияПредела",
                       "Функция СформироватьПланЛестницы",
                       "Функция РассчитатьТочкуУточнения",
                       "Функция КлассифицироватьПовторСтупени",
                       "Функция НайтиГраницуНагрузки"):
            self.assertIn(marker, self.src)

    def test_module_is_pure_analysis_and_does_not_launch(self):
        # граница в шапке: ступени запускает координатор 06 вызывающим раннером
        self.assertIn("ЧИСТЫЙ АНАЛИЗ", self.src)
        self.assertIn("координатор", self.src)
        self.assertIn("вызывающим раннером", self.src)
        self.assertNotIn("ФоновыеЗадания.", self.src)
        self.assertNotIn("БенчмаркИсполнительНагрузки.", self.src)
        self.assertNotIn("ЗапуститьСтупень", self.src)

    def test_separate_criteria_and_confirmation_rule_markers(self):
        seg = segment(self.src, "Функция КлассифицироватьПовторСтупени",
                      "Функция НайтиГраницуНагрузки")
        for marker in ('Вставить("НарушениеP95"', 'Вставить("НарушениеОшибок"',
                       'Вставить("Нарушение", Истина)',
                       'Вставить("НасыщениеНаПовторе", Ложь)',
                       'Вставить("Очередь", Истина)'):
            self.assertIn(marker, seg, marker)
        self.assertIn("ПорогНасыщенияПрироста", self.src)
        self.assertIn("0.10", self.src)
        # D1/D4/D6 статика: строгий гейт восстановления и флага P95
        self.assertIn('Восстановление.Статус = "ВБюджете"', self.src)
        self.assertIn("Не Классификация.ГоденДляГраницы", self.src)
        self.assertIn("ФлагP95 = Истина", self.src)
        self.assertIn("МинимумПовторовНасыщения", self.src)
        self.assertIn('Вставить("ОдновременноФактПоПовторам"', self.src)
        self.assertIn("Функция МедианаЧисел", self.src)
        self.assertIn("нужен ещё повтор", self.src)
        self.assertIn("Экстраполяция запрещена", self.src)

    def test_no_invalid_step_loop_construction(self):
        # QA EDT: «Для ... По 1 Шаг -1 Цикл» — недопустимая лексема «Шаг»;
        # обратные проходы сортировок идут через Пока с уменьшением индекса.
        self.assertNotIn("Шаг -", self.src)
        self.assertIsNone(re.search(r"По\s+1\s+Шаг\b", self.src))
        self.assertIn("Пока ИндексВнутр > 1 Цикл", self.src)

    def test_core_helpers_delegated_no_local_copies(self):
        # simplify-миграция: тела ПолеСтруктуры/ЭтоЧисло/ЭтоЦелоеЧисло/
        # ОбъединитьСтроки живут только в БенчмаркЯдро (экспорты Значение-
        # ПоляСтруктуры/ЭтоЧисло/ЭтоЦелоеЧисло/ОбъединитьСтроки); локальных
        # определений и голых вызовов быть не должно, каждый прежний вызов
        # обязан делегировать в Ядро. ЭтоЦелоеЧисло модуля было с обратными
        # операндами («Значение = Цел(Значение)») — принята каноническая
        # форма Ядра («Цел(Значение) = Значение»), семантически тождественна.
        for marker in ("Функция ПолеСтруктуры(", "Функция ОбъединитьСтроки(",
                       "Функция ЭтоЧисло(", "Функция ЭтоЦелоеЧисло(",
                       "Локальный хелпер"):
            self.assertNotIn(marker, self.src, marker)
        for fn in ("ЗначениеПоляСтруктуры", "ЭтоЧисло", "ЭтоЦелоеЧисло",
                   "ОбъединитьСтроки"):
            self.assertIn(f"БенчмаркЯдро.{fn}(", self.src, fn)
        for bare in ("ПолеСтруктуры", "ЭтоЧисло", "ЭтоЦелоеЧисло",
                     "ОбъединитьСтроки"):
            self.assertIsNone(
                re.search(r"(?<![\w.])" + bare + r"\s*\(", self.src), bare)
        calls = [ln for ln in self.src.splitlines()
                 if "БенчмаркЯдро.ОбъединитьСтроки(" in ln]
        self.assertTrue(calls)
        for ln in calls:
            self.assertIn('"; "', ln)

    def test_no_stub_left_and_no_users_field(self):
        self.assertNotIn("не реализован (задача 07, каркас 00)", self.src)
        # слова «пользователи» допустимы только в запретах шапки/ограничений
        for line in self.src.splitlines():
            if "Вставить(" in line:
                self.assertNotIn("Пользовател", line, line)

    def test_bsL_uses_guest_profiles_2_and_stats_grade(self):
        self.assertIn("guest-profiles/2", self.src)
        self.assertIn("ПризнакПригодности", self.src)
        self.assertIn("ДоступенP95", self.src)
        self.assertIsNone(re.search(r'Вставить\("ВерсияПредела",\s*"guest-limit/2"', self.src))


if __name__ == "__main__":
    unittest.main()
