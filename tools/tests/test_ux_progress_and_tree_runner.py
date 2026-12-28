"""Regression tests for File IB profile visibility, live progress bar/ticker, route tree clarity, and single/group test runner."""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
FORM_XML = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
FORM_BSL = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
BG_BSL = ROOT / "edt/benchmark/src/CommonModules/БенчмаркЗапускФоновыеЗадания/Module.bsl"
ROUTE_SRV_BSL = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаМаршрутСервер/Module.bsl"


def _find_by_name(root: ET.Element, tag: str, name: str) -> ET.Element | None:
    for el in root.iter(tag):
        if el.findtext("name") == name:
            return el
    return None


def _extract_proc(text: str, kind: str, name: str) -> str:
    end_kw = "КонецФункции" if kind == "Функция" else "КонецПроцедуры"
    match = re.search(
        rf"(?is){kind}\s+{re.escape(name)}\s*\([^)]*\)(?:\s+Экспорт)?(.*?){end_kw}",
        text,
    )
    if not match:
        raise AssertionError(f"{kind} {name} not found")
    return match.group(1)


class UxProgressAndTreeRunnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = ET.parse(FORM_XML).getroot()
        cls.form_bsl = FORM_BSL.read_text(encoding="utf-8-sig")
        cls.bg_bsl = BG_BSL.read_text(encoding="utf-8-sig")
        cls.route_srv_bsl = ROUTE_SRV_BSL.read_text(encoding="utf-8-sig")

    def test_utf8_bom_preserved_on_all_modified_bsl_files(self) -> None:
        for path in (FORM_BSL, BG_BSL, ROUTE_SRV_BSL):
            self.assertTrue(
                path.read_bytes().startswith(b"\xef\xbb\xbf"),
                f"Missing UTF-8 BOM: {path}",
            )

    def test_file_ib_dropdown_keeps_all_four_profiles_with_clear_hints(self) -> None:
        init_body = _extract_proc(self.form_bsl, "Процедура", "ИнициализироватьСпискиФильтров")
        self.assertIn("Если ЭтоФайловаяИБ Тогда", init_body)
        self.assertIn("только К/С — недоступно в файловой", init_body)
        for code in ("guest-fast-single", "guest-full-single", "guest-posting", "guest-mixed"):
            self.assertIn(f'"{code}"', init_body)

        change_body = _extract_proc(self.form_bsl, "Процедура", "ПолеГостьКодПрофиляПриИзменении")
        self.assertIn("Профиль недоступен в текущей базе", change_body)
        self.assertIn("Новый Цвет(180, 83, 9)", change_body)

    def test_live_progress_banner_with_progressbar_and_backend_test_ticker(self) -> None:
        banner = _find_by_name(self.root, "items", "ГруппаЖивойПрогрессПрогона")
        self.assertIsNotNone(banner)
        self.assertEqual(banner.findtext("visible"), "false")

        pb = _find_by_name(banner, "items", "ИндикаторПрогрессаПрогона")
        self.assertIsNotNone(pb)
        self.assertEqual(pb.findtext("type"), "ProgressBarField")
        self.assertEqual(pb.findtext("dataPath/segments"), "ПроцентПрогрессаПрогона")
        self.assertEqual(pb.findtext("extInfo/minValue"), "0")
        self.assertEqual(pb.findtext("extInfo/maxValue"), "100")
        self.assertEqual(pb.findtext("extInfo/showPercent"), "true")

        for label_name in (
            "ПолеЖивойПрогрессЗаголовок",
            "ПолеЖивойПрогрессТекущийТест",
            "ПолеЖивойПрогрессВыполнено",
        ):
            self.assertIsNotNone(_find_by_name(banner, "items", label_name))

        pct_attr = _find_by_name(self.root, "attributes", "ПроцентПрогрессаПрогона")
        self.assertIsNotNone(pct_attr)
        self.assertEqual(pct_attr.findtext("valueType/types"), "Number")

        live_body = _extract_proc(self.form_bsl, "Процедура", "ОбновитьЖивойПрогрессНаКлиенте")
        for spinner in ("◐", "◓", "◑", "◒"):
            self.assertIn(f'"{spinner}"', live_body)
        self.assertIn("ПроцентПрогрессаПрогона = Процент;", live_body)
        self.assertIn("Сейчас тестируется:", live_body)
        self.assertIn("осталось:", live_body)
        self.assertIn("с до конца)", live_body)
        self.assertIn("Уже готово:", live_body)

        bg_progress_body = _extract_proc(self.bg_bsl, "Функция", "ПолучитьПрогрессПрогона")
        self.assertIn("Прогон.Дата КАК Дата", bg_progress_body)
        self.assertIn("ЗаполнитьДеталиПрогрессаПрогона(", bg_progress_body)

        bg_details_body = _extract_proc(self.bg_bsl, "Процедура", "ЗаполнитьДеталиПрогрессаПрогона")
        for field in (
            "ТекущийКодТеста",
            "ТекущийТестНазвание",
            "ТекущийТестОписание",
            "ПоследниеГотовыеСтрока",
            "ПрошлоСекунд",
            "ПроцентВыполнения",
        ):
            self.assertIn(f'"{field}"', bg_details_body)

    def test_route_tree_separates_visible_status_column_and_numeric_measurement(self) -> None:
        tree = _find_by_name(self.root, "items", "ДеревоМаршрута")
        self.assertIsNotNone(tree)

        status_col = _find_by_name(tree, "items", "МаршрутРезультат")
        self.assertIsNotNone(status_col)
        self.assertEqual(status_col.findtext("visible"), "true")
        self.assertEqual(status_col.findtext("dataPath/segments"), "МаршрутДерево.СтатусОтображение")

        meas_col = _find_by_name(tree, "items", "МаршрутЗначениеФактаПоле")
        self.assertIsNotNone(meas_col)
        self.assertEqual(meas_col.findtext("title/value"), "Измерение")
        self.assertEqual(meas_col.findtext("dataPath/segments"), "МаршрутДерево.ЗамерИлиСтатус")
        self.assertGreaterEqual(int(meas_col.findtext("extInfo/width")), 12)

        summary_label = _find_by_name(self.root, "items", "ПолеСводкаСостоянияДерева")
        self.assertIsNotNone(summary_label)

        tree_attr = _find_by_name(self.root, "attributes", "МаршрутДерево")
        col_names = {c.findtext("name") for c in tree_attr.findall("columns")}
        self.assertIn("СтатусОтображение", col_names)

        fmt_body = _extract_proc(self.form_bsl, "Функция", "ФорматироватьСтатусЛистаДереваНаСервере")
        for badge in (
            "✓ Пройден",
            "▲ Медленнее нормы",
            "⚠ Внимание",
            "✗ Ошибка",
            "⊘ Только К/С",
            "⊘ Внешний агент",
            "● Можно запустить",
            "○ Не запускался",
        ):
            self.assertIn(badge, fmt_body)

        cond_body = _extract_proc(self.form_bsl, "Процедура", "НастроитьУсловноеОформлениеДереваМаршрутаНаСервере")
        self.assertIn("МаршрутРезультат", cond_body)
        self.assertIn("МаршрутДерево.СтатусОтображение", cond_body)

        metrics_body = _extract_proc(self.route_srv_bsl, "Функция", "СобратьМетрикиУзлаМаршрута")
        self.assertIn("ВРег(СокрЛП(Строка(КодПробыУзла)))", metrics_body)
        self.assertIn("ЗначениеФакта >= 0", metrics_body)

    def test_single_and_group_nested_test_runner_wired_in_toolbar_and_context_menu(self) -> None:
        toolbar_btn = _find_by_name(self.root, "items", "КнопкаЗапуститьВыбранныйТест")
        self.assertIsNotNone(toolbar_btn)
        self.assertEqual(toolbar_btn.findtext("commandName"), "Form.Command.ЗапуститьВыбранныйТестИзДерева")

        ctx_btn = _find_by_name(self.root, "items", "ДеревоМаршрутаКонтекстноеМенюЗапуститьТест")
        self.assertIsNotNone(ctx_btn)
        self.assertEqual(ctx_btn.findtext("commandName"), "Form.Command.ЗапуститьВыбранныйТестИзДерева")

        cmd = _find_by_name(self.root, "formCommands", "ЗапуститьВыбранныйТестИзДерева")
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.findtext("action/handler/name"), "ЗапуститьВыбранныйТестИзДерева")

        run_body = _extract_proc(self.form_bsl, "Процедура", "ЗапуститьВыбранныйТестИзДерева")
        self.assertIn("СобратьКодыЗапускаУзлаНаКлиенте(", run_body)
        self.assertIn("ЗапуститьВыбранныеТестыНаСервере(", run_body)
        self.assertIn("ОбновитьЖивойПрогрессНаКлиенте(", run_body)
        self.assertIn("СкрытьЖивойПрогрессНаКлиенте()", run_body)

        srv_body = _extract_proc(self.form_bsl, "Функция", "ЗапуститьВыбранныеТестыНаСервере")
        self.assertIn("БенчмаркТестыПодсистем.ВыполнитьПакетПоКодам(", srv_body)
        self.assertIn("БенчмаркТестыБазовые.Проба026_СкоростьBSL()", srv_body)
        self.assertIn("БенчмаркДиспетчерТестов.ВыполнитьПробу(", srv_body)

    def test_form_xml_ids_are_unique(self) -> None:
        item_ids = []

        def collect_item_ids(node: ET.Element) -> None:
            for ch in node:
                if ch.tag in (
                    "items",
                    "extendedTooltip",
                    "contextMenu",
                    "autoCommandBar",
                    "searchStringAddition",
                    "viewStatusAddition",
                    "searchControlAddition",
                ):
                    id_val = ch.findtext("id")
                    if id_val:
                        item_ids.append(id_val.strip())
                    collect_item_ids(ch)

        collect_item_ids(self.root)
        self.assertEqual(len(item_ids), len(set(item_ids)), "Duplicate item IDs in Form.form")

        attr_ids = [a.findtext("id").strip() for a in self.root.findall("attributes") if a.findtext("id")]
        self.assertEqual(len(attr_ids), len(set(attr_ids)), "Duplicate attribute IDs in Form.form")

        cmd_ids = [c.findtext("id").strip() for c in self.root.findall("formCommands") if c.findtext("id")]
        self.assertEqual(len(cmd_ids), len(set(cmd_ids)), "Duplicate command IDs in Form.form")


if __name__ == "__main__":
    unittest.main()
