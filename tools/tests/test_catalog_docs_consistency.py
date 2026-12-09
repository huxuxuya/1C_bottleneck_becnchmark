"""Keep the executable diagnostic catalog consistent with the docs/tests cards.

Implements improvement-plan item 8.1: every semantic code of the BSL catalog has
a numeric card in docs/tests and a row in implementation-status.md, and the card
set covers 001-090.
"""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]
DIAGNOSTICS_PATH = ROOT / "edt/benchmark/src/CommonModules/БенчмаркДиагностикиBSL/Module.bsl"
STATUS_PATH = ROOT / "docs/tests/implementation-status.md"
CARDS_DIR = ROOT / "docs/tests"

ENTRY_RE = re.compile(r'"(\d{3})\|([A-Z0-9_]+)\|')
CODE_RE = re.compile(r'"\d{3}\|([A-Z0-9_]+)\|')


def catalog_entries() -> list[tuple[str, str]]:
    source = DIAGNOSTICS_PATH.read_text(encoding="utf-8")
    block = re.search(
        r"Функция\s+ПолучитьКаталог\s*\(\)\s+Экспорт(.*?)\bКонецФункции", source, re.S
    )
    if block is None:
        raise AssertionError("catalog function ПолучитьКаталог not found")
    return ENTRY_RE.findall(block.group(1))


def card_numbers() -> set[str]:
    return {path.stem for path in CARDS_DIR.glob("*/*.md") if re.fullmatch(r"\d{3}", path.stem)}


class CatalogDocsConsistencyTests(unittest.TestCase):
    def test_catalog_shape(self) -> None:
        entries = catalog_entries()
        numbers = [number for number, _ in entries]
        codes = [code for _, code in entries]

        self.assertEqual(len(numbers), len(set(numbers)), "duplicate catalog numbers")
        self.assertEqual(len(codes), len(set(codes)), "duplicate catalog codes")

        expected = {f"{n:03d}" for n in range(28, 91)} - {"042", "076"}
        self.assertEqual(set(numbers), expected, "catalog numbers drifted from 028-090 minus 042/076")

    def test_every_catalog_number_has_a_card(self) -> None:
        numbers = {number for number, _ in catalog_entries()}
        cards = card_numbers()
        self.assertEqual(numbers - cards, set(), "catalog numbers without a docs/tests card")

    def test_cards_cover_all_numbers_001_to_090(self) -> None:
        expected = {f"{n:03d}" for n in range(1, 91)}
        self.assertEqual(expected - card_numbers(), set(), "missing diagnostic cards 001-090")

    def test_every_catalog_number_is_listed_in_status(self) -> None:
        status = STATUS_PATH.read_text(encoding="utf-8")
        missing = [
            number for number, _ in catalog_entries()
            if f"[{number}](" not in status
        ]
        self.assertEqual(missing, [], "catalog numbers missing from implementation-status.md")


if __name__ == "__main__":
    unittest.main()
