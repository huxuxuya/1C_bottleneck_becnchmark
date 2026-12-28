from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET
from PIL import Image

from form_helpers import (
    collect_direct_ids,
    collect_item_ids,
    direct_item_names,
    find_duplicate_ids,
    find_form_element,
)


ROOT = Path(__file__).resolve().parents[2]
ENV_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркВозможностиСреды/Module.bsl"
CLI_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркКонсольныйЗапускВызовСервера/Module.bsl"
APP_MODULE = ROOT / "edt/benchmark/src/Configuration/ManagedApplicationModule.bsl"
FORM_XML = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
FORM_BSL = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
PRESENTATION_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаПредставлениеКлиентСервер/Module.bsl"
CONFIG_MDO = ROOT / "edt/benchmark/src/Configuration/Configuration.mdo"
PICTURES_DIR = ROOT / "edt/benchmark/src/CommonPictures"
SYSINFO_CPP = ROOT / "native/cpu-frequency/src/system_info.cpp"
DIAG_CPP = ROOT / "native/cpu-frequency/src/diagnostics.cpp"

EXPECTED_PICTURES = [
    "БенчмаркТопологияФайловая",
    "БенчмаркТопологияОдинУзел",
    "БенчмаркТопологияКС_Б",
    "БенчмаркТопологияК_СБ",
    "БенчмаркТопологияКБ_С",
    "БенчмаркТопологияТриУзла",
    "БенчмаркТопологияКС_БНеизв",
    "БенчмаркТопологияНеОпределена",
]


