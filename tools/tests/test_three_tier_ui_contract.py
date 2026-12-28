"""Contract tests for issue #197: three-tier UI and contextual probes.

Source contracts (no line-count pins):
- single tier vocabulary on all three tabs, no legacy "Сервер приложений";
- no probe-run buttons inside ГруппаДополнительныеЗамеры («Паспорт среды»);
- extended tooltips of native CPU buttons name client + 1C server
  and state that the DBMS host CPU is not measured;
- three separate empty-branch statuses
  (Вне профиля / Только клиент-сервер / Недоступно из 1С) in modules.
"""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

from form_helpers import find_form_element


ROOT = Path(__file__).resolve().parents[2]
FORM_XML = (
    ROOT
    / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
)
FORM_BSL = FORM_XML.with_name("Module.bsl")
START_SERVER = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаСтартСервер/Module.bsl"
)
PRESENTATION = (
    ROOT
    / "edt/benchmark/src/CommonModules/БенчмаркФормаПредставлениеКлиентСервер/Module.bsl"
)
CATALOG = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркКаталогДиагностики/Module.bsl"
)
ROUTE = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркМаршрутДиагностики/Module.bsl"
)
MENU = (
    ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаМаршрутСервер/Module.bsl"
)

PAGE_NAMES = ("СтраницаСтарт", "СтраницаДиагноз", "СтраницаСравнение")
UNIFIED_START_LABELS = (
    "Сервер 1С · ЦП (код 1С)",
    "Сервер 1С · Память",
    "Сервер 1С ↔ СУБД · Запросы",
    "Сервер 1С ↔ СУБД · Транзакции",
    "Сервер 1С · Диск (файлы)",
    "Клиент ↔ Сервер · Сеть",
)
LEGACY_LAYER_LITERALS = (
    '"Код 1С (ЦП)"',
    '"Память (коллекции)"',
    '"Запросы СУБД"',
    '"Транзакции СУБД"',
    '"Диск (файлы)"',
    '"Клиент / Сеть"',
)
EMPTY_BRANCH_STATUSES = ("Вне профиля", "Только клиент-сервер", "Недоступно из 1С")
EMPTY_BRANCH_REMARKS = (
    "тест можно запустить из карточки",
    "в файловой ИБ недоступно",
    "нужен внешний агент ОС/СУБД/гипервизора",
)
BUTTON_TYPES = {"Button", "UsualButton", "CheckBox", "RadioButton"}
XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _title(elem) -> str:
    if elem is None:
        return ""
    value = elem.find("title/value")
    return (value.text or "") if value is not None else ""


def _descendants(elem):
    return [item for item in elem.iter() if item is not elem]


def _is_button_element(elem) -> bool:
    if elem.find("commandName") is not None:
        return True
    if (elem.findtext("type") or "") in BUTTON_TYPES:
        return True
    xsi_type = elem.get(XSI_TYPE) or ""
    return xsi_type.endswith(":Button") or xsi_type.endswith("Button")


def _callable_body(module: str, kind: str, name: str) -> str:
    end_kw = "КонецФункции" if kind == "Функция" else "КонецПроцедуры"
    pattern = rf"(?is){kind}\s+{re.escape(name)}\s*\(.*?\n{end_kw}"
    match = re.search(pattern, module)
    assert match is not None, f"не найден блок {kind} {name}"
    return match.group(0)


class ThreeTierUiContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.form_text = _source(FORM_XML)
        cls.form_root = ET.fromstring(cls.form_text)
        cls.form_bsl = _source(FORM_BSL)
        cls.start_server = _source(START_SERVER)
        cls.presentation = _source(PRESENTATION)
        cls.catalog = _source(CATALOG)
        cls.route = _source(ROUTE)
        cls.menu = _source(MENU)

    # ------------------------------------------------------------------
    # 1. Unified tier vocabulary on all three tabs
    # ------------------------------------------------------------------
    def test_no_legacy_server_app_tier_on_any_tab(self):
        for page_name in PAGE_NAMES:
            page = find_form_element(self.form_root, page_name)
            self.assertIsNotNone(page, f"нет вкладки {page_name}")
            page_text = " ".join((item.text or "") for item in page.iter())
            self.assertNotIn(
                "Сервер приложений",
                page_text,
                f"устаревшее звено на вкладке {page_name}",
            )
        for name, text in (
            ("Form.form", self.form_text),
            ("Форма/Module.bsl", self.form_bsl),
            ("БенчмаркФормаСтартСервер", self.start_server),
            ("БенчмаркФормаПредставлениеКлиентСервер", self.presentation),
        ):
            self.assertNotIn(
                "Сервер приложений",
                text,
                f"устаревшее звено в {name}",
            )

    def test_unified_tier_labels_in_form_and_start_server(self):
        for label in UNIFIED_START_LABELS:
            self.assertIn(label, self.form_bsl, f"нет звена {label!r} в Form/Module.bsl")
        for label in ("Сервер 1С ↔ СУБД", "Клиент ↔ Сервер", "Сервер 1С"):
            self.assertIn(
                label,
                self.start_server,
                f"нет звена {label!r} в БенчмаркФормаСтартСервер",
            )
        for label in ("Сервер 1С ↔ СУБД", "Сервер 1С"):
            self.assertIn(
                label,
                self.presentation,
                f"нет звена {label!r} в БенчмаркФормаПредставлениеКлиентСервер",
            )
        for legacy in LEGACY_LAYER_LITERALS:
            self.assertNotIn(legacy, self.form_bsl, f"старая подпись {legacy} в Form/Module.bsl")
            self.assertNotIn(legacy, self.start_server, f"старая подпись {legacy} в СтартСервер")

    # ------------------------------------------------------------------
    # 2. «Паспорт среды» has no probe-run buttons
    # ------------------------------------------------------------------
    def test_passport_group_has_no_probe_run_buttons(self):
        group = find_form_element(self.form_root, "ГруппаДополнительныеЗамеры")
        self.assertIsNotNone(group, "нет группы ГруппаДополнительныеЗамеры")
        self.assertEqual(_title(group), "Паспорт среды")

        descendants = _descendants(group)
        offenders = [
            item.findtext("name") or item.tag
            for item in descendants
            if _is_button_element(item)
        ]
        self.assertEqual(
            offenders,
            [],
            f"кнопки запуска внутри «Паспорта среды»: {offenders}",
        )
        self.assertFalse(
            any(item.find("commandName") is not None for item in descendants),
            "внутри «Паспорта среды» осталась привязка к команде",
        )
        names = {
            item.findtext("name")
            for item in descendants
            if item.find("name") is not None
        }
        self.assertIn("ПаспортСреды", names)
        self.assertIn("ПаспортСистемыТекст", names)

    def test_probe_buttons_live_outside_passport_group(self):
        group = find_form_element(self.form_root, "ГруппаДополнительныеЗамеры")
        group_ids = {id(item) for item in group.iter()}
        for button_name, command in (
            ("КнопкаДиагностикаBSL", "Form.Command.ВыполнитьВсеДиагностикиBSL"),
            ("КнопкаНативнаяПробаCPU", "Form.Command.ВыполнитьНативнуюПробуCPU"),
            ("КнопкаНативныеДиагностикиCPU", "Form.Command.ВыполнитьНативныеДиагностикиCPU"),
        ):
            button = find_form_element(self.form_root, button_name)
            self.assertIsNotNone(button, f"нет кнопки {button_name}")
            self.assertNotIn(
                id(button),
                group_ids,
                f"{button_name} всё ещё внутри «Паспорта среды»",
            )
            self.assertEqual(button.findtext("commandName"), command)

    # ------------------------------------------------------------------
    # 3. Native CPU button titles and extended tooltips
    # ------------------------------------------------------------------
    def test_native_cpu_button_titles_and_extended_tooltips(self):
        probe_tip = _title(
            find_form_element(self.form_root, "КнопкаНативнаяПробаCPUРасширеннаяПодсказка")
        )
        extended_tip = _title(
            find_form_element(self.form_root, "КнопкаНативныеДиагностикиCPUРасширеннаяПодсказка")
        )
        self.assertTrue(probe_tip, "нет расширенной подсказки однократной пробы CPU")
        self.assertTrue(extended_tip, "нет расширенной подсказки 20 замеров CPU")

        for tip in (probe_tip, extended_tip):
            self.assertIn("на клиенте", tip)
            self.assertIn("сервер", tip)
            self.assertIn("1С", tip)
            self.assertIn("Процессор сервера СУБД не измеряется", tip)
            self.assertNotIn("Результаты видит только сервер 1С", tip)

        self.assertIn("рабочем процессе сервера 1С", probe_tip)
        self.assertIn("не входит в общий индекс", probe_tip)

        self.assertIn("20 аппаратных тестов процессора на клиенте и 20 на сервере 1С", extended_tip)
        self.assertIn("до 40 строк", extended_tip)
        self.assertIn("В файловой ИБ", extended_tip)

        self.assertEqual(
            _title(find_form_element(self.form_root, "КнопкаНативнаяПробаCPU")),
            "Частота процессора: клиент + сервер 1С",
        )
        self.assertEqual(
            _title(find_form_element(self.form_root, "КнопкаНативныеДиагностикиCPU")),
            "20 тестов процессора: клиент + сервер 1С",
        )
        for command_name, expected_title in (
            ("ВыполнитьНативнуюПробуCPU", "Частота процессора: клиент + сервер 1С"),
            ("ВыполнитьНативныеДиагностикиCPU", "20 тестов процессора: клиент + сервер 1С"),
        ):
            command = find_form_element(self.form_root, command_name)
            self.assertIsNotNone(command, f"нет Form.Command.{command_name}")
            self.assertEqual(_title(command), expected_title)

        self.assertNotIn("Результаты видит только сервер 1С", self.form_text)
        self.assertNotIn("Результаты видит только сервер 1С", self.form_bsl)

    # ------------------------------------------------------------------
    # 4. Three separate empty-branch statuses
    # ------------------------------------------------------------------
    def test_three_empty_branch_statuses_in_catalog_route_and_menu(self):
        for name, module in (
            ("БенчмаркКаталогДиагностики", self.catalog),
            ("БенчмаркМаршрутДиагностики", self.route),
            ("БенчмаркФормаМаршрутСервер", self.menu),
        ):
            for status in EMPTY_BRANCH_STATUSES:
                self.assertIn(
                    status,
                    module,
                    f"нет статуса {status!r} в {name}",
                )
            for remark in EMPTY_BRANCH_REMARKS:
                self.assertIn(
                    remark,
                    module,
                    f"нет ремарки {remark!r} в {name}",
                )

        mapping = _callable_body(self.menu, "Функция", "МаршрутПометкаПустойВетки")
        for status in EMPTY_BRANCH_STATUSES:
            self.assertIn(f'Возврат "{status}"', mapping, f"нет возврата {status!r}")
        remarks = _callable_body(self.menu, "Функция", "МаршрутРемаркаПустойВетки")
        for remark in EMPTY_BRANCH_REMARKS:
            self.assertIn(remark, remarks, f"нет ремарки {remark!r}")

        self.assertIn(
            "СтрокаУзла.ПометкаПустойВетки = Данные.ПометкаПустойВетки",
            self.form_bsl,
        )
        self.assertIn(
            "СтрокаУзла.РемаркаДоступности = Данные.РемаркаДоступности",
            self.form_bsl,
        )
        self.assertIn("РемаркаДоступности", self.presentation)
        self.assertIn("ПометкаПустойВетки", self.presentation)


if __name__ == "__main__":
    unittest.main()
