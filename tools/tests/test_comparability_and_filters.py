"""Regression tests for 7-probe core scoring, IB-mode/scale comparability, environment filters, and run notes."""

from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
STORAGE_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"
START_SERVER_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаСтартСервер/Module.bsl"
FORM_MODULE = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
FORM_XML = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"

CORE_PROBES = (
    "BSL_ADAPTIVE_SPEED",
    "MEM_COLLECTION",
    "DB_POINT_QUERY",
    "TX_SPLIT_COMMIT",
    "TX_BATCH_COMMIT",
    "DB_JOIN_SORT",
    "DOC_POSTING",
)


def _extract_proc(text: str, kind: str, name: str) -> str:
    end_kw = "КонецФункции" if kind == "Функция" else "КонецПроцедуры"
    match = re.search(
        rf"(?is){kind}\s+{re.escape(name)}\s*\([^)]*\)(?:\s+Экспорт)?(.*?){end_kw}",
        text,
    )
    if not match:
        raise AssertionError(f"{kind} {name} not found")
    return match.group(1)


class ComparabilityAndFiltersTests(unittest.TestCase):
    def test_utf8_bom_preserved_on_edited_bsl_modules(self):
        for path in (STORAGE_MODULE, START_SERVER_MODULE, FORM_MODULE):
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"Missing UTF-8 BOM in {path}")

    def test_core_seven_probe_scoring_and_partial_run_handling(self):
        storage_text = STORAGE_MODULE.read_text(encoding="utf-8-sig")
        start_srv_text = START_SERVER_MODULE.read_text(encoding="utf-8-sig")

        core_body = _extract_proc(storage_text, "Функция", "ЭтоКодЯдраСкорости")
        for code in CORE_PROBES:
            self.assertIn(f'"{code}"', core_body)
        for diag_code in ("CPU_HASH_SHA256", "DB_INDEX_SCAN", "MEM_GC_PRESSURE"):
            self.assertNotIn(f'"{diag_code}"', core_body)

        model_body = _extract_proc(storage_text, "Функция", "СформироватьМодельИсторииСтарта")
        self.assertIn("ЯдроПроб >= 7", model_body)
        self.assertIn('ИндексТекст = "— (" + Строка(ЯдроПроб) + "/7)"', model_body)
        self.assertIn('ПрофильТекст = "Частич. " + Строка(ЯдроПроб) + "/7"', model_body)

        layers_body = _extract_proc(start_srv_text, "Функция", "РассчитатьОценкиСлоевНаСервере")
        self.assertIn("БенчмаркХранилищеПрогонов.ЭтоКодЯдраСкорости", layers_body)
        self.assertIn('"/7)"', layers_body)

    def test_ib_mode_and_scale_comparability_guards_every_surface(self):
        storage_text = STORAGE_MODULE.read_text(encoding="utf-8-sig")
        start_srv_text = START_SERVER_MODULE.read_text(encoding="utf-8-sig")
        form_text = FORM_MODULE.read_text(encoding="utf-8-sig")

        cmp_body = _extract_proc(storage_text, "Функция", "ОценитьСопоставимостьПрогонов")
        self.assertIn("НормализоватьРежимИБ", cmp_body)
        self.assertIn("Файловая ≠ К/С", cmp_body)
        self.assertIn("Масштаб ", cmp_body)

        model_body = _extract_proc(storage_text, "Функция", "СформироватьМодельИсторииСтарта")
        self.assertIn("ОценитьСопоставимостьПрогонов", model_body)

        route_cmp_body = _extract_proc(start_srv_text, "Функция", "СравненияИзмеренийКЭталону")
        self.assertIn("ОценитьСопоставимостьПрогонов", route_cmp_body)
        self.assertIn("Несопоставимо (", route_cmp_body)

        table_cmp_body = _extract_proc(start_srv_text, "Функция", "СтрокиСравненияЭталонаНаСервере")
        self.assertIn("ОценитьСопоставимостьПрогонов", table_cmp_body)
        self.assertIn("Несопоставимо (", table_cmp_body)

        rules_body = _extract_proc(start_srv_text, "Функция", "ПравилаОформленияИсторииСтарта")
        self.assertIn("Несопостав", rules_body)
        self.assertIn("неполн", rules_body)
        self.assertIn("180, 83, 9", rules_body)

        client_cmp_body = _extract_proc(form_text, "Функция", "СопоставимостьСтрокИсторииНаКлиенте")
        self.assertIn("Файловая ≠ К/С", client_cmp_body)
        self.assertIn("Масштаб ", client_cmp_body)
        self.assertIn("Несопоставимо:", client_cmp_body)

        block_body = _extract_proc(form_text, "Процедура", "ОбновитьБлокСравненияСтартаПоСтроке")
        self.assertIn("СопоставимостьСтрокИсторииНаКлиенте", block_body)
        self.assertIn('Элементы.ЗаголовокСравненияСтарта.Заголовок = "⚠ " + Сопоставимость.Причина;', block_body)
        self.assertIn("несопоставимо (", block_body)

    def test_environment_filters_and_file_ib_profile_labels(self):
        storage_text = STORAGE_MODULE.read_text(encoding="utf-8-sig")
        form_text = FORM_MODULE.read_text(encoding="utf-8-sig")

        init_body = _extract_proc(form_text, "Процедура", "ИнициализироватьСпискиФильтров")
        self.assertIn('ЭтоФайловаяИБ = (РежимИБФормы = "Файловый")', init_body)
        self.assertIn("Если ЭтоФайловаяИБ Тогда", init_body)
        self.assertIn("только К/С — недоступно в файловой", init_body)
        self.assertGreaterEqual(init_body.count('"guest-posting"'), 2)
        self.assertGreaterEqual(init_body.count('"guest-mixed"'), 2)
        self.assertIn('Элементы.ПолеСтартФильтрСреда.СписокВыбора.Добавить("Текущая"', init_body)
        self.assertIn('Элементы.ПолеСтартФильтрСреда.СписокВыбора.Добавить("Все"', init_body)
        self.assertIn('Элементы.ПолеСтартФильтрТипаПрогонов.СписокВыбора.Добавить("ПолныеИБазовые"', init_body)
        self.assertIn('Элементы.ПолеСтартФильтрТипаПрогонов.СписокВыбора.Добавить("Нагрузка"', init_body)
        self.assertIn('Элементы.ПолеСтартФильтрТипаПрогонов.СписокВыбора.Добавить("Частичные"', init_body)

        history_body = _extract_proc(storage_text, "Функция", "ПолучитьИсториюПрогоновДляСтарта")
        self.assertIn("ПервыйВстроенныйСовместимыйИД", history_body)
        self.assertIn("ФильтрРежимИБ", history_body)

        fill_body = _extract_proc(form_text, "Процедура", "ЗаполнитьИсториюИЭталоныНаСервере")
        self.assertIn("СтартФильтрСреда", fill_body)
        self.assertIn("СтартФильтрТипаПрогонов", fill_body)

        change_body = _extract_proc(form_text, "Процедура", "СтартФильтрыИсторииПриИзменении")
        self.assertIn("ЗаполнитьИсториюИЭталоныНаСервере", change_body)

    def test_run_note_tagging_wiring_and_form_xml_contract(self):
        form_text = FORM_MODULE.read_text(encoding="utf-8-sig")

        note_cmd_body = _extract_proc(form_text, "Процедура", "УстановитьЗаметкуПрогона")
        self.assertIn('ТекСтрока.ТипПрогона = "Эталон"', note_cmd_body)
        self.assertIn("__CURRENT_STAND__", note_cmd_body)
        self.assertIn('ПоказатьВводСтроки(Оповещение', note_cmd_body)

        after_body = _extract_proc(form_text, "Процедура", "ЗаметкаПрогонаПослеВвода")
        self.assertIn("СохранитьЗаметкуПрогонаБезКонтекста", after_body)

        save_body = _extract_proc(form_text, "Функция", "СохранитьЗаметкуПрогонаБезКонтекста")
        self.assertIn("БенчмаркХранилищеПрогонов.ОбновитьОписаниеПрогона", save_body)

        tree = ET.parse(FORM_XML)
        root = tree.getroot()
        xml_text = FORM_XML.read_text(encoding="utf-8")

        for name in (
            "ГруппаФильтрыИсторииСтарта",
            "ПолеСтартФильтрСреда",
            "ПолеСтартФильтрТипаПрогонов",
            "ТаблицаСтартИсторияКонтекстноеМенюЗаметкаПрогона",
            "УстановитьЗаметкуПрогона",
            "СтартФильтрСреда",
            "СтартФильтрТипаПрогонов",
            "СтартФильтрыИсторииПриИзменении",
        ):
            self.assertIn(f"<name>{name}</name>", xml_text if name != "СтартФильтрыИсторииПриИзменении" else xml_text.replace(f">{name}<", f"<name>{name}</name>"))

        # Check new СтартИстория columns exist
        history_attr = None
        for attr in root.findall("attributes"):
            if attr.findtext("name") == "СтартИстория":
                history_attr = attr
                break
        self.assertIsNotNone(history_attr, "СтартИстория attribute not found")
        col_names = {c.findtext("name") for c in history_attr.findall("columns")}
        for col in ("РежимИБ", "МасштабЧисло", "ЯдроПроб", "ТипПрогона"):
            self.assertIn(col, col_names)

        # Ensure Form.form IDs remain unique within items, attributes, and commands
        item_ids = []

        def collect_item_ids(node):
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

        collect_item_ids(root)
        self.assertEqual(len(item_ids), len(set(item_ids)), "Duplicate item IDs in Form.form")

        attr_ids = [a.findtext("id").strip() for a in root.findall("attributes") if a.findtext("id")]
        self.assertEqual(len(attr_ids), len(set(attr_ids)), "Duplicate attribute IDs in Form.form")

        cmd_ids = [c.findtext("id").strip() for c in root.findall("formCommands") if c.findtext("id")]
        self.assertEqual(len(cmd_ids), len(set(cmd_ids)), "Duplicate command IDs in Form.form")


if __name__ == "__main__":
    unittest.main()
