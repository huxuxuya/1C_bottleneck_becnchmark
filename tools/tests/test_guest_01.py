"""Статические проверки задачи 01: паспорт доступных измерений (BSL/артефакты).

Проверяется только реальный текст модуля БенчмаркВозможностиСреды, его
метаданные и регистрация YAxUnit (контракт guest/1): чистые экспорты,
отсутствие запуска проб и подключения Native, раздельная доступность
клиента / сервера / Native API, запрет фоновых заданий как неблокирующий
для одиночного плана, неизвестное размещение СУБД и владелец паспорта
(СнимокОкружения документа).

Зеркальные Python-модели логики и фикстурные прогоны удалены: они проверяли
собственную копию логики, а не BSL, и не могли поймать расхождение с кодом 1С.

Это НЕ живой запуск 1С: BSL не компилируется этим тестом.
"""

from pathlib import Path
import json
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
MODULE_DIR = ROOT / "edt/benchmark/src/CommonModules/БенчмаркВозможностиСреды"
MODULE = MODULE_DIR / "Module.bsl"
TEST_MODULE_DIR = (
    ROOT / "edt/BenchmarkTests/src/CommonModules/Тест_Гость01_ПаспортСреды"
)


class Guest01StaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = MODULE.read_text(encoding="utf-8")

    def test_module_is_registered_once_server_external_connection(self) -> None:
        mdo = ET.parse(MODULE_DIR / "БенчмаркВозможностиСреды.mdo").getroot()
        self.assertEqual(mdo.findtext("name"), "БенчмаркВозможностиСреды")
        self.assertEqual(mdo.findtext("server"), "true")
        self.assertEqual(mdo.findtext("externalConnection"), "true")

    def test_contract_versions_and_exported_pure_functions(self) -> None:
        self.assertIn('Возврат "guest/1"', self.source)  # ВерсияКонтракта() сохранена
        self.assertIn('Возврат "guest-passport/1"', self.source)
        for name in (
            "Функция ВерсияКонтракта() Экспорт",
            "Функция ВерсияПаспорта() Экспорт",
            "Функция ПостроитьПаспортСреды(Знач Вход) Экспорт",
            "Функция ПолучитьПаспортСреды(Знач Вход = Неопределено) Экспорт",
            "Функция СведенияОДоступности(",
            "Функция ПолучитьПланОдиночногоРежима(",
            "Функция РазобратьСнимокОкружения(Знач Снимок) Экспорт",
        ):
            self.assertIn(name, self.source)

    def test_module_does_not_launch_probes_or_connect_native(self) -> None:
        # Чистая функция паспорта: без запуска проб, компонентов и запросов.
        for forbidden in (
            "ПодключитьВнешнююКомпоненту(",
            "Новый Запрос",
            "ВыполнитьПоКоду(",
            "ВыполнитьПакет(",
        ):
            self.assertNotIn(forbidden, self.source, forbidden)

    def test_client_presence_never_implies_server_or_native(self) -> None:
        for marker in (
            "наличие клиента",
            "Native API на клиенте не проверена входом; наличие клиента её не доказывает",
            "Native API на сервере не проверена входом; наличие клиента серверную Native API не доказывает",
            "контексты разделены",
        ):
            self.assertIn(marker, self.source)

    def test_owner_mapping_and_file_trap_are_documented_in_module(self) -> None:
        for marker in (
            "ВЛАДЕЛЕЦ ПАСПОРТА",
            "СнимокОкружения документа ПрогонИспытаний",
            "ЧтоБерётсяИзСнимка",
            "ЧтоИгнорируется",
            "РасхожденияПаспортов",
            "та же машина",
            "отдельного rphost нет",
            "НЕ журнал СУБД",
        ):
            self.assertIn(marker, self.source)

    def test_unknown_dbms_never_guessed_in_module(self) -> None:
        self.assertIn('Возврат "неизвестно"', self.source)
        self.assertIn("Из режима ИБ размещение НЕ выводится", self.source)
        self.assertIn("не предполагается совпадающим", self.source)

    def test_background_forbidden_does_not_block_single_plan_in_module(self) -> None:
        self.assertIn('"БлокируетОдиночныйПрогон", Ложь', self.source)
        self.assertIn("Запрет фоновых заданий одиночный прогон не блокирует", self.source)

    def test_d1_native_status_rule_before_general_branch(self) -> None:
        self.assertIn('СтрНайти(ВРег(СтатусКаталога), "NATIVE") > 0', self.source)
        self.assertIn('"RPHOST_SKEW"', self.source)
        # Правило стоит до общей серверной ветки (шаг 5) и до клиентской.
        self.assertLess(self.source.index('"NATIVE"'),
                        self.source.index("// 5. Серверные и сервер↔СУБД"))

    def test_d2_restriction_unavailable_in_bsl_uses_user_fact(self) -> None:
        self.assertIn('СтрНайти(ВРег(Ограничение), "НЕДОСТУПНО В BSL") > 0', self.source)
        self.assertIn("ЕстьОтдельныйПользовательОграниченногоЧтения", self.source)
        self.assertIn("входной факт отдельного ", self.source)
        self.assertIn("пользователя не предъявлен", self.source)

    def test_d3_native_summary_requires_both_unavailable(self) -> None:
        self.assertIn('СостояниеСводно = "Недоступно во всех проверенных контекстах"',
                      self.source)
        block = self.source[
            self.source.index("Непроверенное != недоступно (D3)"):
            self.source.index('NativeСводно.Вставить("Доступно"')]
        self.assertIn('ДоступностьNativeКлиент.Состояние = "Недоступно"', block)
        self.assertIn('ДоступностьNativeСервер.Состояние = "Недоступно"', block)
        self.assertIn('СостояниеСводно = "Не определено"', block)

    def test_d4_plan_computed_from_checks_and_mode(self) -> None:
        self.assertIn("ЧислоДоступныхПроверок", self.source)
        self.assertIn('План.Вставить("Состояние", "Недоступно")', self.source)
        self.assertIn("Ни одна проверка каталога не доступна", self.source)
        self.assertIn("Каталог проверок не предъявлен или пуст", self.source)
        self.assertNotIn('Новый Структура("Доступно,Причина", Истина,', self.source)

    def test_d5_explicit_input_is_supported_live_path(self) -> None:
        self.assertIn("Функция ПолучитьПаспортСредыПоВходу(Знач Вход) Экспорт", self.source)
        self.assertIn("ЖИВОЙ ВХОД (выбор (а) по ревью D5)", self.source)
        self.assertIn("детектора", self.source)
        self.assertIn("запрета фоновых заданий в коде НЕТ", self.source)
        self.assertIn("Это НЕ готовый продовый паспорт", self.source)
        # Симметричный fallback снимка: режим и СУБД из снимка, если вход пуст.
        self.assertIn("БенчмаркЯдро.НормализоватьРежимИБ(Снимок.db_mode)", self.source)
        self.assertIn("Не ЭтоНеизвестнаяСУБД(Снимок.dbms)", self.source)

    def test_normalize_mode_delegates_to_core_no_local_copy(self) -> None:
        # Simplify-миграция: канон НормализоватьРежимИБ живёт в БенчмаркЯдро;
        # локальной копии/определения в 01 быть не должно, все вызовы —
        # квалифицированные. ОпределитьРежимИБ в Ядре этим не переписывается:
        # живой путь 01 по-прежнему зовёт её напрямую.
        self.assertNotIn("Функция НормализоватьРежимИБ", self.source)
        self.assertIn("БенчмаркЯдро.НормализоватьРежимИБ(", self.source)
        self.assertEqual(
            re.findall(r"(?<![\w.])НормализоватьРежимИБ\s*\(", self.source), [])
        self.assertIn("БенчмаркЯдро.ОпределитьРежимИБ()", self.source)

    def test_d6_negation_cut_before_same_node_branch(self) -> None:
        self.assertLess(self.source.index('"НЕ ТОТ ЖЕ"'),
                        self.source.index('СтрНайти(Текст, "ТОТ ЖЕ") > 0'))

    def test_d7_dead_prefix_fixed_and_replacement_cleared(self) -> None:
        self.assertIn('Лев(КодВерх, 11) = "CPU_NATIVE_"', self.source)
        self.assertNotIn('Лев(КодВерх, 11) = "CPU_NATIVE"', self.source)
        self.assertIn('Результат.Вставить("Замена", "")', self.source)
        self.assertIn("Проверка.Замена = \"\";", self.source)

    def test_yaxunit_module_registered(self) -> None:
        # Фактическое состояние после волны 13-2: модуль зарегистрирован
        # интегратором в Configuration.mdo BenchmarkTests и в tools/yaxunit.json.
        # Отсутствие регистрации обязано ронять тест, а не пропускаться.
        module = TEST_MODULE_DIR / "Module.bsl"
        mdo = TEST_MODULE_DIR / "Тест_Гость01_ПаспортСреды.mdo"
        self.assertTrue(module.exists(), "YAxUnit-модуль 01 должен существовать")
        self.assertTrue(mdo.exists(), "YAxUnit .mdo 01 должен существовать")
        self.assertIn("ПостроитьПаспортСреды", module.read_text(encoding="utf-8"))
        tests_config = ROOT / "edt/BenchmarkTests/src/Configuration/Configuration.mdo"
        registered = [e.text for e in ET.parse(tests_config).getroot() if e.text]
        self.assertIn(
            "CommonModule.Тест_Гость01_ПаспортСреды", registered,
            "модуль обязан быть зарегистрирован в Configuration.mdo",
        )
        yaxunit_config = json.loads(
            (ROOT / "tools/yaxunit.json").read_text(encoding="utf-8"))
        selected = yaxunit_config["filter"]["modules"]
        self.assertIn(
            "Тест_Гость01_ПаспортСреды", selected,
            "модуль обязан присутствовать в filter.modules yaxunit.json",
        )


if __name__ == "__main__":
    unittest.main()
