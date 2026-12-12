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

    def test_tx_address_check_is_main_and_details_navigation_is_normal(self):
        def button(name):
            match = re.search(
                r'<items xsi:type="form:Button">\s*<name>'
                + re.escape(name)
                + r"</name>.*?</items>",
                self.form_text,
                re.S,
            )
            self.assertIsNotNone(match, f"button {name} must exist")
            return match.group(0)

        self.assertIn(
            "<buttonImportance>Main</buttonImportance>",
            button("КнопкаПроверитьГипотезуФиксации"),
        )
        self.assertIn(
            "<buttonImportance>Main</buttonImportance>",
            button("КнопкаВыполнитьПрогон"),
        )
        self.assertIn(
            "<buttonImportance>Main</buttonImportance>",
            button("КнопкаОстановитьПрогон"),
        )
        self.assertIn(
            "<buttonImportance>Normal</buttonImportance>",
            button("КнопкаОткрытьУзкоеЗвено"),
        )
        self.assertIn(
            "<buttonImportance>Main</buttonImportance>",
            button("КнопкаОткрытьУзкоеЗвеноОсновная"),
        )
        self.assertIn(
            "<commandName>Form.Command.ОткрытьУзкоеЗвено</commandName>",
            button("КнопкаОткрытьУзкоеЗвеноОсновная"),
        )

    def test_result_uses_one_main_action_and_secondary_rerun(self):
        def button(name):
            match = re.search(
                r'<items xsi:type="form:Button">\s*<name>'
                + re.escape(name)
                + r"</name>.*?</items>",
                self.form_text,
                re.S,
            )
            self.assertIsNotNone(match, f"button {name} must exist")
            return match.group(0)

        rerun = button("КнопкаПовторитьДиагностику")
        self.assertIn("<buttonImportance>Normal</buttonImportance>", rerun)
        self.assertIn(
            "<commandName>Form.Command.ВыполнитьПрогон</commandName>", rerun
        )
        self.assertIn(
            "ЕстьСледующееДействие = Элементы.КнопкаОткрытьУзкоеЗвено.Видимость",
            self.module,
        )
        self.assertIn(
            "КнопкаОткрытьУзкоеЗвеноОсновная.Видимость =\n"
            "\t\tЭлементы.КнопкаОткрытьУзкоеЗвено.Видимость И Не Элементы.КнопкаПроверитьГипотезуФиксации.Видимость",
            self.module,
        )
        self.assertIn(
            "Элементы.КнопкаВыполнитьПрогон.Видимость = Не ЕстьСледующееДействие;",
            self.module,
        )
        self.assertIn(
            "Элементы.КнопкаПовторитьДиагностику.Видимость = ЕстьСледующееДействие;",
            self.module,
        )
        self.assertIn(
            "Элементы.КнопкаПовторитьДиагностику.Доступность = Доступны;",
            self.module,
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
            r"&НаСервере(?:БезКонтекста)?\s*Функция ПолучитьПрогрессПрогонаНаСервере\(",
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
        # Синхронный путь остаётся только для программного вызова тестов,
        # который не выполнял Execute; после dispatch-ошибки он опасен.
        handler = re.search(
            r"Процедура ВыполнитьПрогон\(Команда\) Экспорт(.*?)КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(handler)
        body = handler.group(1)
        self.assertRegex(
            body,
            r"Если Команда = Неопределено Тогда(?:[^\n]*\n)*?\s*"
            r"ВыполнитьПрогонСинхронно\(\);\s*Возврат;",
        )
        # Синхронный путь допустим для тестового вызова и только для
        # подтверждённого отказа до Execute; неизвестный dispatch блокируется.
        self.assertEqual(body.count("ВыполнитьПрогонСинхронно();"), 2)
        no_start = body.split('Если РезультатЗапуска.Состояние = "НеЗапущено" Тогда', 1)[1].split(
            "КонецЕсли;", 1
        )[0]
        self.assertIn("ВыполнитьПрогонСинхронно();", no_start)
        self.assertIn("ПолучитьПрогрессПрогонаНаСервере(", body)
        self.assertIn("ПрогрессТребуетНеопределенногоСостояния(ПервыйПрогресс)", body)
        self.assertIn("ПоказатьНеподтвержденноеСостояниеПрогона(", body)
        self.assertNotIn('РезультатЗапуска.Состояние = "Неизвестно"', body)

        enqueue = re.search(
            r"Функция ЗапуститьПрогонВФонеНаСервере\(.*?КонецФункции",
            self.module,
            re.S,
        )
        self.assertIsNotNone(enqueue)
        self.assertIn('РезультатЗапуска.Состояние = "Неизвестно"', enqueue.group(0))
        self.assertNotIn("ВыполнитьПрогонСинхронно();", enqueue.group(0))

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

    def test_stopped_background_run_skips_client_tail_and_reloads_saved_result(self):
        # 027/078 — клиентский хвост только штатного полного прогона.
        poll = re.search(
            r"Процедура ОбработчикОжиданияПрогона\(\).*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(poll, "background poll handler must exist")
        self.assertIn(
            "ЗавершитьПрогонПослеФона(Прогресс.Статус, Прогресс.ПричинаЗавершения);",
            poll.group(0),
        )

        completion = re.search(
            r"Процедура ЗавершитьПрогонПослеФона\(.*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(completion, "background completion handler must exist")
        body = completion.group(0)
        client_tail = re.search(
            r'Если СтатусЗавершения = "Завершён" Тогда(.*?)^\t\tКонецЕсли;',
            body,
            re.S | re.M,
        )
        self.assertIsNotNone(client_tail, "client tail must run only after normal completion")
        self.assertIn("ИзмеритьБазовуюЦенуСерверногоВызова()", client_tail.group(1))
        self.assertIn("ИзмеритьСериюСерверныхВызовов()", client_tail.group(1))
        self.assertEqual(body.count("ИзмеритьБазовуюЦенуСерверногоВызова()"), 1)
        self.assertEqual(body.count("ИзмеритьСериюСерверныхВызовов()"), 1)

        # Regardless of stop, display is rebuilt from the persisted register
        # rows after the client-tail guard, so the partial saved run is visible.
        reload_saved = "ЗагрузитьРезультатыПрогонаНаСервере(ИдентификаторПрогона);"
        reload_position = body.find(reload_saved, client_tail.end())
        self.assertGreaterEqual(reload_position, 0)
        self.assertIn("ОбновитьСводкуПоРезультатамНаСервере();", body)

        # The final card reports the actual stop state and describes client
        # probes from their persisted rows, without guessing that they did not run.
        self.assertIn(
            'Если СтатусЗавершения = "Остановлен пользователем" Тогда', body
        )
        self.assertIn("Остановлен пользователем · неполный прогон", body)
        self.assertIn("СформироватьСводкуКлиентскихПроб()", body)
        self.assertNotIn("Не запускались после остановки", body)

        # Reopening an already stopped run also reloads the persisted rows and
        # restores the same explanation instead of losing the partial result.
        reopen = re.search(
            r"Процедура ПриОткрытии\(.*?КонецПроцедуры", self.module, re.S
        )
        self.assertIsNotNone(reopen, "form reopen handler must exist")
        reopen_body = reopen.group(0)
        self.assertIn(reload_saved, reopen_body)
        self.assertIn("СформироватьСводкуКлиентскихПроб()", reopen_body)

    def test_partially_finished_background_run_skips_client_tail_and_explains_reason(self):
        completion = re.search(
            r"Процедура ЗавершитьПрогонПослеФона\(.*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(completion, "background completion handler must exist")
        body = completion.group(0)

        client_tail = re.search(
            r'Если СтатусЗавершения = "Завершён" Тогда(.*?)^\t\tКонецЕсли;',
            body,
            re.S | re.M,
        )
        self.assertIsNotNone(client_tail)
        self.assertIn("ИзмеритьБазовуюЦенуСерверногоВызова()", client_tail.group(1))
        self.assertIn("ИзмеритьСериюСерверныхВызовов()", client_tail.group(1))
        self.assertIn(
            'ИначеЕсли СтатусЗавершения = "Частично завершён" Тогда', body
        )
        self.assertIn("ПоказатьНеполныйПрогон(ПричинаЗавершения);", body)
        self.assertIn(
            "ЗагрузитьРезультатыПрогонаНаСервере(ИдентификаторПрогона);", body
        )
        self.assertIn('"Частичный прогон · результат неполный"', self.module)
        self.assertIn('"Причина: " + ПричинаКоротко', self.module)
        self.assertIn("ПричинаКоротко = Лев(ПричинаЗавершения, 180);", self.module)
        self.assertIn(
            "СформироватьСводкуКлиентскихПроб()", self.module
        )
        client_summary = re.search(
            r"Функция СформироватьСводкуКлиентскихПроб\(\).*?КонецФункции",
            self.module,
            re.S,
        )
        self.assertIsNotNone(client_summary)
        for code in ("027_HANDLER", "027_RTT", "078_BATCH", "078_SERIAL", "078_SPEEDUP"):
            self.assertIn(f'СтрокаРезультата.КодПробы = "{code}"', client_summary.group(0))
        self.assertIn("строк сохранено:", client_summary.group(0))
        self.assertIn("выполнение не подтверждено", client_summary.group(0))
        self.assertNotIn("Не запускались: клиентские проверки 027 и 078.", self.module)

        # The same partial-result explanation is restored when the user
        # reopens the form after an interrupted worker has been reconciled.
        reopen = re.search(
            r"Процедура ПриОткрытии\(.*?КонецПроцедуры", self.module, re.S
        )
        self.assertIsNotNone(reopen)
        self.assertIn('Прогресс.Статус = "Частично завершён"', reopen.group(0))
        self.assertIn("ПоказатьНеполныйПрогон(ПричинаЗавершения);", reopen.group(0))

    def test_synchronous_client_tail_runs_only_after_normal_completion(self):
        sync = re.search(
            r"Процедура ВыполнитьПрогонСинхронно\(\).*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(sync)
        body = sync.group(0)
        self.assertIn("ПолучитьПрогрессПрогонаНаСервере(", body)
        client_tail = re.search(
            r'Если СтатусСинхронногоПрогона = "Завершён" Тогда(.*?)^\t\tКонецЕсли;',
            body,
            re.S | re.M,
        )
        self.assertIsNotNone(client_tail, "sync tail must be gated on actual persisted status")
        self.assertIn("ИзмеритьБазовуюЦенуСерверногоВызова()", client_tail.group(1))
        self.assertIn("ИзмеритьСериюСерверныхВызовов()", client_tail.group(1))
        self.assertEqual(body.count("ИзмеритьБазовуюЦенуСерверногоВызова()"), 1)
        self.assertEqual(body.count("ИзмеритьСериюСерверныхВызовов()"), 1)
        self.assertIn('СтатусСинхронногоПрогона = "Частично завершён"', body)
        self.assertIn("ПоказатьНеполныйПрогон(ПричинаСинхронногоПрогона);", body)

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
        # X counts persisted result rows for this run; Y comes from its own
        # immutable plan. No denominator is inferred from unrelated history.
        self.assertRegex(
            self.runner,
            r"Функция ПолучитьПрогрессПрогона\(Знач ИдентификаторПрогона,\s*"
            r"Знач ИдентификаторФоновогоЗаданияПодсказка = \"\"\) Экспорт",
        )
        self.assertIn(
            '"Статус,КоличествоЗаписано,РазмерПолногоПрогона"',
            self.runner,
        )
        self.assertRegex(
            self.module,
            r"БенчмаркРаннер\.ПолучитьПрогрессПрогона\(\s*"
            r"ИдентификаторПрогона, ИдентификаторФоновогоЗадания\)",
        )
        progress = re.search(
            r"Функция ПолучитьПрогрессПрогона\(Знач ИдентификаторПрогона,.*?\) Экспорт(.*?)КонецФункции",
            self.runner,
            re.S,
        )
        self.assertIsNotNone(progress)
        progress_body = progress.group(1)
        self.assertIn("ЗаполнитьСчетчикиПрогона(ИдентификаторПрогона", progress_body)
        counters = re.search(
            r"Процедура ЗаполнитьСчетчикиПрогона\(.*?КонецПроцедуры",
            self.runner,
            re.S,
        )
        self.assertIsNotNone(counters)
        self.assertIn("РезультатыПрогонов.ИдентификаторПрогона = &ИдентификаторПрогона", counters.group(0))
        self.assertIn("МАКСИМУМ(РезультатыПрогонов.ДатаПрогона)", counters.group(0))
        self.assertNotIn("ИдентификаторПрогонаПогонов", self.runner)
        self.assertIn("РазмерПолногоПрогона = ДокументПрогона.ТочкиПлана.Количество();", progress_body)
        self.assertIn("СсылкаНаПрогон.ПолучитьОбъект()", progress_body)
        self.assertIn('Результат.Вставить("ДатаПоследнейЗаписи", ДатаПоследнейЗаписи);', progress_body)
        self.assertIn('Результат.Вставить("ПодтвержденностьЗадания", ПодтвержденностьЗадания);', progress_body)
        self.assertIn("записей результата сохранено", self.module)
        self.assertIn('" из " + Строка(Прогресс.РазмерПолногоПрогона)', self.module)
        self.assertIn('" проб…"', self.module)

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
        self.assertRegex(self.module, r"Элементы\.КнопкаВыполнитьПрогон\.Доступность = Доступны;")
        self.assertRegex(self.module, r"Элементы\.КнопкаПовторитьДиагностику\.Доступность = Доступны;")
        self.assertRegex(self.module, r"Элементы\.КнопкаОстановитьПрогон\.Доступность = Не Доступны;")

    def test_confirmed_running_state_hides_launch_and_keeps_stop(self):
        marker = "Процедура ОбработчикОжиданияПрогона()"
        handler = self.module.split(marker, 1)[1].split("КонецПроцедуры", 1)[0]
        self.assertIn(
            "Элементы.КнопкаВыполнитьПрогон.Видимость = Ложь;",
            handler,
        )
        self.assertIn(
            "Элементы.КнопкаОстановитьПрогон.Видимость = Истина;",
            handler,
        )
        self.assertIn(
            "Элементы.КнопкаПовторитьДиагностику.Видимость = Ложь;",
            handler,
        )
        self.assertIn(
            "Элементы.КнопкаОткрытьУзкоеЗвеноОсновная.Видимость = Ложь;",
            handler,
        )
        self.assertIn(
            "Элементы.КнопкаОткрытьУзкоеЗвено.Видимость = Ложь;",
            handler,
        )
        self.assertIn(
            "Элементы.КнопкаПроверитьГипотезуФиксации.Видимость = Ложь;",
            handler,
        )


if __name__ == "__main__":
    unittest.main()