class StandTopologyTests(unittest.TestCase):
    def test_topology_exports_and_cases(self):
        text = ENV_MODULE.read_text(encoding="utf-8")
        self.assertEqual(text.count("Функция НормализоватьХост("), 1)
        self.assertEqual(text.count("Функция СравнитьХосты("), 1)
        self.assertEqual(text.count("Функция ПостроитьТопологиюСтенда("), 1)
        self.assertNotIn("НормализованныйХост(ХостБ)", text)
        for key in ("file", "one_host", "cs_db", "c_sdb", "cdb_s", "three_hosts", "cs_db_unknown", "unknown"):
            self.assertIn(f'"{key}"', text)
        self.assertIn("ЭтоLoopbackХост", text)

    def test_topology_pictures_valid_and_registered(self):
        config_text = CONFIG_MDO.read_text(encoding="utf-8")
        for name in EXPECTED_PICTURES:
            self.assertIn(f"CommonPicture.{name}", config_text)
            pic_path = PICTURES_DIR / name / "Picture.png"
            mdo_path = PICTURES_DIR / name / f"{name}.mdo"
            self.assertTrue(pic_path.is_file(), f"Missing PNG: {pic_path}")
            self.assertTrue(mdo_path.is_file(), f"Missing MDO: {mdo_path}")
            with Image.open(pic_path) as img:
                self.assertEqual(img.size, (240, 64))
                self.assertEqual(img.mode, "RGBA")
                self.assertEqual(img.getpixel((0, 0))[3], 0)

    def test_windows_core_count_cpp_fix(self):
        for cpp in (SYSINFO_CPP, DIAG_CPP):
            text = cpp.read_text(encoding="utf-8")
            self.assertNotRegex(
                text,
                r"offset\s*\+\s*sizeof\s*\(\s*SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX\s*\)\s*<=",
            )
            self.assertRegex(
                text,
                r"sizeof\s*\(\s*LOGICAL_PROCESSOR_RELATIONSHIP\s*\)\s*\+\s*sizeof\s*\(\s*DWORD\s*\)",
            )
            self.assertRegex(text, r"offset\s*\+=\s*\w+->Size\s*;")

    def test_ram_unit_fix_and_hostname_in_json_passports(self):
        for path in (CLI_MODULE, APP_MODULE):
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"Missing UTF-8 BOM: {path}")
            text = raw.decode("utf-8-sig")
            self.assertNotIn("ОперативнаяПамять / (1024 * 1024)", text)
            self.assertIn('"hostname"', text)
            self.assertIn("ИмяКомпьютера()", text)

    def test_form_has_labeled_schematic_formatted_fields_and_no_dup_ids(self):
        text = FORM_XML.read_text(encoding="utf-8")
        root = ET.fromstring(text)
        for name in (
            "ГруппаСтендСодержимое",
            "ИллюстрацияТопологииСтенда",
            "ГруппаСтендХосты",
            "ГруппаСтендХост1",
            "ГруппаСтендХост2",
            "ГруппаСтендХост3",
            "СтендХост1Поле",
            "СтендХост2Поле",
            "СтендХост3Поле",
            "СтендХост1Текст",
            "СтендХост2Текст",
            "СтендХост3Текст",
            "СтартКлиентХост",
        ):
            self.assertIsNotNone(find_form_element(root, name), f"Missing element: {name}")

        content_group = find_form_element(root, "ГруппаСтендСодержимое")
        self.assertIsNotNone(content_group)
        siblings = direct_item_names(content_group)
        self.assertIn("ГруппаСтендХосты", siblings)
        self.assertIn("ИллюстрацияТопологииСтенда", siblings)
        # In the current 58/46 grid layout (7b5d506), topology diagram follows host text.
        self.assertLess(
            siblings.index("ГруппаСтендХосты"),
            siblings.index("ИллюстрацияТопологииСтенда"),
        )

        self.assertEqual(find_duplicate_ids(collect_item_ids(root)), {}, "Duplicate element IDs in Form.form <items>")
        for section in ("attributes", "formCommands"):
            self.assertEqual(
                find_duplicate_ids(collect_direct_ids(root, section)),
                {},
                f"Duplicate IDs in Form.form <{section}>",
            )

        table = find_form_element(root, "ТаблицаСтартСтенд")
        self.assertIsNotNone(table)
        vis = table.find("visible")
        self.assertTrue(vis is None or vis.text == "false")

    def test_form_module_bom_and_formatted_string(self):
        raw = FORM_BSL.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "Missing UTF-8 BOM on form Module.bsl")
        text = raw.decode("utf-8-sig")
        self.assertIn("КартинкаТопологииСтенда(", text)
        self.assertIn("СформироватьЗаголовокСлотаСтарта(", text)
        pres_text = PRESENTATION_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("ФизическихЯдер * 2", pres_text)

        start_srv_bsl = (
            Path(__file__).resolve().parents[2]
            / "edt/benchmark/src/CommonModules/БенчмаркФормаСтартСервер/Module.bsl"
        )
        srv_raw = start_srv_bsl.read_bytes()
        self.assertTrue(srv_raw.startswith(b"\xef\xbb\xbf"), "Missing UTF-8 BOM on БенчмаркФормаСтартСервер/Module.bsl")
        srv_text = srv_raw.decode("utf-8-sig")
        self.assertIn("БенчмаркФормаПредставлениеКлиентСервер.ОписатьЯдраЦПСтарта(", srv_text)
        self.assertIn("Новый ФорматированнаяСтрока(", srv_text)

    def test_topology_slots_have_coverage_notes(self):
        env_text = ENV_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("Функция ПокрытиеУзлаТопологии(", env_text)
        self.assertIn("Функция ПокрытиеРолейТопологии(", env_text)
        self.assertIn("Одна машина · все тесты идут здесь", env_text)
        self.assertIn("нативный CPU и вызовы отдельно", env_text)
        self.assertIn("ЦП (BSL/Native) · память · диск", env_text)
        self.assertIn("только через запросы 1С · без замера CPU хоста", env_text)
        self.assertIn('Слот.Вставить("Покрытие", Покрытие)', env_text)
        self.assertRegex(env_text, r"ПокрытиеРолейТопологии\([^)]*\)")

        start_srv = (
            ROOT / "edt/benchmark/src/CommonModules/БенчмаркФормаСтартСервер/Module.bsl"
        ).read_text(encoding="utf-8-sig")
        self.assertIn("БенчмаркВозможностиСреды.ПокрытиеУзлаТопологии(", start_srv)
        for field in ("ПокрытиеКлиент", "ПокрытиеСервер", "ПокрытиеБД"):
            self.assertIn(f'Результат.Вставить("{field}"', start_srv)

        form_text = FORM_BSL.read_text(encoding="utf-8-sig")
        self.assertIn('Слот.Свойство("Покрытие"', form_text)
        self.assertIn("ПокрытиеСтр", form_text)


if __name__ == "__main__":
    unittest.main()
