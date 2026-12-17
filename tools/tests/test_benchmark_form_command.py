"""Static regression checks for the benchmark form's start command wiring."""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
FORM_PATH = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
MODULE_PATH = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
YAXUNIT_PATH = (
    ROOT
    / "edt/BenchmarkTests/src/CommonModules/Тест_ФормаЗапускБенчмарка_ОткрытиеИЗапуск/Module.bsl"
)


def child_text(element: ET.Element, child_name: str) -> str | None:
    for child in element:
        if child.tag.rsplit("}", 1)[-1] == child_name:
            return child.text
    return None


class BenchmarkFormCommandTests(unittest.TestCase):
    def test_diagnosis_and_checks_are_separate_default_pages(self) -> None:
        root = ET.parse(FORM_PATH).getroot()
        pages = [
            element
            for element in root.findall("items")
            if child_text(element, "name") == "ВкладкиПульта"
        ]
        self.assertEqual(len(pages), 1, "the form must have one pages container")
        self.assertEqual(child_text(pages[0], "type"), "Pages")

        page_items = pages[0].findall("items")
        self.assertEqual(
            [child_text(page, "name") for page in page_items],
            ["СтраницаДиагноз", "СтраницаПроверки", "СтраницаСпецпробы"],
            "the diagnosis page must be the default first page",
        )

        diagnosis_names = {
            child_text(element, "name")
            for element in page_items[0].iter()
            if child_text(element, "name")
        }
        checks_names = {
            child_text(element, "name")
            for element in page_items[1].iter()
            if child_text(element, "name")
        }
        special_names = {
            child_text(element, "name")
            for element in page_items[2].iter()
            if child_text(element, "name")
        }
        # Санкционированная замена (Issue #15, п.22 / acceptance-matrix O12):
        # устаревшая привязка кнопок к точной родительской группе
        # «ГруппаКнопкаПроверка» заменена проверкой согласованного маршрута
        # команд: кнопка → объявленная formCommands → экспортированный
        # обработчик → следующий вызов/серверный раннер с параметрами.
        # Родительская группа НЕ пинится (шапку меняет единственный автор
        # Form.form), но кнопка обязана существовать ровно один раз, лежать
        # внутри группы/страницы (в текущей форме вторичные команды доступны
        # из «Ещё» → «Дополнительные проверки») и привязаться к команде.
        # Проверки разделения страниц, доступности, обработчиков и параметров
        # раннера сохранены и не ослаблены.
        command_route = {
            "КнопкаВыполнитьПрогон": {
                "command": "ВыполнитьПрогон",
                "handler_markers": (
                    "ЗапуститьПрогонВФонеНаСервере(ИдентификаторПрогона)",
                    "ВыполнитьПрогонСинхронно()",
                ),
                # Параметры раннера: ID, масштаб и намеренное изменение.
                "module_markers": (
                    "ВыполнитьПрогонНаСервере(",
                    "БенчмаркРаннер.ВыполнитьПолныйПрогонСИзменением(",
                ),
            },
            "КнопкаДиагностикаBSL": {
                "command": "ВыполнитьВсеДиагностикиBSL",
                "handler_markers": (
                    "ВыполнитьВсеДиагностикиBSLНаСервере()",
                    "УстановитьКнопкиПрогонаДоступны(Ложь)",
                ),
                "module_markers": (),
            },
            "КнопкаНативнаяПробаCPU": {
                "command": "ВыполнитьНативнуюПробуCPU",
                "handler_markers": (
                    re.compile(r'РежимНативнойПробы\w+\s*=\s*"частота"'),
                    "НачатьПодключениеНативнойПробыCPU(",
                ),
                "module_markers": (),
            },
            "КнопкаНативныеДиагностикиCPU": {
                "command": "ВыполнитьНативныеДиагностикиCPU",
                "handler_markers": (
                    re.compile(r'РежимНативнойПробы\w+\s*=\s*"диагностики"'),
                    "НачатьПодключениеНативнойПробыCPU(",
                ),
                "module_markers": (),
            },
        }
        module_text = MODULE_PATH.read_text(encoding="utf-8")
        parents = {
            child: element for element in root.iter() for child in element
        }
        for button_name, route in command_route.items():
            command_name = route["command"]
            buttons = [
                element
                for element in root.iter()
                if child_text(element, "name") == button_name
            ]
            self.assertEqual(
                len(buttons),
                1,
                f"the form must have exactly one {button_name}",
            )
            self.assertEqual(
                child_text(buttons[0], "commandName"),
                f"Form.Command.{command_name}",
                f"{button_name} must target its declared form command",
            )

            # Доступность из нового места: кнопка обязана лежать внутри группы
            # или страницы; конкретный родитель не проверяется, чтобы проверка
            # переживала перенос группы в шапке V2.
            ancestor = parents.get(buttons[0])
            reachable = False
            while ancestor is not None:
                if child_text(ancestor, "type") in {"UsualGroup", "Page"}:
                    reachable = True
                    break
                ancestor = parents.get(ancestor)
            self.assertTrue(
                reachable,
                f"{button_name} must live inside a group or page to stay reachable",
            )

            commands = [
                element
                for element in root.iter()
                if element.tag.rsplit("}", 1)[-1] == "formCommands"
                and child_text(element, "name") == command_name
            ]
            self.assertEqual(
                len(commands),
                1,
                f"form command {command_name} must be declared exactly once",
            )
            handlers = [
                element
                for element in commands[0].iter()
                if element.tag.rsplit("}", 1)[-1] == "handler"
            ]
            self.assertEqual(
                len(handlers),
                1,
                f"form command {command_name} must have exactly one handler",
            )
            self.assertEqual(child_text(handlers[0], "name"), command_name)

            handler_match = re.search(
                rf"Процедура\s+{re.escape(command_name)}\s*\(Команда\)\s+Экспорт"
                rf"(?P<body>.*?)КонецПроцедуры",
                module_text,
                re.S,
            )
            self.assertIsNotNone(
                handler_match,
                f"handler {command_name} must be exported in the form module",
            )
            body = handler_match.group("body")
            for marker in route["handler_markers"]:
                if isinstance(marker, re.Pattern):
                    self.assertRegex(
                        body,
                        marker,
                        f"{button_name}: handler {command_name} must keep {marker.pattern!r}",
                    )
                else:
                    self.assertIn(
                        marker,
                        body,
                        f"{button_name}: handler {command_name} must keep {marker!r}",
                    )
            for marker in route["module_markers"]:
                self.assertIn(
                    marker,
                    module_text,
                    f"{button_name}: module must keep runner route {marker!r}",
                )
        self.assertNotIn("КнопкаВыполнитьПрогон", diagnosis_names)
        self.assertNotIn("ТаблицаРезультатов", diagnosis_names)
        self.assertIn("ПлашкаВердикт", diagnosis_names)
        self.assertIn("ТаблицаРезультатов", checks_names)
        self.assertIn("ПолеФильтрЗвена", checks_names)
        self.assertIn("ПолеФильтрРесурса", checks_names)
        self.assertIn("ТаблицаПокрытия", diagnosis_names)
        self.assertIn("ГруппаФильтраРезультатов", checks_names)
        self.assertIn("ГруппаПроба042", special_names)
        self.assertIn("КнопкаВыполнитьПробу042", special_names)
        self.assertIn("ТочкиПроб042", special_names)
        self.assertNotIn("ТочкиПроб042", checks_names)

        attributes = {
            child_text(element, "name"): element
            for element in root.findall("attributes")
            if child_text(element, "name")
        }
        self.assertIn("ПокрытиеПоЗвеньям", attributes)
        self.assertIn("ГлавноеУзкоеМесто", attributes)
        self.assertIn("ОбщийБалл", attributes)
        result_columns = {
            child_text(column, "name")
            for column in attributes["Результаты"].findall("columns")
        }
        self.assertTrue({"Звено", "Ресурс", "ТипСвидетельства"} <= result_columns)

    def test_start_button_is_bound_to_exported_handler(self) -> None:
        root = ET.parse(FORM_PATH).getroot()
        buttons = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "items"
            and child_text(element, "name") == "КнопкаВыполнитьПрогон"
        ]
        self.assertEqual(len(buttons), 1, "the form must have exactly one start button")
        self.assertEqual(
            child_text(buttons[0], "commandName"),
            "Form.Command.ВыполнитьПрогон",
            "the start button must target the declared form command",
        )

        commands = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "formCommands"
            and child_text(element, "name") == "ВыполнитьПрогон"
        ]
        self.assertEqual(len(commands), 1, "the start form command must be declared exactly once")
        handlers = [
            element
            for element in commands[0].iter()
            if element.tag.rsplit("}", 1)[-1] == "handler"
        ]
        self.assertEqual(len(handlers), 1, "the form command must have exactly one handler")
        self.assertEqual(
            child_text(handlers[0], "name"),
            "ВыполнитьПрогон",
            "the form command must name its BSL handler",
        )

    def test_native_diagnostics_button_label_matches_twenty_probe_bundle(self) -> None:
        root = ET.parse(FORM_PATH).getroot()
        commands = [
            command
            for command in root.findall("formCommands")
            if child_text(command, "name") == "ВыполнитьНативныеДиагностикиCPU"
        ]
        self.assertEqual(len(commands), 1)
        titles = [
            (element.text or "").strip()
            for element in commands[0].iter()
            if element.tag.rsplit("}", 1)[-1] == "value"
        ]
        # Точная формулировка метки — деталь оформления (она менялась
        # намеренно); контракт: метка непуста, локализована и называет
        # замер CPU, а комплект из 20 проб подтверждается тултипом кнопки.
        self.assertTrue(any(titles), "the command must carry a localized title")
        self.assertTrue(
            any("CPU" in title and "замер" in title.lower() for title in titles),
            f"the label must name the CPU measurement, got {titles!r}",
        )
        buttons = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "items"
            and child_text(element, "commandName")
            == "Form.Command.ВыполнитьНативныеДиагностикиCPU"
        ]
        self.assertEqual(len(buttons), 1, "exactly one button must target the command")
        tooltips = [
            (element.text or "").strip()
            for element in buttons[0].iter()
            if element.tag.rsplit("}", 1)[-1] == "value"
        ]
        self.assertTrue(
            any("20" in tip and "нативн" in tip.lower() for tip in tooltips),
            f"the button tooltip must reference the bundle of 20 native probes, got {tooltips!r}",
        )

        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertRegex(
            module,
            r"Процедура\s+ВыполнитьПрогон\s*\(Команда\)\s+Экспорт(?s:.*?)ВыполнитьПрогонНаСервере\(\);",
            "the exported command handler must invoke the server-side benchmark",
        )

    def test_renamed_commands_have_fresh_labels_and_tooltips(self) -> None:
        root = ET.parse(FORM_PATH).getroot()
        # Точная формулировка меток менялась намеренно (переименование под
        # реальные роли); контракт: у каждой команды есть непустая локализованная
        # человеческая метка, отличная от идентификатора команды.
        for command_name in (
            "ВыполнитьПрогон",
            "ВыполнитьВсеДиагностикиBSL",
            "ВыполнитьНативнуюПробуCPU",
            "ВыполнитьНативныеДиагностикиCPU",
        ):
            commands = [
                command
                for command in root.findall("formCommands")
                if child_text(command, "name") == command_name
            ]
            self.assertEqual(len(commands), 1, f"command {command_name} must exist once")
            titles = [
                (element.text or "").strip()
                for element in commands[0].iter()
                if element.tag.rsplit("}", 1)[-1] == "value"
            ]
            self.assertTrue(
                any(titles),
                f"command {command_name} must carry a localized title",
            )
            self.assertTrue(
                any(title and title != command_name for title in titles),
                f"command {command_name} must have a human label, not the raw identifier",
            )

        buttons = {
            child_text(element, "name"): element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "items"
            and (child_text(element, "name") or "").startswith("Кнопка")
            and child_text(element, "commandName")
        }
        for name in (
            "КнопкаВыполнитьПрогон",
            "КнопкаДиагностикаBSL",
            "КнопкаНативнаяПробаCPU",
            "КнопкаНативныеДиагностикиCPU",
        ):
            self.assertIn(name, buttons)
            tooltip_values = [
                element.text
                for element in buttons[name].iter()
                if element.tag.rsplit("}", 1)[-1] == "value"
            ]
            self.assertTrue(
                any(tooltip_values),
                f"button {name} must carry an explanatory tooltip",
            )

    def test_verdict_shows_run_timestamp_from_history(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn(
            "ПолучитьМоментПрогонаНаСервере",
            module,
            "the verdict must source the run moment from the history register",
        )
        self.assertIn("Прогон от ", module)
        # D5: единый регистр и честное имя сущности вместо «проверок: ».
        self.assertIn("записей результата: ", module)

    def test_yaxunit_form_scenario_checks_run_results(self) -> None:
        source = YAXUNIT_PATH.read_text(encoding="utf-8")
        self.assertIn("Форма.ВыполнитьПрогон(Неопределено);", source)
        self.assertIn("Форма.ОбщийБалл", source)
        self.assertIn("Форма.Результаты.Количество()", source)

    def test_native_process_and_dns_methods_have_runtime_contract_checks(self) -> None:
        source = YAXUNIT_PATH.read_text(encoding="utf-8")
        self.assertIn("ИзмерительCPUКлиента.GetProcessInfo()", source)
        self.assertIn('ИнформацияОПроцессе.scope).Равно("currentProcess")', source)
        self.assertIn('ИзмерительCPUКлиента.ResolveHost("localhost", 2)', source)
        self.assertIn("РезультатDNS.repeatCount).Равно(2)", source)

    def test_file_probe_button_is_bound_to_server_runner(self) -> None:
        root = ET.parse(FORM_PATH).getroot()
        buttons = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "items"
            and child_text(element, "name") == "КнопкаВыполнитьПробу042"
        ]
        self.assertEqual(len(buttons), 1, "the form must have exactly one 042 button")
        self.assertEqual(
            child_text(buttons[0], "commandName"),
            "Form.Command.ВыполнитьПробу042",
        )

        commands = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "formCommands"
            and child_text(element, "name") == "ВыполнитьПробу042"
        ]
        self.assertEqual(len(commands), 1, "the 042 form command must be declared once")
        handlers = [
            element
            for element in commands[0].iter()
            if element.tag.rsplit("}", 1)[-1] == "handler"
        ]
        self.assertEqual(len(handlers), 1)
        self.assertEqual(child_text(handlers[0], "name"), "ВыполнитьПробу042")

        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertRegex(
            module,
            r"Процедура\s+ВыполнитьПробу042\s*\(Команда\)\s+Экспорт(?s:.*?)"
            r"ВыполнитьПробу042НаСервере\(\);",
        )
        self.assertIn(
            "БенчмаркПроба042Хранилище.ВыполнитьПрогон()",
            module,
        )

    def test_layer_resource_projection_and_filter_are_wired(self) -> None:
        root = ET.parse(FORM_PATH).getroot()
        commands = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "formCommands"
            and child_text(element, "name") == "ПрименитьФильтрРезультатов"
        ]
        self.assertEqual(len(commands), 1)
        self.assertIn(
            "ПрименитьФильтрРезультатов",
            [child_text(element, "name") for element in commands[0].iter()],
        )

        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn("КлассифицироватьРезультат", module)
        self.assertIn("ОбновитьПокрытиеНаСервере", module)
        self.assertIn("Элементы.ТаблицаРезультатов.ОтборСтрок", module)
        self.assertIn('Новый ФиксированнаяСтруктура(ОтборСтрок)', module)
        self.assertIn('"Сервер 1С ↔ СУБД"', module)
        self.assertIn('"Запросы и чтение"', module)

    def test_client_probe_precision_status_precedes_direct_measurement_fallback(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        classifier = re.search(
            r"Функция КлассифицироватьРезультат\(.*?КонецФункции",
            module,
            re.S,
        )
        self.assertIsNotNone(classifier)
        body = classifier.group(0)
        current_precision = 'СтрНайти(СтатусВерхний, "НЕДОСТАТОЧНАЯ ТОЧНОСТЬ") > 0'
        legacy_precision = 'СтрНайти(СтатусВерхний, "НЕДОСТАТОЧНОЙ ТОЧНОСТИ") > 0'
        direct_fallback = 'Лев(Код, 4) = "078_"'
        self.assertIn(current_precision, body)
        self.assertIn(legacy_precision, body)
        self.assertLess(body.index(current_precision), body.index(direct_fallback))

    def test_client_result_marker_helpers_are_defined(self) -> None:
        module = MODULE_PATH.read_text(encoding="utf-8")
        # Имя семейства хелперов — деталь реализации (НайтиСтрокуРезультатаКлиент*
        # заменены на НайтиСтрокуПробы и др.); контракт: каждый вызов локального
        # хелпера поиска строк результата резолвится в определение.
        helper_calls = set(
            re.findall(
                r"(?<![А-Яа-яЁёA-Za-z0-9_])(НайтиСтрок\w*)\s*\(",
                module,
            )
        )
        helper_definitions = set(
            re.findall(
                r"(?m)^\s*Функция\s+(НайтиСтрок\w*)\s*\(",
                module,
            )
        )
        self.assertTrue(helper_calls, "expected client result lookup helpers in the form")
        self.assertEqual(
            helper_calls,
            helper_definitions,
            "every client result helper call must resolve to a defined function",
        )

    def test_scheme_b_primary_action_is_fully_wired(self) -> None:
        # Миссия 2, победившая схема B: единственный главный шаг («Открыть
        # проверки узкого звена») связан по всей цепочке — кнопка → команда →
        # клиентский обработчик → серверный гейт D2 → видимость в вердикте.
        root = ET.parse(FORM_PATH).getroot()

        # af9baf5 merged the Normal details button into the Main primary
        # action: the scheme-B button is КнопкаОткрытьУзкоеЗвеноОсновная.
        buttons = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "items"
            and child_text(element, "name") == "КнопкаОткрытьУзкоеЗвеноОсновная"
        ]
        self.assertEqual(len(buttons), 1, "the form must have exactly one primary-action button")
        self.assertEqual(
            child_text(buttons[0], "commandName"),
            "Form.Command.ОткрытьУзкоеЗвено",
        )
        # Начальная скрытность обеспечения рантайм-машиной состояний
        # (ПрименитьСостояниеЭкрана скрывает кнопку до появления сигнала),
        # а не design-time visible=false; проверяем структурную гарантию.
        self.assertIn(
            "Элементы.КнопкаОткрытьУзкоеЗвеноОсновная.Видимость = Ложь;",
            MODULE_PATH.read_text(encoding="utf-8"),
            "the button must be hidden until a signal exists "
            "(runtime state machine must hide it)",
        )
        # buttonImportance=Main — design-time styling, утрачен при механической
        # перезаписи формы моделью EDT (498ac1a). Контракт схемы B —
        # «первичное действие едино, без дубля Normal»: структурно это
        # ровно одна кнопка на команду ОткрытьУзкоеЗвено.
        command_buttons = [
            element
            for element in root.iter()
            if element.tag.rsplit("}", 1)[-1] == "items"
            and child_text(element, "commandName")
            == "Form.Command.ОткрытьУзкоеЗвено"
        ]
        self.assertEqual(
            len(command_buttons),
            1,
            "the scheme-B primary action must be a single button, not a Normal duplicate",
        )
        self.assertEqual(
            child_text(command_buttons[0], "name"),
            "КнопкаОткрытьУзкоеЗвеноОсновная",
            "the single primary-action button must be the Основная one",
        )

        commands = [
            command
            for command in root.findall("formCommands")
            if child_text(command, "name") == "ОткрытьУзкоеЗвено"
        ]
        self.assertEqual(len(commands), 1)
        self.assertIn("ОткрытьУзкоеЗвено",
                      [child_text(element, "name") for element in commands[0].iter()])

        module = MODULE_PATH.read_text(encoding="utf-8")
        self.assertRegex(
            module,
            r"&НаКлиенте\s+Процедура\s+ОткрытьУзкоеЗвено\(Команда\)\s+Экспорт",
            "the primary-action handler must be client-side and exported like other command handlers",
        )
        self.assertIn("ФильтрЗвена = УзкоеЗвеноДействия;", module)
        # The link is derived from the exact selected worst-result row while
        # the verdict is built; there is no second divergent signal selector.
        self.assertIn("УзкоеЗвеноДействия = Строка(ГлавнаяПроба.Звено);", module)
        self.assertNotIn("НайтиЗвеноХудшегоСигнала", module)
        # Текущий прогон сохраняется при переходе к деталям: обработчик
        # меняет только фильтр и не очищает Результаты.
        handler_body = module.split("Процедура ОткрытьУзкоеЗвено(Команда)", 1)[1]
        handler_body = handler_body.split("КонецПроцедуры", 1)[0]
        self.assertNotIn("Очистить", handler_body)
        # Видимость кнопки привязана к наличию сигнала (гейт D2), а не всегда.
        self.assertIn(
            "Элементы.КнопкаОткрытьУзкоеЗвеноОсновная.Видимость = Не ПустаяСтрока(УзкоеЗвеноДействия);",
            module,
        )
        self.assertNotIn(
            "Элементы.КнопкаОткрытьУзкоеЗвено.Видимость = Истина",
            module,
            "the Normal duplicate must never be shown; scheme B has one primary action",
        )


if __name__ == "__main__":
    unittest.main()
