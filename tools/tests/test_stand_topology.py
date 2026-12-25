import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image


ROOT = Path(__file__).resolve().parents[2]
ENV_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркВозможностиСреды/Module.bsl"
CLI_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркCLI/Module.bsl"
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


def find_form_element(root: ET.Element, name: str):
    for elem in root.iter():
        child_name = elem.find("name")
        if child_name is not None and child_name.text == name:
            return elem
    return None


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
            self.assertNotIn("offset + sizeof(SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX) <= bytes", text)
            self.assertIn("kHeaderSize = sizeof(LOGICAL_PROCESSOR_RELATIONSHIP) + sizeof(DWORD)", text)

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

        # Schematic must sit BEFORE ГруппаСтендХосты (left-anchored, no dead void)
        self.assertLess(
            text.index("<name>ИллюстрацияТопологииСтенда</name>"),
            text.index("<name>ГруппаСтендХосты</name>"),
        )

        ids = [int(x) for x in re.findall(r"<id>(\d+)</id>", text)]
        self.assertEqual(ids.count(9470), 1, "Duplicate ID 9470 found")
        self.assertEqual(ids.count(9471), 1, "Duplicate ID 9471 found")
        new_ids = [i for i in ids if i >= 20420]
        self.assertEqual(len(new_ids), len(set(new_ids)), "Duplicate new IDs found in Form.form")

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
        self.assertIn("БенчмаркФормаПредставлениеКлиентСервер.ОписатьЯдраЦПСтарта(", text)
        pres_text = PRESENTATION_MODULE.read_text(encoding="utf-8-sig")
        self.assertIn("ФизическихЯдер * 2", pres_text)

        start_srv_bsl = (
            Path(__file__).resolve().parents[2]
            / "edt/benchmark/src/CommonModules/БенчмаркФормаСтартСервер/Module.bsl"
        )
        srv_raw = start_srv_bsl.read_bytes()
        self.assertTrue(srv_raw.startswith(b"\xef\xbb\xbf"), "Missing UTF-8 BOM on БенчмаркФормаСтартСервер/Module.bsl")
        srv_text = srv_raw.decode("utf-8-sig")
        self.assertIn("Новый ФорматированнаяСтрока(", srv_text)


if __name__ == "__main__":
    unittest.main()
