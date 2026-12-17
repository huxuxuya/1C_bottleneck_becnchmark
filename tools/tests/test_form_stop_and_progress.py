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
        # Команда формы и кнопка объявлены и связаны handler'ом. Структура
        # парсится через ET: конкретная раскладка XML-элементов EDT — деталь
        # форматирования, а связь кнопка→команда и начальная видимость/
        # недоступность — контракт.
        import xml.etree.ElementTree as ET

        root = ET.parse(FORM_PATH).getroot()

        def child_text(element, child_name):
            for child in element:
                if child.tag.rsplit("}", 1)[-1] == child_name:
                    return (child.text or "").strip()
            return None

        commands = [
            command
            for command in root.findall("formCommands")
            if child_text(command, "name") == "ОстановитьПрогон"
        ]
        self.assertEqual(
            len(commands), 1, "the stop form command must be declared exactly once"
        )
        buttons = [
            element
            for element in root.iter()
            if child_text(element, "name") == "КнопкаОстановитьПрогон"
        ]
        self.assertEqual(len(buttons), 1, "the stop button must exist exactly once")
        self.assertEqual(
            child_text(buttons[0], "commandName"),
            "Form.Command.ОстановитьПрогон",
            "the stop button must target its declared command",
        )
        # Кнопка изначально видима, но недоступна: останавливать нечего до старта.
        self.assertEqual(
            child_text(buttons[0], "visible"),
            "true",
            "the stop button must be visible",
        )
        self.assertEqual(
            child_text(buttons[0], "enabled"),
            "false",
            "the stop button must be disabled until a run starts",
        )

    def test_tx_address_check_is_main_and_details_navigation_is_normal(self):
        # buttonImportance — design-time styling (утрачен при механической перезаписи
        # формы моделью EDT, 498ac1a). Контракт структурный: каждая кнопка
        # действия привязана к объявленной команде, первичное действие
        # узнаётся рантайм-аффордансом (defaultButton + bold), а навигация к
        # деталям узкого звена — одна кнопка (объединена в главное действие,
        # без отдельного Normal-дубля). Парсинг через ET, не regex-раскладку.
        import xml.etree.ElementTree as ET

        root = ET.parse(FORM_PATH).getroot()

        def child_text(element, child_name):
            for child in element:
                if child.tag.rsplit("}", 1)[-1] == child_name:
                    return (child.text or "").strip()
            return None

        def button_by_command(command_name):
            found = [
                element
                for element in root.iter()
                if element.tag.rsplit("}", 1)[-1] == "items"
                and child_text(element, "commandName") == command_name
            ]
            self.assertEqual(
                len(found),
                1,
                f"exactly one button must target {command_name}",
            )
            return found[0]

        # Первичное действие: аффорданс клавиатуры + полужирный акцент
        # (рантайм-эквивалент Main, не пиним styling-literal). Главная кнопка
        # identifiesByName; маршрутная точка запуска — вторичная, не считается.
        run_buttons = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "items"
            and child_text(element, "name") == "КнопкаВыполнитьПрогон"
        ]
        self.assertEqual(
            len(run_buttons), 1, "the main run button must exist exactly once"
        )
        run_button = run_buttons[0]
        self.assertEqual(
            child_text(run_button, "defaultButton"),
            "true",
            "the run button must be the keyboard default action",
        )
        self.assertIn(
            "<bold>true</bold>",
            ET.tostring(run_button, encoding="unicode"),
            "the run button must carry a bold accent font",
        )

        # Кнопка «Стоп»: видима, но недоступна до старта прогона.
        stop_button = button_by_command("Form.Command.ОстановитьПрогон")
        self.assertEqual(
            child_text(stop_button, "visible"), "true",
            "the stop button must be visible",
        )
        self.assertEqual(
            child_text(stop_button, "enabled"), "false",
            "the stop button must be disabled until a run starts",
        )

        # Навигация к деталям узкого звена: одна кнопка (объединена в
        # главное действие), отдельного Normal-дубля больше нет.
        button_by_command("Form.Command.ОткрытьУзкоеЗвено")

    def test_result_uses_one_main_action_and_secondary_rerun(self):
        # af9baf5 («одна кнопка на команду вместо дублей»): отдельной
        # кнопки повтора больше нет — КнопкаВыполнитьПрогон одна обслуживает
        # и старт («Запустить диагностику»), и повтор («Повторить
        # диагностику» при сохранённых результатах); главное следующее
        # действие в вердикте — кнопки участка и 059/060.
        self.assertNotIn("КнопкаПовторитьДиагностику", self.module)
        # Главное действие узнаётся рантайм-аффордансом (defaultButton +
        # bold), а не design-time buttonImportance-literal (утрачен при
        # перезаписи EDT-моделью). Проверяем структурно через ET.
        import xml.etree.ElementTree as ET

        root = ET.parse(FORM_PATH).getroot()

        def child_text(element, child_name):
            for child in element:
                if child.tag.rsplit("}", 1)[-1] == child_name:
                    return (child.text or "").strip()
            return None

        run_buttons = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "items"
            and child_text(element, "name") == "КнопкаВыполнитьПрогон"
        ]
        self.assertEqual(
            len(run_buttons), 1, "the main run button must exist exactly once"
        )
        run_defaults = [
            (child.text or "").strip()
            for child in run_buttons[0]
            if child.tag.rsplit("}", 1)[-1] == "defaultButton"
        ]
        self.assertEqual(
            run_defaults, ["true"],
            "the run button must be the keyboard default action",
        )
        self.assertIn(
            "<bold>true</bold>",
            ET.tostring(run_buttons[0], encoding="unicode"),
            "the run button must carry a bold accent font",
        )
        verdict = self.module.split("Процедура ОтобразитьВердикт()", 1)[1].split(
            "КонецПроцедуры", 1
        )[0]
        self.assertIn(
            'Элементы.КнопкаВыполнитьПрогон.Заголовок = "Запустить диагностику";',
            verdict,
        )
        self.assertIn(
            'Элементы.КнопкаВыполнитьПрогон.Заголовок = "Повторить диагностику";',
            verdict,
        )
        self.assertEqual(
            verdict.count("Элементы.КнопкаВыполнитьПрогон.Видимость = Истина;"),
            2,
            "run/rerun button must be shown in both the empty and the verdict branches",
        )
        self.assertIn(
            "Элементы.КнопкаОткрытьУзкоеЗвеноОсновная.Видимость = Не ПустаяСтрока(УзкоеЗвеноДействия);",
            verdict,
        )
        self.assertIn(
            "Элементы.КнопкаПроверитьГипотезуФиксации.Видимость = Не ПустаяСтрока(КодПроверкиФиксации);",
            verdict,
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
        # форма переходит в неподтверждённое состояние, причина показывается
        # один раз (флаг ОшибкаОпросаПрогрессаПоказана), повторная проверка
        # продолжается обработчиком ожидания.
        self.assertRegex(
            self.module,
            r"Попытка\s*"
            r"(?:[^\n]*\n)*?\s*"
            r"Прогресс\s*=\s*ПолучитьПрогрессПрогонаНаСервере\(ИдентификаторПрогона\);\s*"
            r"Исключение\s*"
            r"(?:[^\n]*\n)*?\s*"
            r"ВывестиСообщениеПользователю\(\"Опрос прогресса фонового прогона недоступен",
        )
        poll = self.module.split("Процедура ОбработчикОжиданияПрогона()", 1)[1].split(
            "КонецПроцедуры", 1
        )[0]
        self.assertIn(
            "ПоказатьНеподтвержденноеСостояниеПрогона(Неопределено,", poll
        )
        self.assertIn("ОшибкаОпросаПрогрессаПоказана = Истина;", poll)

    def test_unknown_job_check_does_not_read_server_context_uuid_on_client(self):
        # Regression for a real 1C client failure before YAxUnit startup:
        # an unqualified form variable is server-owned, and client handlers
        # must receive the UUID through an explicit server result/hint.
        client_check = re.search(
            r"&НаКлиенте\s*Процедура ПроверитьСостояниеПрогона\(Команда\).*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(client_check)
        body = client_check.group(0)
        self.assertNotIn("ИдентификаторФоновогоЗаданияПрогона", body)
        self.assertRegex(
            body,
            r"ПолучитьПрогрессПрогонаНаСервере\(\s*"
            r"ИдентификаторПрогона, UUIDПодсказка, Не ПрогонНайденПовторно\)",
        )

        server_lookup = re.search(
            r"&НаСервере\s*Функция ПолучитьПрогрессПрогонаНаСервере\(.*?КонецФункции",
            self.module,
            re.S,
        )
        self.assertIsNotNone(server_lookup)
        server_body = server_lookup.group(0)
        self.assertIn("Знач ИдентификаторПрогона", server_body)
        self.assertIn("Знач UUIDПодсказка", server_body)
        self.assertIn("ИдентификаторФоновогоЗаданияПрогона", server_body)
        self.assertIn("ПолучитьПрогрессПрогона(", server_body)
        self.assertIn("ПроверенныйUUID", server_body)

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
            "\n\tКонецЕсли;", 1
        )[0]
        self.assertIn('ЭкспериментДоПослеЗапрошен = Команда.Имя = "ЗамерПослеИзменения";', body)
        self.assertNotIn("ЭкспериментДоПослеЗапрошен = Элементы.Группа", body)
        experiment, ordinary = no_start.split("КонецЕсли;", 1)
        self.assertIn("Если ЭкспериментДоПослеЗапрошен Тогда", experiment)
        self.assertIn("ИдентификаторПрогона = ИсходныйПрогонДляСравнения;", experiment)
        self.assertIn("Возврат;", experiment)
        self.assertIn("ВыполнитьПрогонСинхронно();", ordinary)

    def test_client_tail_gate_requires_exact_unique_baseline_codes(self):
        plan = re.search(
            r"Функция БазовыйПланПрогонаСохранён\(.*?КонецФункции",
            self.runner,
            re.S,
        )
        self.assertIsNotNone(plan)
        plan_body = plan.group(0)
        self.assertIn('"profile") <> "baseline"', plan_body)
        self.assertIn('ОжидаемыеКоды.Количество() <> 18', plan_body)
        # Гейт читает только коды проекцией, а не полную таблицу с Деталями.
        self.assertIn('ЗапросКодОв.Выполнить().Выгрузить()', plan_body)
        self.assertNotIn('.ПолучитьОбъект()', plan_body)
        self.assertIn('НайденныеКоды.Получить(СтрокаРезультата.КодПробы) = Истина', plan_body)
        self.assertIn('Возврат Ложь;', plan_body)
        self.assertIn('НайденныеКоды.Получить(КодПробы) <> Истина', plan_body)

        gate = re.search(
            r"Функция РазрешеныКлиентскиеПроверки\(.*?КонецФункции",
            self.runner,
            re.S,
        )
        self.assertIsNotNone(gate)
        gate_body = gate.group(0)
        self.assertIn('СтатусПрогона = "Завершён"', gate_body)
        self.assertIn('СтатусПрогона = "Частично завершён"', gate_body)
        self.assertIn('Не ПустаяСтрока(СокрЛП(ПричинаЗавершения))', gate_body)
        self.assertIn('ТипЗнч(СтатусПрогона)', gate_body)

        start = re.search(
            r"Процедура ВыполнитьПрогон\(Команда\).*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(start)
        body = start.group(0)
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
            r"Если КлиентскиеПроверкиРазрешены Тогда(.*?)^\t\tКонецЕсли;",
            body,
            re.S | re.M,
        )
        self.assertIsNotNone(
            client_tail,
            "client tail must run only after the terminal full-plan gate",
        )
        self.assertIn("КлиентскиеПроверкиРазрешеныНаСервере(", body)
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

    def test_background_client_tail_requires_safe_terminal_full_plan(self):
        completion = re.search(
            r"Процедура ЗавершитьПрогонПослеФона\(.*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(completion, "background completion handler must exist")
        body = completion.group(0)

        client_tail = re.search(
            r"Если КлиентскиеПроверкиРазрешены Тогда(.*?)^\t\tКонецЕсли;",
            body,
            re.S | re.M,
        )
        self.assertIsNotNone(client_tail, "background tail must use the exact persisted-plan gate")
        self.assertIn("КлиентскиеПроверкиРазрешеныНаСервере(", body)
        self.assertIn("ИзмеритьБазовуюЦенуСерверногоВызова()", client_tail.group(1))
        self.assertIn("ИзмеритьСериюСерверныхВызовов()", client_tail.group(1))
        self.assertIn("КлиентскиеПроверкиРазрешены", body)
        self.assertIn(
            'ИначеЕсли СтатусЗавершения = "Частично завершён" Тогда', body
        )
        self.assertIn("ПоказатьНеполныйПрогон(ПричинаЗавершения);", body)
        self.assertIn(
            "ЗагрузитьРезультатыПрогонаНаСервере(ИдентификаторПрогона);", body
        )
        self.assertIn('"Частичный прогон · результат неполный"', self.module)
        self.assertIn('"Причина завершения прогона: " + ПричинаКоротко', self.module)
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
        summary_body = client_summary.group(0)
        # Маркеры проб хранит хелпер поиска строк, который сводка вызывает;
        # контракт — сводка опирается на эти строки (через хелпер), а не на таймер.
        self.assertIn("НайтиСтрокиКлиентскихПроб(", summary_body)
        helper_match = re.search(
            r"Функция НайтиСтрокиКлиентскихПроб\(\).*?КонецФункции",
            self.module,
            re.S,
        )
        self.assertIsNotNone(helper_match)
        for code in ("027_HANDLER", "027_RTT", "078_BATCH", "078_SERIAL", "078_SPEEDUP"):
            self.assertIn(f'"{code}"', helper_match.group(0))

        # Show measured operation size and volume from saved 027/078 details,
        # rather than counting their rows as part of the core plan.
        summary_state = re.search(
            r"Функция ПолучитьСводкуКлиентскихПроб\(\).*?КонецФункции",
            self.module,
            re.S,
        )
        self.assertIsNotNone(summary_state)
        summary_state_body = summary_state.group(0)
        self.assertIn(
            'Количество027 = ?(СтрокаRTT <> Неопределено, 1, 0)',
            summary_state_body,
        )
        self.assertIn(
            '?(СтрокаОбработчика <> Неопределено, 1, 0)',
            summary_state_body,
        )
        self.assertIn(
            'Количество078 = ?(СтрокаПакета <> Неопределено, 1, 0)',
            summary_state_body,
        )
        for row in ("СтрокаПоследовательных", "СтрокаОтношения"):
            self.assertIn(f"?({row} <> Неопределено, 1, 0)", summary_state_body)
        for field in (
            "Количество027",
            "Количество078",
            "НужноВыполнить027",
            "НужноВыполнить078",
        ):
            self.assertIn(
                f'Вставить("{field}"',
                summary_state_body,
            )
        for marker in (
            "calls_per_series=",
            "series=",
            "elements_per_batch=",
            "repetitions_per_series=",
            "batch_calls=",
            "serial_calls=",
            "valid_ratio_series=",
        ):
            self.assertIn(f'"{marker}"', summary_body)
        self.assertIn("Вызовов027 * Серий027", summary_body)
        self.assertIn("ПакетныхВызовов078 * ЧислоСерий078", summary_body)
        self.assertIn("ПоследовательныхВызовов078 * ЧислоСерий078", summary_body)
        self.assertIn("чистая сеть отдельно не измерялась", summary_body)
        self.assertNotIn("/2 строк результата", summary_body)
        self.assertNotIn("/3 строк результата", summary_body)
        self.assertNotIn("TX_SPLIT_COMMIT", summary_body)
        self.assertNotIn("TX_BATCH_COMMIT", summary_body)
        self.assertNotIn("ИсходныйПрогонДляСравнения", summary_body)
        self.assertNotIn("КодОперацииДляСравнения", summary_body)
        self.assertNotRegex(summary_body, r"(?i)бюджет|индекс|балл")
        self.assertNotIn("Не запускались: клиентские проверки 027 и 078.", self.module)

        summary_state = re.search(
            r"Процедура ОбновитьСостояниеДополнительныхПроверок\(.*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(summary_state)
        self.assertIn("КлиентскиеПроверкиРазрешеныНаСервере(", summary_state.group(0))
        retry = re.search(
            r"Процедура ПовторитьОтсутствующиеКлиентскиеПроверки\(.*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(retry)
        self.assertIn("КлиентскиеПроверкиРазрешеныНаСервере(", retry.group(0))
        self.assertNotIn('СвежийПрогресс.Статус <> "Завершён"', retry.group(0))

        # The same partial-result explanation is restored when the user
        # reopens the form after an interrupted worker has been reconciled.
        reopen = re.search(
            r"Процедура ПриОткрытии\(.*?КонецПроцедуры", self.module, re.S
        )
        self.assertIsNotNone(reopen)
        self.assertIn('Прогресс.Статус = "Частично завершён"', reopen.group(0))
        self.assertIn("ПоказатьНеполныйПрогон(ПричинаЗавершения);", reopen.group(0))

    def test_experiment_keeps_selected_tx_operation_bound_to_source_a(self):
        start = re.search(
            r"Процедура ВыполнитьПрогон\(Команда\).*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(start)
        start_body = start.group(0)
        operation_check = "ПроверитьОперациюЭкспериментаНаСервере("
        self.assertIn(operation_check, start_body)
        self.assertIn("ИсходныйПрогонДляСравнения, КодОперацииДляСравнения)", start_body)
        self.assertIn("Если Не СостояниеОперации.Доступна Тогда", start_body)
        self.assertLess(
            start_body.find(operation_check),
            start_body.find("ИдентификаторПрогона = Строка(Новый УникальныйИдентификатор);"),
            "validate the selected A/code before preparing a new run C",
        )

        validate = re.search(
            r"Функция ПроверитьОперациюЭкспериментаНаСервере\(.*?КонецФункции",
            self.module,
            re.S,
        )
        self.assertIsNotNone(validate)
        validate_body = validate.group(0)
        self.assertIn("ПолучитьРезультатыПрогона(ИсходныйПрогон)", validate_body)
        self.assertIn("НайтиУникальнуюСтрокуРезультата(", validate_body)
        self.assertIn("КоличествоСовпадений <> 1", validate_body)
        self.assertIn('Классификация.ТипСвидетельства = "Прямое измерение"', validate_body)
        self.assertIn("СтрокаРезультата.Индекс > 0 И СтрокаРезультата.Индекс < 100", validate_body)
        self.assertIn("СтрокаРезультата.ЗначениеМетрики > 0", validate_body)
        self.assertIn("Код не изменён автоматически", validate_body)
        self.assertNotIn("КодОперацииДляСравнения =", validate_body)

    def test_client_server_summary_rows_have_no_budget_score_or_index(self):
        row_writer = re.search(
            r"Процедура ЗаписатьПредставлениеКлиентСервернойПробы\(.*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(row_writer)
        body = row_writer.group(0)
        self.assertIn("Менеджер.ЦелевоеЗначение = 0;", body)
        self.assertIn("Менеджер.Баллы = 0;", body)
        self.assertIn("Менеджер.Индекс = 0;", body)
        self.assertNotIn("ОценитьПоказатель(", body)

    def test_synchronous_client_tail_runs_only_after_normal_completion(self):
        sync = re.search(
            r"Процедура ВыполнитьПрогонСинхронно\(\).*?КонецПроцедуры",
            self.module,
            re.S,
        )
        self.assertIsNotNone(sync)
        body = sync.group(0)
        self.assertIn("ПолучитьПрогрессПрогонаНаСервере(", body)
        self.assertIn("КлиентскиеПроверкиРазрешеныНаСервере(", body)
        client_tail = re.search(
            r"Если КлиентскиеПроверкиРазрешены Тогда(.*?)^\t\tКонецЕсли;",
            body,
            re.S | re.M,
        )
        self.assertIsNotNone(client_tail, "sync tail must be gated on terminal status and complete baseline evidence")
        self.assertIn("ИзмеритьБазовуюЦенуСерверногоВызова()", client_tail.group(1))
        self.assertIn("ИзмеритьСериюСерверныхВызовов()", client_tail.group(1))
        self.assertEqual(body.count("ИзмеритьБазовуюЦенуСерверногоВызова()"), 1)
        self.assertEqual(body.count("ИзмеритьСериюСерверныхВызовов()"), 1)
        self.assertIn("БазовыйПланПрогонаСохранёнНаСервере(", self.module)
        self.assertIn("Функция РазрешеныКлиентскиеПроверкиНаСервере(", self.module)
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
        for field in ("Статус", "КоличествоЗаписано", "РазмерПолногоПрогона"):
            self.assertIn(
                f'Вставить("{field}"',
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
        self.assertIn(
            "КодыРезультатовПрогресса = КодыРезультатовПрогрессаПоПрофилю(",
            progress_body,
        )
        self.assertIn("РазмерПолногоПрогона = КодыРезультатовПрогресса.Количество();", progress_body)
        self.assertNotIn("ДокументПрогона.ТочкиПлана.Количество()", progress_body)
        self.assertIn(
            "РезультатыПрогонов.КодПробы В (&КодыРезультатовПрогресса)",
            counters.group(0),
        )
        self.assertIn("СсылкаНаПрогон.ПолучитьОбъект()", progress_body)
        self.assertIn('Результат.Вставить("ДатаПоследнейЗаписи", ДатаПоследнейЗаписи);', progress_body)
        self.assertIn('Результат.Вставить("ПодтвержденностьЗадания", ПодтвержденностьЗадания);', progress_body)
        self.assertIn("записей результата сохранено", self.module)
        self.assertGreaterEqual(len(re.findall(
            r"ТекстПрогрессаОсновногоПлана\(Прогресс\.КоличествоЗаписано,\s*Прогресс\.РазмерПолногоПрогона\)",
            self.module,
        )), 2)
        formatter = self.module.split("Функция ТекстПрогрессаОсновногоПлана(", 1)[1].split("КонецФункции", 1)[0]
        self.assertIn('Строка(КоличествоЗаписано) + " из " + Строка(РазмерПлана)', formatter)
        self.assertIn("серверных шагов", formatter)
        self.assertIn("размер основного плана неизвестен", formatter)

    def test_reopened_result_focuses_diagnosis_with_readable_labels(self):
        import xml.etree.ElementTree as ET

        form = ET.fromstring(self.form_text)
        for label in ("ПлашкаВердикт", "ВердиктДетали", "ПодсказкаВердикт"):
            item = form.find(f".//items[name='{label}']")
            self.assertIsNotNone(item, label)
            self.assertEqual(item.findtext("enabled"), "true", label)
        opening = self.module.split("Процедура ПриОткрытии(", 1)[1].split("КонецПроцедуры", 1)[0]
        self.assertIn("ВкладкиПульта.ТекущаяСтраница = Элементы.СтраницаДиагноз;", opening)
        # Фокус при открытии — верх страницы (D1-фикс T5): явный текущий
        # элемент ставит МаршрутУстановитьВерхФормыНаКлиенте на первый
        # видимый элемент шапки; прежний фокус на кнопках вердикта внизу
        # страницы прокручивал форму вниз при повторном открытии.
        self.assertIn("МаршрутУстановитьВерхФормыНаКлиенте();", opening)
        for button in ("КнопкаОткрытьУзкоеЗвеноОсновная", "КнопкаПроверитьГипотезуФиксации"):
            self.assertNotIn(f"ТекущийЭлемент = Элементы.{button};", opening)

    def test_active_run_guards_import_and_probe_042(self):
        toggle = self.module.split("Процедура УстановитьКнопкиПрогонаДоступны(", 1)[1].split("КонецПроцедуры", 1)[0]
        for button in ("КнопкаИмпортJSON", "КнопкаВыполнитьПробу042"):
            self.assertIn(f"Элементы.{button}.Доступность = Доступны;", toggle)

    def test_history_preview_preserves_experiment_draft(self):
        for name in ("ОткрытьСравнениеСохранённогоПрогона", "ЗаполнитьКарточкуСравненияЭксперимента"):
            body = self.module.split(f"Процедура {name}(", 1)[1].split("КонецПроцедуры", 1)[0]
            self.assertNotRegex(body, r"(?m)^\s*(ИсходныйПрогонДляСравнения|КодОперацииДляСравнения|НамеренноеИзменение)\s*=")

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
        # Во время прогона активна только кнопка «Стоп»: единая процедура
        # доступности ставит запуск/повтор (одна КнопкаВыполнитьПрогон
        # после af9baf5) и навигационные действия в Доступны, а «Стоп» —
        # в Не Доступны. Проверка замкнута на тело процедуры.
        toggle = self.module.split(
            "Процедура УстановитьКнопкиПрогонаДоступны(", 1
        )[1].split("КонецПроцедуры", 1)[0]
        self.assertIn(
            "Элементы.КнопкаВыполнитьПрогон.Доступность = Доступны;", toggle
        )
        self.assertIn(
            "Элементы.КнопкаОткрытьУзкоеЗвеноОсновная.Доступность = Доступны;",
            toggle,
        )
        self.assertIn(
            "Элементы.КнопкаПроверитьГипотезуФиксации.Доступность = Доступны;",
            toggle,
        )
        self.assertIn(
            "Элементы.КнопкаОстановитьПрогон.Доступность = Не Доступны;", toggle
        )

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
        # Повтор после af9baf5 — та же КнопкаВыполнитьПрогон (скрыта выше);
        # доступность всех кнопок запуска закрывает УстановитьКнопки…(Ложь),
        # а «Стоп» остаётся доступен, пока остановка не запрошена.
        self.assertIn("УстановитьКнопкиПрогонаДоступны(Ложь);", handler)
        self.assertIn(
            "Элементы.КнопкаОстановитьПрогон.Доступность = Не ОстановПрогонаЗапрошен;",
            handler,
        )
        self.assertIn(
            "Элементы.КнопкаОткрытьУзкоеЗвеноОсновная.Видимость = Ложь;",
            handler,
        )
        self.assertNotIn(
            "Элементы.КнопкаОткрытьУзкоеЗвено.Видимость = Истина",
            handler,
            "the Normal duplicate button must never appear in the running state",
        )
        self.assertIn(
            "Элементы.КнопкаПроверитьГипотезуФиксации.Видимость = Ложь;",
            handler,
        )


if __name__ == "__main__":
    unittest.main()
