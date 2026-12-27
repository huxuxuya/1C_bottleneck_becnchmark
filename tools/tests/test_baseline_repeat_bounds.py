"""Contract tests for issue #206 (linked to #202): baseline source, repeatability,
user-impact boundary, and component status summary on «Общие замеры».

Checks source contracts and visual-system tokens without asserting line counts.
"""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
ROUTE_SERVER = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаМаршрутСервер/Module.bsl"
)
PRESENTATION = (
    ROOT
    / "edt/benchmark/src/CommonModules/БенчмаркФормаПредставлениеКлиентСервер/Module.bsl"
)

BASELINE_LABELS = (
    "порог методики",
    "эталон стенда",
    "бюджет измерения",
)
REPEATABILITY_SINGLE = "1 замер · разброс не оценивался"
IMPACT_BOUNDARY = "Влияние на операции пользователей этим замером не оценивается"


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _callable_body(module: str, kind: str, name: str) -> str:
    end_kw = "КонецФункции" if kind == "Функция" else "КонецПроцедуры"
    pattern = rf"(?is){kind}\s+{re.escape(name)}\s*\(.*?\n{end_kw}"
    match = re.search(pattern, module)
    assert match is not None, f"не найден блок {kind} {name}"
    return match.group(0)


class BaselineRepeatBoundsContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.route_server = _source(ROUTE_SERVER)
        cls.presentation = _source(PRESENTATION)

    def test_bsl_files_preserve_utf8_bom(self):
        for path in (ROUTE_SERVER, PRESENTATION):
            raw = path.read_bytes()
            self.assertTrue(
                raw.startswith(b"\xef\xbb\xbf"),
                f"отсутствует UTF-8 BOM в {path.relative_to(ROOT)}",
            )

    def test_route_server_baseline_source_labels(self):
        self.assertNotIn(
            "строка результатов этого прогона",
            self.route_server,
            "осталась расплывчатая подпись «строка результатов этого прогона»",
        )
        resolver = _callable_body(
            self.route_server, "Функция", "ОпределитьПодписьИсточникаОриентира"
        )
        for label in BASELINE_LABELS:
            self.assertIn(f'Возврат "{label}"', resolver)

        metrics = _callable_body(
            self.route_server, "Функция", "СобратьМетрикиУзлаМаршрута"
        )
        self.assertIn("ОпределитьПодписьИсточникаОриентира", metrics)
        self.assertIn('Метрики.Вставить("ИсточникОриентираТекстом"', metrics)
        self.assertIn("ПодписьИсточникаЦели", metrics)

        node_data = _callable_body(
            self.route_server, "Функция", "ПостроитьДанныеУзлаМаршрута"
        )
        self.assertIn('Данные.Вставить("ИсточникОриентираТекстом"', node_data)

    def test_route_server_group_status_summary(self):
        counter = _callable_body(
            self.route_server, "Процедура", "МаршрутПодсчитатьСтатусыПотомков"
        )
        self.assertIn('"ВБюджете"', counter)
        self.assertIn('"Отклонение"', counter)
        self.assertIn('"Вне профиля"', counter)
        self.assertIn('"Только клиент-сервер"', counter)
        self.assertIn('"Недоступно из 1С"', counter)

        summary_fn = _callable_body(
            self.route_server, "Функция", "СформироватьКороткийИтогСтатусовГруппы"
        )
        for token in (
            "в пределах цели:",
            "отклонений:",
            "вне профиля:",
            "ошибок/недоступно:",
        ):
            self.assertIn(token, summary_fn)

        graph = _callable_body(
            self.route_server, "Функция", "ПостроитьГрафВидимогоМаршрута"
        )
        self.assertIn("МаршрутПодсчитатьСтатусыПотомков", graph)
        self.assertIn("СформироватьКороткийИтогСтатусовГруппы", graph)
        self.assertIn("ДанныеГруппыСводки.СводкаТекстом", graph)

    def test_presentation_baseline_source_next_to_target(self):
        helper = _callable_body(
            self.presentation, "Функция", "ИсточникОриентираИзСтрокиУзла"
        )
        for label in BASELINE_LABELS:
            self.assertIn(label, helper)

        fill_numbers = _callable_body(
            self.presentation, "Процедура", "ЗаполнитьЧислаПанелиУзла"
        )
        self.assertIn("ИсточникОриентираИзСтрокиУзла", fill_numbers)
        self.assertIn('"ПолеМаршрутПодписьОриентира"', fill_numbers)
        self.assertIn('"Ориентир · " + ИсточникОриентира', fill_numbers)

    def test_presentation_repeatability_line(self):
        repeat_fn = _callable_body(
            self.presentation, "Функция", "ТекстПовторяемостиУзла"
        )
        self.assertIn(REPEATABILITY_SINGLE, repeat_fn)
        self.assertIn("КоличествоПовторов", repeat_fn)
        self.assertIn("СклонениеЧислаРус", repeat_fn)

        fill_numbers = _callable_body(
            self.presentation, "Процедура", "ЗаполнитьЧислаПанелиУзла"
        )
        self.assertIn("ТекстПовторяемостиУзла", fill_numbers)
        self.assertIn('"ПолеМаршрутВремяИзмерения"', fill_numbers)

    def test_presentation_user_impact_boundary_for_deviations(self):
        deviation_fn = _callable_body(
            self.presentation, "Функция", "ЭтоОтклонениеУзла"
        )
        self.assertIn('"Отклонение"', deviation_fn)
        self.assertIn('"медленнее"', deviation_fn)

        action_fn = _callable_body(
            self.presentation, "Функция", "СформироватьВопросИДействиеУзла"
        )
        self.assertIn("ЭтоОтклонениеУзла", action_fn)
        self.assertIn(IMPACT_BOUNDARY, action_fn)
        self.assertIn("РемаркаЧасти.Добавить(ГраницаВлияния)", action_fn)

    def test_presentation_visual_system_styling(self):
        styling = _callable_body(
            self.presentation, "Процедура", "ЗаполнитьОформлениеПанелиУзла"
        )
        self.assertIn("Новый Цвет(107, 114, 128)", styling)
        for element_name in (
            "ПолеМаршрутПодписьОриентира",
            "ПолеМаршрутВремяИзмерения",
            "ПолеМаршрутСводкаГруппы",
            "ПолеМаршрутКонтекстнаяРемарка",
        ):
            self.assertRegex(
                styling,
                rf'"{element_name}",\s*\n?\s*Цвет(?:Подписи|Вторичный),\s*9,\s*Ложь',
                f"{element_name} должен оставаться 9 pt Regular #6B7280",
            )


if __name__ == "__main__":
    unittest.main()
