"""Итерация 2, замечание #2: метаданные и хранилище фиксируют намеренное изменение.

Статический контрактный уровень (не живой 1С):
- атрибут НамеренноеИзменение существует в .mdo документа ПрогонИспытаний,
  UUID уникален в пределах конфигурации;
- СоздатьПрогон принимает необязательный параметр НамеренноеИзменение
  (обратная совместимость: он в конце сигнатуры, со значением по умолчанию);
- хранилище пишет фактические РежимИБ/ТипСУБД из строки соединения,
  а не только заглушку.
"""

import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MDO = REPO / "edt/benchmark/src/Documents/ПрогонИспытаний/ПрогонИспытаний.mdo"
STORAGE = REPO / "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"
CORE = REPO / "edt/benchmark/src/CommonModules/БенчмаркЯдро/Module.bsl"


class IntentionalChangeMetadataTests(unittest.TestCase):
    def setUp(self):
        self.mdo_text = MDO.read_text(encoding="utf-8")
        self.storage_text = STORAGE.read_text(encoding="utf-8")
        self.core_text = CORE.read_text(encoding="utf-8")

    def test_attribute_exists_with_unique_uuid(self):
        self.assertIn("<name>НамеренноеИзменение</name>", self.mdo_text)
        uuids = re.findall(r'<attributes uuid="([^"]+)">\s*<name>НамеренноеИзменение</name>', self.mdo_text)
        self.assertEqual(len(uuids), 1, "attribute must be declared exactly once")
        all_uuids = re.findall(r'uuid="([^"]+)"', self.mdo_text)
        self.assertEqual(all_uuids.count(uuids[0]), 1, "attribute UUID must be unique in the document")

    def test_create_run_signature_has_optional_trailing_parameter(self):
        signature = re.search(
            r"Функция СоздатьПрогон\((.*?)\) Экспорт", self.storage_text, re.S
        )
        self.assertIsNotNone(signature, "СоздатьПрогон signature not found")
        params = signature.group(1)
        # параметр последний — обратная совместимость для всех трёх вызывающих сайтов
        self.assertRegex(params, r'Знач НамеренноеИзменение\s*=\s*""\s*$',
                         "НамеренноеИзменение must be the last optional parameter")

    def test_storage_writes_value_and_detects_real_environment(self):
        self.assertIn("ДокументПрогона.НамеренноеИзменение = НамеренноеИзменение;",
                      self.storage_text)
        # фактическая детекция, а не только заглушка: режим определяет
        # общее ядро, хранилище делегирует ему и читает DBMS само
        self.assertIn("БенчмаркЯдро.ОпределитьРежимИБ()", self.storage_text)
        self.assertIn("СтрокаСоединенияИнформационнойБазы()", self.core_text)
        self.assertIn('"FILE="', self.core_text)
        self.assertIn('"SRVR="', self.core_text)
        self.assertIn('"DBMS="', self.storage_text)

    def test_stub_kept_only_as_fallback(self):
        # заглушка остаётся как честный fallback, но не единственное значение
        self.assertIn('"Не определён средствами BSL"', self.storage_text)
        self.assertNotIn('ДокументПрогона.РежимИБ = "Не определён средствами BSL";',
                         self.storage_text)


if __name__ == "__main__":
    unittest.main()