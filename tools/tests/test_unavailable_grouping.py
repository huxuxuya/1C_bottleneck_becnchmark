"""P1: дубли «Проверка недоступна: <Код>» схлопываются в одну группу.

Контракт маршрута (БенчмаркМаршрутДиагностики):
- одинаковые заголовки недоступных узлов под одним родителем собираются
  в соответствие по ключу «родитель|заголовок»;
- группы из 2+ членов получают родителя «Проверки недоступны: <Код> (N)»;
- дети переподчиняются группе и получают различающую подпись из реально
  доступных параметров ветки плана (операция / участок / интервал),
  фолбэк — порядковый номер;
- одиночные группы не трогаются;
- агрегация выполняется до ПометитьСлияния и ЗаполнитьИерархиюИПричины.
"""

from pathlib import Path
import re
import unittest


ROUTE_MODULE = (Path(__file__).resolve().parents[2] /
                "edt/benchmark/src/CommonModules/БенчмаркМаршрутДиагностики/Module.bsl")

FORM_MODULE = (Path(__file__).resolve().parents[2] /
               "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl")


def _body(module: str, pattern: str) -> str:
    match = re.search(pattern, module, re.IGNORECASE | re.DOTALL)
    assert match is not None, f"не найден блок: {pattern}"
    return match.group(0)


