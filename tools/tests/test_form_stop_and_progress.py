"""Фаза 5: честный прогресс, кнопка «Стоп», фоновое задание.

Статический контрактный уровень (не живой 1С):
- в форме есть команда и кнопка «Стоп», они управляются из модуля;
- клиентский путь запуска прогона идёт через фоновое задание и
  обработчик ожидания (UI не блокируется), синхронный путь сохранён
  для YAxUnit (команда = Неопределено) и как фолбэк;
- раннер проверяет флаг остановки между пробными блоками и честно
  финализирует частичный прогон;
- «Стоп» пишет в отдельный регистр сведений (обход lock-конфликта
  с документом прогона), флаг сбрасывается перед стартом прогона;
- прогресс показывает «X из Y проб» и опирается на реальные записи
  регистра, а не на таймер.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FORM_PATH = (
    REPO / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
)
MODULE_PATH = (
    REPO / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
)
STORAGE_PATH = REPO / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"
RUNNER_PATH = REPO / "edt/benchmark/src/CommonModules/БенчмаркРаннер/Module.bsl"


class StopAndProgressContractTests(unittest.TestCase):
    def setUp(self):
        self.module = MODULE_PATH.read_text(encoding="utf-8")
        self.storage = STORAGE_PATH.read_text(encoding="utf-8")
        self.runner = RUNNER_PATH.read_text(encoding="utf-8")
        self.form_text = FORM_PATH.read_text(encoding="utf-8")

    def test_stop_command_and_button_exist(self):
        # Команда формы и кнопка объявлены и связаны handler'ом.
        self.assertRegex(
            self.form_text,
            r"<formCommands>\s*<name>ОстановитьПрогон</name>",
        )
        self.assertRegex(
            self.form_text,
            r"<commandName>Form\.Command\.ОстановитьПрогон</commandName>",
        )
        # Кнопка изначально недоступна: останавливать нечего до старта.
        self.assertRegex(
            self.form_text,
            r"<name>КнопкаОстановитьПрогон</name>\s*<id>\d+</id>\s*"
            r"<visible>true</visible>\s*<enabled>false</enabled>",
        )

    def test_stop_handler_writes_flag_and_disables_button(self):
        # «Стоп» пишет через хранилище (отдельный регистр сведений) и
        # гасит саму кнопку, чтобы не плодить повторные запросы.
        self.assertIn(
            "БенчмаркХранилищеПрогонов.ЗапроситьОстановПрогона(ИдентификаторПрогона);",
            self.module,
        )
        self.assertRegex(
            self.module,
            r"Элементы\.КнопкаОстановитьПрогон\.Доступность = Ложь;",
        )

    def test_storage_stop_flag_query_uses_valid_string_pattern(self):
        # Регрессия фазы 5f: паттерн `"|	...` (закрывающая кавычка в начале
        # строки продолжения) ломает компиляцию — «Пропущен символ '"'».
        # Текст запроса — один литерал, continuations идут как `|...` внутри
        # строки (как в остальных запросах модуля).
        bad_lines = [
            line for line in self.storage.splitlines()
            if re.match(r'^\s*"\|', line)
        ]
        self.assertEqual(bad_lines, [], "Паттерн \"| в тексте запроса: " + str(bad_lines))
        self.assertIn(
            "РегистрСведений.ФлагиОстановкиПрогонов КАК ФлагиОстановкиПрогонов",
            self.storage,
        )

    def test_module_procedure_function_balance(self):
        # Регрессия фазы 5g: «Ожидается ключевое слово 'КонецФункции'» —
        # Функция закрыта КонецПроцедуры. Проверка баланса открытий/закрытий
        # для всего модуля формы (комментарии и строки игнорируются).
        stack = []
        for lineno, line in enumerate(self.module.splitlines(), 1):
            code = line
            comment = code.find("//")
            if comment >= 0:
                code = code[:comment]
            code = re.sub(r'"(?:[^"]|"")*"', '""', code)
            for match in re.finditer(r"^\s*(Асинх\s+)?(Процедура|Функция)\s+(\S+?)\s*\(", code):
                stack.append((match.group(2), match.group(3), lineno))
            close = re.match(r"^\s*(КонецПроцедуры|КонецФункции)\b", code)
            if close:
                self.assertTrue(stack, f"Лишний {close.group(1)} на строке {lineno}")
                kind, name, open_lineno = stack.pop()
                expected = "КонецПроцедуры" if kind == "Процедура" else "КонецФункции"
                self.assertEqual(
                    close.group(1), expected,
                    f"{name} (строка {open_lineno}) закрыт {close.group(1)} "
                    f"вместо {expected} (строка {lineno})",
                )
        self.assertEqual(stack, [], "Незакрытые блоки: " + str(stack))

    def test_client_section_has_no_direct_server_module_calls(self):
        # Регрессия фазы 5f: общие модули хранилища/раннера только
        # серверные (Server=true). Прямой вызов из &НаКлиенте-процедуры
        # не компилируется — компилятор принимает имя модуля за переменную
        # («Переменная не определена»). Всеsuch вызовы — через
        # &НаСервере-обёртки формы.
        client_direct = []
        in_client = False
        for lineno, line in enumerate(self.module.splitlines(), 1):
            stripped = line.strip()
            if stripped == "&НаКлиенте":
                in_client = True
                continue
            if stripped.startswith("&НаСервере"):
                in_client = False
                continue
            if in_client and re.search(
                r"Бенчмарк(Раннер|ХранилищеПрогонов|Пробы|ДиагностикиBSL"
                r"|ГенераторДанных)\.",
                stripped,
            ):
                client_direct.append(f"{lineno}: {stripped}")
        self.assertEqual(
            client_direct, [],
            "Клиентские процедуры формы вызывают серверные общие модули "
            "напрямую: " + "; ".join(client_direct),
        )
        # Обёртки для «Стопа» и прогресса существуют и помечены &НаСервере.
        self.assertRegex(
            self.module,
            r"&НаСервере\s*Процедура ЗапроситьОстановкуПрогонаНаСервере\(",
        )
        self.assertRegex(
            self.module,
            r"&НаСервереБезКонтекста\s*Функция ПолучитьПрогрессПрогонаНаСервере\(",
        )

    def test_client_run_goes_through_background_job(self):
        # Клиентский путь: задание на сервере + polling через обработчик
        # ожидания, а не блокирующий вызов раннера на клиенте.
        self.assertRegex(
            self.module,
            r"ФоновыеЗадания\.Выполнить\(\s*"
            r"\"БенчмаркРаннер\.ВыполнитьПрогонВФоне\",",
        )
        # Сигнатура платформы: <Параметры> — Массив. Структура здесь даёт
        # «Несоответствие типов (параметр номер '2')» и молчаливый фолбэк.
        self.assertRegex(
            self.module,
            r"ПараметрыПрогона\s*=\s*Новый Массив;",
        )
        self.assertNotRegex(
            self.module,
            r"ФоновыеЗадания\.Выполнить\(\s*"
            r"\"БенчмаркРаннер\.ВыполнитьПрогонВФоне\",\s*"
            r"Новый Структура\(",
        )
        self.assertRegex(
            self.module,
            r"ПодключитьОбработчикОжидания\(\"ОбработчикОжиданияПрогона\", 1\);",
        )
        self.assertRegex(
            self.module,
            r"ОтключитьОбработчикОжидания\(\"ОбработчикОжиданияПрогона\"\);",
        )
        # Опрос прогресса в обработчике ожидания обёрнут в Попытка:
        # сбой серверного вызова не должен ронять форму платформенным модалом —
        # причина показывается, подписка снимается.
        self.assertRegex(
            self.module,
            r"Попытка\s*"
            r"(?:[^\n]*\n)*?\s*"
            r"Прогресс\s*=\s*ПолучитьПрогрессПрогонаНаСервере\(ИдентификаторПрогона\);\s*"
            r"Исключение\s*"
            r"(?:[^\n]*\n)*?\s*"
            r"Сообщить\(\"Опрос прогресса фонового прогона недоступен",
        )

    def test_synchronous_fallback_kept_for_tests(self):
        # YAxUnit вызывает обработчик с Неопределено — для него сохранён
        # синхронный путь (мгновенные утверждения ЮТест.ОжидаетЧто).
        self.assertRegex(
            self.module,
            r"Если Команда = Неопределено Тогда(?:[^\n]*\n)*?\s*"
            r"ВыполнитьПрогонСинхронно\(\);\s*Возврат;",
        )
        # И как аварийный фолбэк, если фоновые задания недоступны.
        self.assertIn("ВыполнитьПрогонСинхронно();", self.module)
        self.assertRegex(
            self.module,
            r"// Фоновые задания недоступны",
        )
        # Фолбэк не молчалив: причина отказа фона показывается пользователю.
        self.assertRegex(
            self.module,
            r"Исключение\s*"
            r"(?:[^\n]*\n)*?\s*"
            r"Сообщить\(\"Фоновое задание недоступно",
        )

    def test_runner_wrapper_finalizes_on_error(self):
        # Обёртка фонового задания всегда доводит статус документа
        # до конечного состояния — иначе форма ожидала бы вечно.
        signature = re.search(
            r"Процедура ВыполнитьПрогонВФоне\((.*?)\) Экспорт", self.runner, re.S
        )
        self.assertIsNotNone(signature, "runner must export ВыполнитьПрогонВФоне")
        self.assertIn('"Частично завершён"', self.runner)

    def test_runner_checks_stop_between_probe_blocks(self):
        # Проверка флага стоит перед каждым пробным блоком и обрывает
        # прогон честной финализацией, а не исключением на середине.
        # Вызов обязан быть квалифицирован именем модуля-владельца
        # (БенчмаркХранилищеПрогонов): неквалифицированный вызов не
        # компилируется платформой — живой прогон падал на этом.
        count = len(re.findall(
            r"Если БенчмаркХранилищеПрогонов\.НуженОстановПрогона\(ИдентификаторПрогона\) Тогда",
            self.runner))
        self.assertGreaterEqual(count, 15,
                                "stop checks must precede each probe block")
        self.assertNotIn("Если НуженОстановПрогона(",
                         "stop check must be qualified with module name "
                         "(otherwise the platform compiler rejects the module)")
        self.assertRegex(
            self.runner,
            r"Возврат ЗавершитьПрогонПоСтопу\(",
        )
        self.assertIn('Итог.Вставить("ОстановленПоПользователю", Истина);', self.runner)
        self.assertIn('"Остановлен пользователем"', self.runner)

    def test_stop_flag_is_reset_before_run(self):
        # Устаревший флаг не должен обрывать новый прогон на первой проверке.
        self.assertIn(
            "БенчмаркХранилищеПрогонов.СброситьФлагОстановкиПрогона(ИдентификаторПрогона);",
            self.runner,
        )
        self.assertRegex(
            self.storage,
            r"Процедура СброситьФлагОстановкиПрогона\(Знач ИдентификаторПрогона\) Экспорт",
        )

    def test_stop_uses_information_register_not_document(self):
        # Флаг живёт в отдельном регистре сведений: запись из чужой сессии
        # не конфликтует по блокировкам с документом, удерживаемым раннером.
        self.assertIn("РегистрыСведений.ФлагиОстановкиПрогонов", self.storage)
        self.assertIn("МенеджерЗаписи.Остановить = Истина;", self.storage)

    def test_progress_is_based_on_real_registry_writes(self):
        # «X из Y»: X — фактические записи регистра текущего прогона,
        # Y — размер полного прогона по истории, а не таймер.
        self.assertRegex(
            self.runner,
            r"Функция ПолучитьПрогрессПрогона\(Знач ИдентификаторПрогона\) Экспорт",
        )
        self.assertIn(
            'Новый Структура("Статус,КоличествоЗаписано,РазмерПолногоПрогона"',
            self.runner,
        )
        self.assertRegex(
            self.module,
            r"БенчмаркРаннер\.ПолучитьПрогрессПрогона\(ИдентификаторПрогона\)",
        )
        # Надпись прогресса честная: «X из Y проб…».
        self.assertRegex(
            self.module,
            r'Строка\(Прогресс\.КоличествоЗаписано\)\s*\+\s*"\s*из\s*"\s*\+',
        )

    def test_idle_poll_has_timeout_guard(self):
        # Страховка от вечного ожидания, если задание не стартовало.
        self.assertRegex(
            self.module,
            r"НомерПроверкиОжиданияПрогона > 1800",
        )
        self.assertIn(
            "Прогон не завершился за 30 минут",
            self.module,
        )

    def test_idle_counter_is_client_only_and_guarded(self):
        # Регрессия фазы 5 (живой runtime): счётчик объявлялся без директивы,
        # терял значение на границе клиент/сервер, и обработчик падал на
        # `НомерПроверкиОжиданияПрогона + 1` ДО Попытка — платформенный модал
        # «Преобразование значения к типу Число не может быть выполнено»
        # (форма, строка 164). Счётчик обязан быть клиентским, а инкремент —
        # защищён типовой проверкой.
        self.assertRegex(
            self.module,
            r"&НаКлиенте\s*Перем НомерПроверкиОжиданияПрогона;",
        )
        self.assertEqual(
            self.module.count("Перем НомерПроверкиОжиданияПрогона;"), 1,
            "счётчик должен быть объявлен ровно один раз",
        )
        self.assertRegex(
            self.module,
            r'Если ТипЗнч\(НомерПроверкиОжиданияПрогона\) <> Тип\("Число"\) Тогда\s*'
            r"НомерПроверкиОжиданияПрогона = 0;\s*КонецЕсли;",
        )

    def test_run_buttons_state_includes_stop(self):
        # Во время прогона активна только кнопка «Стоп».
        self.assertRegex(
            self.module,
            r"Элементы\.КнопкаВыполнитьПрогон\.Доступность = Доступны;\s*"
            r"Элементы\.КнопкаОстановитьПрогон\.Доступность = Не Доступны;",
        )


if __name__ == "__main__":
    unittest.main()
