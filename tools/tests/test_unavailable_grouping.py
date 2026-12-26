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
               "edt/benchmark/src/CommonModules/БенчмаркФормаМаршрутСервер/Module.bsl")


def _callable_body(module: str, kind: str, name: str) -> str:
    end_kw = "КонецФункции" if kind == "Функция" else "КонецПроцедуры"
    pattern = rf"(?is){kind}\s+{re.escape(name)}\s*\(.*?\n{end_kw}"
    match = re.search(pattern, module)
    assert match is not None, f"не найден блок {kind} {name}"
    return match.group(0)


class UnavailableGrouping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.route = ROUTE_MODULE.read_text(encoding="utf-8-sig")
        cls.form = FORM_MODULE.read_text(encoding="utf-8-sig")
        cls.build_route = _callable_body(cls.route, "Функция", "СформироватьМаршрут")
        cls.details_fn = _callable_body(cls.route, "Функция", "ДеталиНедоступности")
        cls.collapse_rest = _callable_body(cls.route, "Процедура", "СхлопнутьОставшиесяНедоступные")
        cls.collapse_dev = _callable_body(cls.route, "Процедура", "СхлопнутьОднообразныеОтклонения")
        cls.visible_graph = _callable_body(cls.form, "Функция", "ПостроитьГрафВидимогоМаршрута")

    def test_duplicates_collected_by_parent_and_title(self):
        self.assertRegex(
            self.build_route,
            r'СостояниеУзла\s*=\s*"Недоступно"\s+Тогда',
        )
        self.assertRegex(
            self.build_route,
            r'ИдентификаторРодителя\s*\+\s*"\|"\s*\+\s*[\w.]+\.Заголовок',
        )
        self.assertIn('Новый Структура("Узел, Ветка",', self.build_route)

    def test_group_of_two_or_more_gets_counted_parent(self):
        self.assertRegex(self.build_route, r"\.Количество\(\)\s*<\s*2\s+Тогда")
        self.assertRegex(
            self.build_route,
            r'"Проверки недоступны: "\s*\+\s*\w+\s*\+\s*" \("\s*\+\s*[\w.]+\.Количество\(\)\s*\+\s*"\)"',
        )
        self.assertRegex(self.build_route, r'\.СостояниеУзла\s*=\s*"Недоступно";')

    def test_children_reparented_and_distinguished(self):
        self.assertRegex(self.build_route, r"\.ИдентификаторРодителя\s*=\s*\w+;")
        self.assertIn("ДеталиНедоступности(", self.build_route)
        self.assertRegex(self.build_route, r'\.Заголовок\s*\+\s*" — "\s*\+')

    def test_details_use_only_real_branch_parameters(self):
        # приоритет: операция, затем участок, затем интервал прогона, фолбэк — номер.
        order = [
            self.details_fn.index(x)
            for x in (
                'ТекстПоля(ВеткаПлана, "Операция")',
                'ТекстПоля(ВеткаПлана, "ИзмеренныйУчасток")',
                'ТекстПоля(ВеткаПлана, "ИнтервалНачалоUtc")',
            )
        ]
        self.assertEqual(order, sorted(order))
        self.assertIn('"измерение №" + Строка(', self.details_fn)
        # сырые служебные токены ветки (RUN_) в подписи не должны появляться.
        self.assertNotIn("RUN_", self.details_fn)

    def test_single_member_group_left_untouched(self):
        guard = re.search(
            r"\.Количество\(\)\s*<\s*2\s+Тогда(.*?)НовыйУзел\(",
            self.build_route,
            re.DOTALL,
        )
        self.assertIsNotNone(guard)
        self.assertIn("Продолжить;", guard.group(1))

    def test_aggregation_runs_before_merge_and_hierarchy_fill(self):
        group_title_at = self.build_route.index('"Проверки недоступны: "')
        collapse_at = self.build_route.index("СхлопнутьОставшиесяНедоступные(")
        merge_at = self.build_route.index("ПометитьСлияния(")
        fill_at = self.build_route.index("ЗаполнитьИерархиюИПричины(")
        self.assertLess(group_title_at, collapse_at)
        self.assertLess(collapse_at, merge_at)
        self.assertLess(merge_at, fill_at)

    def test_group_reasons_from_branch_cause_unique(self):
        self.assertRegex(self.build_route, r'ТекстПоля\([\w.]+,\s*"Причина"\)')
        self.assertRegex(self.build_route, r"\.Ограничения\.Найти\(\w+\)\s*=\s*Неопределено")
        self.assertRegex(self.build_route, r"\.Ограничения\.Добавить\(\w+\);")

    def test_form_collapse_key_uses_first_reason_text(self):
        # Форма сворачивает соседей только при непустом ключе причины;
        # после маршрутной агрегации группа — один прямой ребёнок с Ограничениями.
        reason_ref = re.search(r"\.ПричинаНедоступностиПерваяТекстом\b", self.visible_graph)
        self.assertIsNotNone(reason_ref)
        guard = re.search(r"ПустаяСтрока\(\w+\)\s+Тогда", self.visible_graph[reason_ref.start():])
        self.assertIsNotNone(guard)

    def test_form_group_card_shows_problem_descendants(self):
        self.assertIn("МаршрутСобратьПроблемныеПотомки(", self.visible_graph)
        self.assertIn('"Проблемные дочерние операции: "', self.visible_graph)

    def test_form_card_folds_identical_problem_strings_with_counter(self):
        collect_at = self.visible_graph.index("МаршрутСобратьПроблемныеПотомки(")
        summary_at = self.visible_graph.index('"Проблемные дочерние операции: "')
        card = self.visible_graph[collect_at:summary_at]
        self.assertIn("Новый Соответствие", card)
        self.assertIn('" — "', card)
        self.assertIn('" раз"', card)

    def test_uniform_deviations_collapsed_after_unavailable_aggregation(self):
        unavailable_at = self.build_route.index("СхлопнутьОставшиесяНедоступные(")
        deviation_at = self.build_route.index("СхлопнутьОднообразныеОтклонения(")
        merge_at = self.build_route.index("ПометитьСлияния(")
        self.assertLess(unavailable_at, deviation_at)
        self.assertLess(deviation_at, merge_at)

    def test_deviation_grouping_key_and_counter(self):
        self.assertRegex(self.collapse_dev, r'СостояниеУзла\s*<>\s*"Отклонение"\s+Тогда')
        self.assertRegex(self.collapse_dev, r'НРег\([\w.]+\.ИдентификаторРодителя\)\s*\+\s*"\|"')
        self.assertRegex(self.collapse_dev, r"\.Количество\(\)\s*<\s*2\s+Тогда")
        self.assertRegex(
            self.collapse_dev,
            r'"Отклонения: "\s*\+\s*\w+\s*\+\s*" \("\s*\+\s*\w+\s*\+\s*"\)"',
        )
        # группа не вкладывается в уже сгруппированного родителя
        self.assertIn('"Проверки недоступны:"', self.collapse_dev)
        self.assertIn('"Отклонения: "', self.collapse_dev)


if __name__ == "__main__":
    unittest.main()