class UnavailableGrouping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.route = ROUTE_MODULE.read_text(encoding="utf-8-sig")
        cls.form = FORM_MODULE.read_text(encoding="utf-8-sig")

    def test_duplicates_collected_by_parent_and_title(self):
        collect = _body(self.route, r"// P1: собираем дубли.*?КонецЦикла;")
        self.assertIn('КлючГруппы = Узел.ИдентификаторРодителя + "|" + Узел.Заголовок;',
                      collect)
        self.assertIn('Если Узел.СостояниеУзла = "Недоступно" Тогда', collect)
        self.assertIn("МассивГруппы.Добавить(Новый Структура(\"Узел, Ветка\", Узел, ВеткаПлана));",
                      collect)

    def test_group_of_two_or_more_gets_counted_parent(self):
        collapse = _body(self.route,
                          r"// P1: схлопывание дублей.*?КонецЦикла;\n\n\t// --- завершённая пара")
        self.assertIn("Если ЧленыГруппы.Количество() < 2 Тогда", collapse)
        self.assertIn('"Проверки недоступны: " + КодГруппы + " (" + ЧленыГруппы.Количество() + ")"',
                      collapse)
        self.assertIn('УзелГруппы.СостояниеУзла = "Недоступно";', collapse)

    def test_children_reparented_and_distinguished(self):
        collapse = _body(self.route,
                          r"// P1: схлопывание дублей.*?КонецЦикла;\n\n\t// --- завершённая пара")
        self.assertIn("ЧленГруппы.Узел.ИдентификаторРодителя = ИдГруппы;", collapse)
        self.assertIn("ДетальНедоступности = ДеталиНедоступности(ЧленГруппы.Ветка, НомерЧлена);",
                      collapse)
        self.assertIn("ЧленГруппы.Узел.Заголовок = ЧленГруппы.Узел.Заголовок", collapse)
        self.assertIn('+ " — " + ДетальНедоступности;', collapse)

    def test_details_use_only_real_branch_parameters(self):
        details = _body(self.route, r"Функция ДеталиНедоступности\(.*?КонецФункции")
        # приоритет: операция, затем участок, затем интервал прогона, фолбэк — номер.
        order = [details.index(x) for x in
                 ('ТекстПоля(ВеткаПлана, "Операция")',
                  'ТекстПоля(ВеткаПлана, "ИзмеренныйУчасток")',
                  'ТекстПоля(ВеткаПлана, "ИнтервалНачалоUtc")')]
        self.assertEqual(order, sorted(order))
        self.assertIn('"измерение №" + Строка(Номер)', details)
        # сырые служебные токены ветки (RUN_) в подписи не должны появляться.
        self.assertNotIn("RUN_", details)

    def test_single_member_group_left_untouched(self):
        collapse = _body(self.route,
                          r"// P1: схлопывание дублей.*?КонецЦикла;\n\n\t// --- завершённая пара")
        skip = collapse.index("Если ЧленыГруппы.Количество() < 2 Тогда")
        parent_create = collapse.index("УзелГруппы = НовыйУзел(")
        self.assertLess(skip, parent_create)
        self.assertIn("Продолжить;", collapse[skip:parent_create])

    def test_aggregation_runs_before_merge_and_hierarchy_fill(self):
        collapse_at = self.route.index("// P1: схлопывание дублей")
        merge_at = self.route.index("ПометитьСлияния(Сборка.Узлы);")
        fill_at = self.route.index("ЗаполнитьИерархиюИПричины(Сборка.Узлы);")
        self.assertLess(collapse_at, merge_at)
        self.assertLess(merge_at, fill_at)

    def test_group_reasons_from_branch_cause_unique(self):
        collapse = _body(self.route,
                          r"// P1: схлопывание дублей.*?КонецЦикла;\n\n\t// --- завершённая пара")
        self.assertIn('ТекстПоля(ЧленГруппы.Ветка, "Причина")', collapse)
        self.assertIn("УзелГруппы.Ограничения.Найти(ПричинаЧлена) = Неопределено", collapse)
        self.assertIn("УзелГруппы.Ограничения.Добавить(ПричинаЧлена);", collapse)

    def test_form_collapse_key_uses_first_reason_text(self):
        # Форма сворачивает соседей только при непустом ключе причины;
        # после маршрутной агрегации группа — один прямой ребёнок с Ограничениями.
        key_block = _body(self.form,
                           r"// Одинаковые причины недоступности у соседей.*?КартаДетей\.Вставить\(ИдентификаторРодителяСвёртки, НовыеДетиРодителя\);")
        self.assertIn("ДанныеРебёнкаСвёртки.ПричинаНедоступностиПерваяТекстом", key_block)
        self.assertIn('Если ПустаяСтрока(КлючПричины) Тогда', key_block)

    def test_form_group_card_shows_problem_descendants(self):
        card = _body(self.form,
                      r"// Сводка группы для панели.*?СводкаТекстом = СтрСоединить\(ЧастиСводки, \" \"\);")
        self.assertIn("МаршрутСобратьПроблемныеПотомки(", card)
        self.assertIn('"Проблемные дочерние операции: "', card)

    def test_form_card_folds_identical_problem_strings_with_counter(self):
        card = _body(self.form,
                      r"// Сводка группы для панели.*?СводкаТекстом = СтрСоединить\(ЧастиСводки, \" \"\);")
        self.assertIn("СчетчикиПроблемных.Вставить(Проблема,", card)
        self.assertIn("ПроблемныеПотомки = ПроблемныеУникальные;", card)
        self.assertIn('ЗаписьПроблемной = ЗаписьПроблемной + " — "', card)
        self.assertIn('+ Строка(КоличествоПроблемной) + " раз"', card)

    def test_uniform_deviations_collapsed_after_unavailable_aggregation(self):
        unavailable_at = self.route.index("СхлопнутьОставшиесяНедоступные(Сборка.Узлы);")
        deviation_at = self.route.index("СхлопнутьОднообразныеОтклонения(Сборка.Узлы);")
        merge_at = self.route.index("ПометитьСлияния(Сборка.Узлы);")
        self.assertLess(unavailable_at, deviation_at)
        self.assertLess(deviation_at, merge_at)

    def test_deviation_grouping_key_and_counter(self):
        proc = _body(self.route,
                      r"Процедура СхлопнутьОднообразныеОтклонения\(.*?\nКонецПроцедуры")
        self.assertIn('Если Узел.СостояниеУзла <> "Отклонение" Тогда', proc)
        self.assertIn('Ключ = НРег(Узел.ИдентификаторРодителя) + "|"', proc)
        self.assertIn("Если Члены.Количество() < 2 Тогда", proc)
        self.assertIn('"Отклонения: " + Код + " (" + ЧислоЧленов + ")"', proc)
        # группа не вкладывается в уже сгруппированного родителя
        self.assertIn("УжеСгруппированныеРодители.Получить(", proc)


if __name__ == "__main__":
    unittest.main()