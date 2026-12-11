"""Static contract checks for the triage path (iteration 2).

Закрепляет в раннере контракт триаж-функции, без которого путь от измеренного
отклонения к доступной проверке не проверяем:

1. СформироватьТриажПоОтклонению — экспортируемая серверная функция, принимающая
   измеренное значение, бюджет пробы, код пробы и статус строки регистра.
2. Штатные, ошибочные и отсутствующие данные получают РАЗНЫЕ действия; отклонение
   даёт полный структурированный результат.
3. Гипотеза формулируется об измеренном участке ЦЕЛИКОМ (диagnosis о конкретном
   компоненте исключается, пока измерена задержка всего участка).
4. Первая итерация использует 059/060 (эффект пакетирования) и 038 (FILE_FLUSH_ACK)
   только с корректной привязкой к хранилищу; между прогонами меняется один фактор.
5. Переиспользуются каталог (БенчмаркДиагностикиBSL.ПолучитьКаталог) и реальные
   точки запуска (БенчмаркДиагностикиBSL.ВыполнитьПоКоду) — форма остаётся владельцем.
6. Есть опровергающее наблюдение, критерий повторного замера и интерпретация исходов.

Уровень проверки: контракт исходников (статика). Живое поведение триаж-подсказки
проверяется в форме владельцем задачи; раннер отдаёт структурированный результат.
"""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
RUNNER_PATH = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"
)


class TriageContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = RUNNER_PATH.read_text(encoding="utf-8")

    def _function_body(self, name: str) -> str:
        match = re.search(
            r"Функция " + re.escape(name) + r"\(.*?\n(.*?)КонецФункции",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(match, f"{name} must exist")
        return match.group(1)

    def test_triage_function_is_exported_with_required_parameters(self) -> None:
        signature = re.search(
            r"Функция СформироватьТриажПоОтклонению\((.*?)\)\s*Экспорт",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(signature, "triage function must be exported")
        params = signature.group(1)
        for expected in ("ЗначениеМетрики", "ЦелевоеЗначение", "КодПробы", "СтатусПробы"):
            self.assertIn(expected, params, f"triage must accept {expected}")

    def test_normal_error_missing_data_get_different_actions(self) -> None:
        body = self._function_body("СформироватьТриажПоОтклонению")
        self.assertIn('СостояниеДанных = "Штатные"', body)
        self.assertIn('СостояниеДанных = "Ошибочные"', body)
        self.assertIn('СостояниеДанных = "Отсутствующие"', body)
        self.assertIn('СостояниеДанных = "Отклонение"', body)
        # Разные действия для каждого состояния.
        self.assertIn("Зафиксируйте замер как эталон стенда", body)
        self.assertIn("не делайте выводов из чисел этого замера", body)
        self.assertIn("не подставляйте числа", body)

    def test_hypothesis_is_about_whole_segment_not_component(self) -> None:
        body = self._function_body("СформироватьТриажПоОтклонению")
        # Гипотеза об участке ЦЕЛИКОМ; диагноз о компоненте исключается.
        self.assertIn("ЦЕЛИКОМ", body)
        self.assertIn("Результат.ДиагностикаПоКомпонентуИсключена = Истина", body)
        self.assertIn("конкретный компонент внутри участка по этому замеру не диагностируется", body)

    def test_first_iteration_uses_tx_pair_and_038_with_storage_binding(self) -> None:
        self.assertIn(
            'Возврат "TX_SINGLE_COMMIT;TX_BATCH_COMMIT"',
            self._function_body("КодДоступнойПроверкиДляУчастка"),
        )
        self.assertIn(
            'Возврат "FILE_FLUSH_ACK"',
            self._function_body("КодДоступнойПроверкиДляУчастка"),
        )
        condition = self._function_body("УсловиеПроведенияПроверки")
        self.assertIn("targetPath", condition)
        self.assertIn("корректной привязке к хранилищу", condition)
        self.assertIn("один фактор за раз", condition)

    def test_reuses_catalog_and_real_launch_point(self) -> None:
        body = self._function_body("СформироватьТриажПоОтклонению")
        self.assertIn(
            "БенчмаркДиагностикиBSL.ПолучитьКаталог()",
            body,
            "triage must reuse the probe catalog",
        )
        self.assertIn(
            "БенчмаркДиагностикиBSL.КлассифицироватьКод(",
            body,
            "triage must reuse the classifier",
        )
        # Реальная точка запуска 059/060 используется формой/раннером.
        self.assertIn(
            "БенчмаркДиагностикиBSL.ВыполнитьПоКоду",
            self.runner,
            "triage must reference the real launch point",
        )

    def test_refutation_and_remeasure_criteria_present(self) -> None:
        refutation = self._function_body("ОпровергающееНаблюдение")
        self.assertIn("опровергается", refutation)
        body = self._function_body("СформироватьТриажПоОтклонению")
        self.assertIn("ОпровергающееНаблюдение", body)
        self.assertIn("КритерийПовторногоЗамера", body)
        self.assertIn("одного фактора", body)

    def test_interpretation_of_outcomes_present(self) -> None:
        interpretation = self._function_body("ИнтерпретацияИсходовПроверки")
        self.assertIn("эффект пакетирования подтверждён", interpretation)
        self.assertIn("не является причиной", interpretation)

    def test_tx_pair_text_states_timer_resolution_caveat(self) -> None:
        # Часы BSL дают 1 мс; тексты триажа не должны выдавать «сопоставимые
        # задержки» за опровержение без учёта разрешения таймера: sub-ms эффект
        # этой парой не различим, иначе опровержение может быть ложным.
        refutation = self._function_body("ОпровергающееНаблюдение")
        self.assertIn("1 мс", refutation)
        self.assertIn("ДлительностьМс > 0", refutation)
        self.assertIn("ниже разрешения измерения", refutation)
        interpretation = self._function_body("ИнтерпретацияИсходовПроверки")
        self.assertIn("раннер численного сопоставления 059/060 не делает", interpretation)
        self.assertIn("1 мс", interpretation)

    def test_038_condition_states_enforcement_limits(self) -> None:
        # Условие 038 раньше утверждало привязку targetPath к пути хранилища ИБ
        # как факт раннера, хотя runtime-проверки нет: BSL-диагностика пишет во
        # временный файл, нативный MeasureStorageProbe раннером не вызывается.
        condition = self._function_body("УсловиеПроведенияПроверки")
        self.assertIn("в раннере не проверяется", condition)
        self.assertIn("временный файл на хосте сервера 1С", condition)
        self.assertIn("не fsync", condition)
        self.assertIn("storage-пробы не вызывает", condition)

    def test_over_budget_sets_excess_percent(self) -> None:
        body = self._function_body("СформироватьТриажПоОтклонению")
        self.assertIn("ПревышениеПроцентов", body)
        self.assertIn("ЗначениеМетрики / ЦелевоеЗначение - 1", body)


if __name__ == "__main__":
    unittest.main()