"""Static contract checks for the TX-pair methodology fix (iteration 2).

Закрепляет в раннере и регистрации тестов два свойства, без которых причинный
вывод по паре TX_SPLIT_COMMIT/TX_BATCH_COMMIT уязвим:

1. Чередование порядка независимых повторов (защита от конфаундинга
   позиционного прогрева в одном процессе).
2. Медиана N замеров как основная метрика и сохранение сырых значений
   и разброса мин-макс в Детали (защита от единичного замера при
   разрешении таймера 1 мс).

Также фиксирует контракт обратной совместимости: ВыполнитьПолныйПрогон
принимает необязательный НамеренноеИзменение последним параметром и
форвардит его в БенчмаркХранилищеПрогонов.СоздатьПрогон.

Уровень проверки: контракт исходников (статика). Живое поведение
(реальные замеры, разрешение таймера) проверяется YAxUnit-тестами
Тест_Раннер_TXПараПовторыИМедиана и Тест_Раннер_ПолныйПрогонСЗаписьюВРегистр.
"""

from pathlib import Path
import json
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
RUNNER_PATH = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"
)
STORE_PATH = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"
)
TEST_CONFIG_PATH = ROOT / "edt/BenchmarkTests/src/Configuration/Configuration.mdo"
TEST_MODULE_PATH = (
    ROOT
    / "edt/BenchmarkTests/src/CommonModules/Тест_Раннер_TXПараПовторыИМедиана/Module.bsl"
)
TEST_MODULE_MDO_PATH = (
    ROOT
    / "edt/BenchmarkTests/src/CommonModules/Тест_Раннер_TXПараПовторыИМедиана/Тест_Раннер_TXПараПовторыИМедиана.mdo"
)
LIVE_RUN_TEST_PATH = (
    ROOT
    / "edt/BenchmarkTests/src/CommonModules/Тест_Раннер_ПолныйПрогонСЗаписьюВРегистр/Module.bsl"
)
YAXUNIT_CONFIG_PATH = ROOT / "tools/yaxunit.json"
BUILD_SCRIPT_PATH = ROOT / "tools/scripts/build-and-test.sh"

NEW_TEST_MODULE = "Тест_Раннер_TXПараПовторыИМедиана"


class RunnerTxPairContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = RUNNER_PATH.read_text(encoding="utf-8")

    def test_full_run_accepts_intentional_change_last_and_forwards_it(self) -> None:
        signature = re.search(
            r"Функция ВыполнитьПолныйПрогон\((.*?)\) Экспорт",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(signature, "ВыполнитьПолныйПрогон must exist")
        parameters = signature.group(1)
        self.assertIn('Знач НамеренноеИзменение = ""', parameters)
        self.assertTrue(
            parameters.rstrip().endswith('Знач НамеренноеИзменение = ""'),
            "НамеренноеИзменение must be the last parameter for backward compatibility",
        )
        self.assertRegex(
            self.runner,
            r"СоздатьПрогон\(\s*ИдентификаторПрогона, Масштаб, ТипКлиента,\s*"
            r'"baseline",\s*Неопределено, НамеренноеИзменение\)',
            "the runner must preserve baseline profile and pass the change in the final position",
        )
        self.assertNotIn("НамеренноеИзменение = НамеренноеИзменение)", self.runner)
        store = STORE_PATH.read_text(encoding="utf-8")
        self.assertIsNotNone(
            re.search(
                r'Функция СоздатьПрогон\(.*?Знач НамеренноеИзменение = ""\) Экспорт',
                store,
                re.DOTALL,
            ),
            "storage contract: СоздатьПрогон must accept НамеренноеИзменение last",
        )

    def test_tx_pair_runs_three_independent_alternating_repeats(self) -> None:
        self.assertIn("КоличествоПовторовTXПары = 3", self.runner)
        self.assertRegex(
            self.runner,
            r"Для НомерПовтора = 1 По КоличествоПовторовTXПары Цикл",
            "the TX pair must run in an explicit repeat loop",
        )
        self.assertIn("ПервыйВПовтореTXПары(НомерПовтора)", self.runner)
        alternation = re.search(
            r"Функция ПервыйВПовтореTXПары\(Знач НомерПовтора\) Экспорт(.*?)КонецФункции",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(alternation, "ПервыйВПовтореTXПары must be exported")
        self.assertIn("НомерПовтора % 2 = 1", alternation.group(1))
        self.assertIn('"TX_SPLIT_COMMIT"', alternation.group(1))
        self.assertIn('"TX_BATCH_COMMIT"', alternation.group(1))
        # Each repeat calls the probe helper once per variant; the order of the
        # two calls inside a repeat must branch on the alternation function.
        self.assertRegex(
            self.runner,
            r"Если ПервыйВПовтореTXПары\(НомерПовтора\) = \"TX_SPLIT_COMMIT\" Тогда",
        )
        self.assertEqual(
            self.runner.count("ВыполнитьЗамерTXПары("),
            4 + 1,  # 4 вызова в ветках чередования + 1 определение процедуры
            "exactly one call site per variant per order branch",
        )

    def test_median_is_primary_metric_and_spread_is_preserved(self) -> None:
        self.assertRegex(
            self.runner,
            r"Функция МедианаИзмерений\(Знач Значения\) Экспорт",
            "МедианаИзмерений must be exported for regression tests",
        )
        self.assertIsNotNone(
            re.search(
                r"Функция СводкаПовторовTX\(.*?Знач ПлановоеКоличествоПовторов.*?\) Экспорт",
                self.runner,
                re.DOTALL,
            ),
            "СводкаПовторовTX must be exported with the planned repeat count",
        )
        self.assertIn("ЗначениеМетрики = МедианаИзмерений(ПоложительныеЗамеры);", self.runner)
        self.assertIn("tx_repeat_data=", self.runner)
        self.assertIn("range_min_ms=", self.runner)
        self.assertIn("timer_resolution_ms=1", self.runner)
        self.assertIn("Замер.ДлительностьМс > 1", self.runner)
        self.assertIn('"Недостаточно повторов"', self.runner)
        # Одиночные прямые вызовы пробы из раннера заменены аккумулятором повторов.
        self.assertNotIn("РезРаздельно", self.runner)
        self.assertNotIn("РезПакет", self.runner)

    def test_median_sort_is_deterministic_insertion_on_sorted_copy(self) -> None:
        # Регрессия на подтверждённый дефект сортировки: старый вариант собирал
        # порядок вставки по префиксу от исходного массива и на перестановках
        # ([2,3,1]) давал неверную медиану. Закрепляем детерминированный
        # алгоритм: копирование в отдельный массив, сортировка вставками
        # по префиксу только внутри копии, вставка на найденную позицию.
        body = re.search(
            r"Функция МедианаИзмерений\(Знач Значения\) Экспорт(.*?)КонецФункции",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(body, "МедианаИзмерений must exist")
        source = body.group(1)
        self.assertIn(
            "Отсортированные.Добавить(Значение)",
            source,
            "input must be copied into a separate array before sorting",
        )
        self.assertIn("Для Внешний = 1 По Значения.Количество() - 1 Цикл", source)
        self.assertIn("Вставляемое = Отсортированные[Внешний];", source)
        self.assertIn("Отсортированные.Удалить(Внешний);", source)
        self.assertIn("Отсортированные.Вставить(ПозицияВставки, Вставляемое);", source)
        self.assertIn(
            "Пока ПозицияВставки > 0 И Отсортированные[ПозицияВставки - 1] > Вставляемое Цикл",
            source,
            "the prefix scan must compare strictly against the sorted copy",
        )
        # Дефектный паттерн: сравнение вставки по исходному массиву Значения.
        self.assertNotIn("Значения[ПозицияВставки - 1]", source)

    def test_address_pair_returns_its_own_run_not_latest_parallel_run(self) -> None:
        # A concurrent check for the same source/probe may start later and still
        # be incomplete when this call returns. The live response must therefore
        # read the diagnostic run created by this invocation, while the public
        # source-based reader remains available for restoring the latest history.
        run = re.search(
            r"Функция ВыполнитьАдреснуюПаруФиксации\(.*?\nКонецФункции",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(run, "address-pair runner must exist")
        run_body = run.group(0)
        self.assertRegex(
            run_body,
            r"Возврат СформироватьРезультатАдреснойПарыФиксацииПоИдентификатору\(\s*"
            r"ИдентификаторИсходногоПрогона, Код, ИдентификаторДиагностическогоПрогона\);",
        )
        self.assertNotIn(
            "Возврат ПолучитьАдреснуюПаруФиксации(ИдентификаторИсходногоПрогона, Код);",
            run_body,
        )

        restore = re.search(
            r"Функция ПолучитьАдреснуюПаруФиксации\(.*?\nКонецФункции",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(restore, "source-based history reader must exist")
        self.assertIn("НайтиПоследнийIDАдреснойПарыФиксации(", restore.group(0))
        self.assertIn("СформироватьРезультатАдреснойПарыФиксацииПоИдентификатору(", restore.group(0))

        exact_reader = re.search(
            r"Функция СформироватьРезультатАдреснойПарыФиксацииПоИдентификатору\(.*?\nКонецФункции",
            self.runner,
            re.DOTALL,
        )
        self.assertIsNotNone(exact_reader, "exact-ID address-pair reader must exist")
        self.assertIn("ПолучитьРезультатыПрогона(ИдентификаторДиагностическогоПрогона)", exact_reader.group(0))
        self.assertNotIn("НайтиПоследнийIDАдреснойПарыФиксации(", exact_reader.group(0))

    def test_new_yaxunit_module_is_registered_and_counted(self) -> None:
        config = ET.parse(TEST_CONFIG_PATH).getroot()
        modules = {element.text for element in config if element.text}
        self.assertIn(f"CommonModule.{NEW_TEST_MODULE}", modules)

        mdo = ET.parse(TEST_MODULE_MDO_PATH).getroot()
        self.assertEqual(mdo.findtext("name"), NEW_TEST_MODULE)
        self.assertRegex(mdo.get("uuid") or "", r"^[0-9a-f-]{36}$")

        source = TEST_MODULE_PATH.read_text(encoding="utf-8")
        registered = re.findall(r"ДобавитьСерверныйТест\(\"([^\"]+)\"\)", source)
        self.assertEqual(len(registered), 11)
        for name in registered:
            self.assertIn(f"Процедура {name}() Экспорт", source)

        yaxunit = json.loads(YAXUNIT_CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertIn(NEW_TEST_MODULE, yaxunit["filter"]["modules"])

        script = BUILD_SCRIPT_PATH.read_text(encoding="utf-8")
        expected = sum(
            len(re.findall(
                r"Добавить(?:Серверный|Клиентский)Тест\(",
                (ROOT / "edt/BenchmarkTests/src/CommonModules" / module / "Module.bsl")
                .read_text(encoding="utf-8"),
            ))
            for module in yaxunit["filter"]["modules"]
        )
        self.assertEqual(expected, 216)
        self.assertIn(f'"${{MIN_YAXUNIT_TESTS:-{expected}}}"', script)

    def test_live_full_run_test_checks_tx_details(self) -> None:
        source = LIVE_RUN_TEST_PATH.read_text(encoding="utf-8")
        self.assertIn("TX_SPLIT_COMMIT,TX_BATCH_COMMIT", source)
        self.assertIn("planned_repeats=3", source)
        self.assertIn("range_min_ms=", source)
        self.assertIn("tx_repeat_data=", source)


if __name__ == "__main__":
    unittest.main()
