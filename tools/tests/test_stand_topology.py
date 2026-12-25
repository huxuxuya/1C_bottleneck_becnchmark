import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ENV_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркВозможностиСреды/Module.bsl"
CLI_MODULE = ROOT / "edt/benchmark/src/CommonModules/БенчмаркCLI/Module.bsl"
APP_MODULE = ROOT / "edt/benchmark/src/Configuration/ManagedApplicationModule.bsl"
FORM_XML = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form"
FORM_BSL = ROOT / "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"


class StandTopologyTests(unittest.TestCase):
    def test_topology_exports_and_cases(self):
        text = ENV_MODULE.read_text(encoding="utf-8")
        self.assertEqual(text.count("Функция НормализоватьХост("), 1)
        self.assertEqual(text.count("Функция СравнитьХосты("), 1)
        self.assertEqual(text.count("Функция ПостроитьТопологиюСтенда("), 1)
        self.assertNotIn("НормализованныйХост(ХостБ)", text)
        self.assertIn("Стенд · 1 узел · Файловая ИБ (1CD)", text)
        self.assertIn("Стенд · 1 узел · Все роли на одной машине", text)
        self.assertIn("Стенд · 2 узла · Клиент и сервер 1С вместе", text)
        self.assertIn("Стенд · 2 узла · Сервер 1С и СУБД вместе", text)
        self.assertIn("Стенд · 2 узла · Клиент и СУБД вместе", text)
        self.assertIn("Стенд · 3 узла · Раздельные машины", text)
        self.assertIn("СУБД не подтверждена", text)
        self.assertIn("ЭтоLoopbackХост", text)

    def test_ram_unit_fix_and_hostname_in_json_passports(self):
        for path in (CLI_MODULE, APP_MODULE):
            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"Missing UTF-8 BOM: {path}")
            text = raw.decode("utf-8-sig")
            self.assertNotIn("ОперативнаяПамять / (1024 * 1024)", text)
            self.assertIn('"hostname"', text)
            self.assertIn("ИмяКомпьютера()", text)

    def test_form_has_host_slots_calligrapher_spacing_and_unique_ids(self):
        text = FORM_XML.read_text(encoding="utf-8")
        for name in (
            "ГруппаСтендХосты",
            "ГруппаСтендХост1",
            "ГруппаСтендХост2",
            "ГруппаСтендХост3",
            "РазделительСтендХост12",
            "РазделительСтендХост23",
            "СтендХост1Заголовок",
            "СтендХост2Заголовок",
            "СтендХост3Заголовок",
            "СтартКлиентХост",
            "СтартКлиентВид",
            "СтартКлиентРесурсы",
        ):
            self.assertIn(f"<name>{name}</name>", text)

        ids = [int(x) for x in re.findall(r"<id>(\d+)</id>", text)]
        new_ids = [i for i in ids if i >= 20420]
        self.assertEqual(len(new_ids), len(set(new_ids)), "Duplicate new IDs found in Form.form")

        self.assertIn("<horizontalSpacing>Half</horizontalSpacing>", text)
        self.assertIn("<verticalAlign>Center</verticalAlign>", text)
        self.assertIn("<value>Запись в ИБ · 1 поток</value>", text)

        table_match = re.search(
            r"<name>ТаблицаСтартСтенд</name>.*?<visible>(.*?)</visible>", text, re.S
        )
        self.assertIsNotNone(table_match)
        self.assertEqual(table_match.group(1), "false")

    def test_form_module_reads_cpu_cores_in_file_mode_and_keeps_quiet_badge(self):
        raw = FORM_BSL.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "Missing UTF-8 BOM on form Module.bsl")
        text = raw.decode("utf-8-sig")
        self.assertIn("СтартКлиентХост = ХостКл;", text)
        self.assertIn("physicalCoresReportedByOS", text)
        self.assertIn("ОписатьЯдраЦПСтарта(", text)
        self.assertIn('Если Среда.РежимИБ = "Файловый" Или Среда.РежимИБ = "Клиент-серверный" Тогда', text)
        self.assertIn("БенчмаркВозможностиСреды.ПостроитьТопологиюСтенда", text)
        self.assertIn("ПометкаЭл.ЦветТекста = Новый Цвет(107, 114, 128);", text)
        self.assertIn("ПометкаЭл.Видимость = Не ПустаяСтрока(СокрЛП(Слот.Пометка));", text)
        self.assertIn("ПодсказкаФонаСтарта()", text)


if __name__ == "__main__":
    unittest.main()
