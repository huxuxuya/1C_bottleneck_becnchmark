"""Канонические хелперы в БенчмаркЯдро (simplify, фаза 2).

Статический тест: новые экспорты Ядра существуют ровно по одному разу,
а тела пяти функций зафиксированы константными хэшами нормализованного
тела в этом файле. Алгоритм нормализации: тело между сигнатурой и
КонецФункции -> каждая строка strip(), пустые строки отброшены,
оставшиеся соединены через "\n", SHA-256 в hex (utf-8). Подстановка
Умолчание -> Неопределено, которая раньше нужна была для сверки с
внешними копиями, убрана: хэш считается по телу ядра как есть.
Поэтому падает тест при ЛЮБОМ изменении тела любой из пяти функций
(включая замену Возврат Умолчание на Возврат Неопределено) — ровно
как раньше падал при расхождении с внешней копией. Осознанное
изменение тела = обновить константу хэша в том же изменении и
обосновать в описании.

ЧЕСТНО: живой запуск BSL здесь НЕ выполняется и не заявляется.
Проверены только статические свойства текстов ядра.
"""

import hashlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMMON = ROOT / "edt/benchmark/src/CommonModules"
CORE = COMMON / "БенчмаркЯдро/Module.bsl"
CORE_MDO = COMMON / "БенчмаркЯдро/БенчмаркЯдро.mdo"

# Имя в Ядре -> (параметры ядра, SHA-256 нормализованного тела ядра)
PINNED_HELPERS = {
    "ЗначениеПоляСтруктуры": (
        "Знач Источник, Знач ИмяПоля, Знач Умолчание = Неопределено",
        "1a8dd56ea0bab5be0bc5015a7df0f095a6c1a27c86b9096b9f1b372e4a0307eb"),
    "ЭтоЧисло": (
        "Знач Значение",
        "36d97dc07fee88522f438b31e4f0cceccf33a8e9c58135ed8fb05375ea3e994b"),
    "ЭтоЦелоеЧисло": (
        "Знач Значение",
        "1e1ff9e7ce8547700bca557ee1895e37d1f73fcfbd420b977aff1b60e3debf9b"),
    "ОбъединитьСтроки": (
        "Знач МассивСтрок, Знач Разделитель",
        "99da700ec590e60428c66d117dd5ed3743f941e4f016c37f285fd79ec4f47f49"),
    "НормализоватьРежимИБ": (
        "Знач Режим",
        "60190bd258ba9a84fad5ca3f7468f7cf0c20049ba3d978be197e8ba156ab44ed"),
}

EXISTING_EXPORTS = ("МедианаСпискаЗначений", "ОпределитьРежимИБ",
                    "ОшибкаФоновогоЗадания")


def _functions(text, name):
    """(параметры, с Экспорт, тело) для каждой функции name в тексте."""
    found = []
    for m in re.finditer(
            rf"^Функция\s+{re.escape(name)}\s*\((?P<params>[^)]*)\)"
            rf"(?P<exp>\s+Экспорт)?[ \t]*$", text, re.M):
        end = text.find("КонецФункции", m.end())
        found.append((m.group("params"), bool(m.group("exp")),
                      text[m.end():end]))
    return found


def _normalize_body(body):
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    return "\n".join(lines)


def _body_hash(body):
    return hashlib.sha256(
        _normalize_body(body).encode("utf-8")
    ).hexdigest()


class GuestCoreHelpersTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.core_text = CORE.read_text(encoding="utf-8")

    def test_new_exports_exist_exactly_once_with_signatures(self):
        for name, (params, _expected) in PINNED_HELPERS.items():
            with self.subTest(функция=name):
                found = _functions(self.core_text, name)
                self.assertEqual(len(found), 1,
                                 f"{name}: ожидался ровно один экземпляр в Ядре")
                got_params, is_export, _body = found[0]
                self.assertTrue(is_export, f"{name}: нет Экспорт")
                self.assertEqual(
                    re.sub(r"\s+", " ", got_params).strip(), params)

    def test_bodies_match_pinned_hashes(self):
        for name, (_params, expected_hash) in PINNED_HELPERS.items():
            with self.subTest(функция=name):
                core = _functions(self.core_text, name)
                self.assertEqual(len(core), 1)
                self.assertEqual(
                    _body_hash(core[0][2]),
                    expected_hash,
                    f"тело {name} в БенчмаркЯдро разошлось с пином этого "
                    "теста; если изменение осознанное — обнови константу "
                    "хэша в test_guest_core_helpers.py с обоснованием")

    def test_existing_core_exports_untouched(self):
        for name in EXISTING_EXPORTS:
            with self.subTest(функция=name):
                found = _functions(self.core_text, name)
                self.assertEqual(len(found), 1)
                self.assertTrue(found[0][1], f"{name}: потерян Экспорт")
        # ОпределитьРежимИБ не переписывается через новую НормализоватьРежимИБ.
        mode_body = _functions(self.core_text, "ОпределитьРежимИБ")[0][2]
        self.assertNotIn("НормализоватьРежимИБ", mode_body)

    def test_join_helper_is_not_string_join(self):
        body = _functions(self.core_text, "ОбъединитьСтроки")[0][2]
        self.assertNotIn("СтрСоединить", body)
        self.assertNotIn("СоединитьСтроки", body)
        # Семантика семейства: разделитель только после непустого накопленного.
        self.assertIn("ПустаяСтрока(СтрокаРезультата)", body)

    def test_core_mdo_presets(self):
        mdo = CORE_MDO.read_text(encoding="utf-8")
        for tag in ("server", "clientOrdinaryApplication",
                    "externalConnection"):
            with self.subTest(пресет=tag):
                self.assertIn(f"<{tag}>true</{tag}>", mdo)
        self.assertIn(
            "<clientManagedApplication>false</clientManagedApplication>", mdo)


if __name__ == "__main__":
    unittest.main()
