"""Pin against methodology-version drift (QA finding #2).

The form module duplicates the methodology version constant because the
iteration-1 scope does not touch common modules; the source of truth is
БенчмаркХранилищеПрогонов.СоздатьПрогон, which writes the version into the
run document. This test parses BOTH files with regexp (no hardcoded value)
and fails on any mismatch, so bumping the version in one place without the
other breaks the suite. Live 1C behaviour is NOT covered here.
"""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
FORM_MODULE_PATH = ROOT / (
    "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl"
)
STORAGE_MODULE_PATH = ROOT / (
    "edt/benchmark/src/CommonModules/БенчмаркХранилищеПрогонов/Module.bsl"
)


def returned_version_in_form(module_text: str) -> str:
    block = re.search(
        r"Функция ВерсияМетодикиТекущего\(\)(.*?)КонецФункции", module_text, re.S
    )
    if block is None:
        raise AssertionError("Функция ВерсияМетодикиТекущего() not found in the form module")
    returned = re.search(r"Возврат\s+\"([^\"]+)\"", block.group(1))
    if returned is None:
        raise AssertionError("no returned version string in ВерсияМетодикиТекущего()")
    return returned.group(1)


def version_written_by_storage(module_text: str) -> str:
    block = re.search(r"Функция СоздатьПрогон\(.*?КонецФункции", module_text, re.S)
    if block is None:
        raise AssertionError("СоздатьПрогон not found in БенчмаркХранилищеПрогонов")
    assigned = re.search(r"ДокументПрогона\.ВерсияМетодики\s*=\s+\"([^\"]+)\"", block.group(0))
    if assigned is None:
        raise AssertionError("no ВерсияМетодики assignment in СоздатьПрогон")
    return assigned.group(1)


class MetodikaVersionPinTests(unittest.TestCase):
    def test_form_version_equals_storage_source_of_truth(self) -> None:
        form_text = FORM_MODULE_PATH.read_text(encoding="utf-8")
        storage_text = STORAGE_MODULE_PATH.read_text(encoding="utf-8")

        form_version = returned_version_in_form(form_text)
        storage_version = version_written_by_storage(storage_text)

        self.assertEqual(
            form_version,
            storage_version,
            "methodology version drift: ВерсияМетодикиТекущего() in the form module "
            "duplicates БенчмаркХранилищеПрогонов.СоздатьПрогон; update both places "
            "together or the comparability filter compares runs against the wrong "
            "methodology version",
        )


if __name__ == "__main__":
    unittest.main()