"""Contract tests for the #60 probe registry, dispatchers and pilot modules.

Runs purely against repository files (no 1C/EDT required).
"""

from collections import defaultdict
from pathlib import Path
import re
import unittest
from unicodedata import normalize
import uuid
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_SRC = ROOT / "edt" / "benchmark" / "src"
BENCHMARK_COMMON = BENCHMARK_SRC / "CommonModules"
TESTS_COMMON = ROOT / "edt" / "BenchmarkTests" / "src" / "CommonModules"

BARE_DYNAMIC_EXECUTE_RE = re.compile(
    r"(?<![А-Яа-яЁёA-Za-z0-9_.])Выполнить\s*\("
)
# Existing platform idiom for releasing a wait: no task-context BSL API exists
# without dynamic call, so only this exact ВызватьПаузу form is allowed.
PAUSE_IDIOM_RE = re.compile(
    r'^Выполнить\s*\(\s*"ВызватьПаузу\([^\n]*\);"\s*\)$'
)

WAVE2_MODULES = {
    "БенчмаркТестПроцессораКод1С": "Server",
    "БенчмаркТестСетиСерияВызововКлиентСервер": "ClientServer",
    "БенчмаркДиспетчерТестов": "Server",
    "БенчмаркДиспетчерТестовВызовСервера": "ServerCall",
    "БенчмаркДиспетчерТестовКлиент": "Client",
}

# Tuple order: (server, externalConnection, clientOrdinaryApplication,
# clientManagedApplication, serverCall).
PRESETS = {
    "Server": (True, True, True, False, False),
    "ServerCall": (True, False, False, False, True),
    "Client": (False, False, True, True, False),
    "ClientServer": (True, True, True, True, False),
}

PROHIBITED_FORM_DIRECT_CALLS = (
    "БенчмаркТестСетиВызовСервера",
    "БенчмаркТестДискаФайлы",
    "БенчмаркТестСетиСерияВызововВызовСервера",
)

ISSUE_60_COMMON_MODULES = (
    "БенчмаркРеестрТестов",
    "БенчмаркХранилищеПрогонов",
    "БенчмаркТестыПодсистем",
    "БенчмаркДиспетчерТестов",
    "БенчмаркДиспетчерТестовВызовСервера",
    "БенчмаркДиспетчерТестовКлиент",
    "БенчмаркТестПроцессораКод1С",
    "БенчмаркТестСетиСерияВызововКлиентСервер",
    "БенчмаркТестСервераПроцессы",
    "БенчмаркФормаПредставлениеКлиентСервер",
)


def _nfc(text: str) -> str:
    return normalize("NFC", text)


def _read_bool(elem: ET.Element, tag: str) -> bool:
    return (elem.findtext(f"{{*}}{tag}") or "").strip().lower() == "true"


def _find_child(parent: Path, name: str) -> Path | None:
    target = _nfc(name)
    if parent.is_dir():
        for entry in parent.iterdir():
            if _nfc(entry.name) == target:
                return entry
    return None


def _read_bsl(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _strip_comments_and_mask_strings(text: str) -> tuple[str, str]:
    """Return same-length texts: comments stripped; string contents masked."""
    commented: list[str] = []
    masked: list[str] = []
    in_str = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            if ch == '"':
                if i + 1 < n and text[i + 1] == '"':
                    commented.append('""')
                    masked.append("  ")
                    i += 2
                    continue
                in_str = False
                commented.append(ch)
                masked.append(ch)
            else:
                commented.append(ch)
                masked.append("\n" if ch == "\n" else " ")
        else:
            if ch == '"':
                in_str = True
                commented.append(ch)
                masked.append(ch)
            elif ch == "/" and i + 1 < n and text[i + 1] == "/":
                while i < n and text[i] != "\n":
                    commented.append(" ")
                    masked.append(" ")
                    i += 1
                continue
            else:
                commented.append(ch)
                masked.append(ch)
        i += 1
    return "".join(commented), "".join(masked)


def _call_text(commented: str, masked: str, start: int) -> str:
    depth = 0
    i = start
    while i < len(masked):
        ch = masked[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return commented[start : i + 1]
        i += 1
    return commented[start:]


class ProbeRegistryContractTests(unittest.TestCase):
    def test_no_bare_vy_polnit_in_common_modules(self) -> None:
        unexpected: list[str] = []
        for bsl in sorted(BENCHMARK_COMMON.rglob("*.bsl")):
            commented, masked = _strip_comments_and_mask_strings(_read_bsl(bsl))
            rel = _nfc(bsl.relative_to(ROOT).as_posix())
            for match in BARE_DYNAMIC_EXECUTE_RE.finditer(masked):
                call_text = _call_text(commented, masked, match.start()).strip()
                if PAUSE_IDIOM_RE.match(call_text):
                    continue
                line_no = masked.count("\n", 0, match.start()) + 1
                unexpected.append(
                    f"{rel}:{line_no}: {call_text.splitlines()[0].strip()}"
                )
        self.assertEqual(
            unexpected,
            [],
            "Найдены bare-вызовы Выполнить( в общих модулях:\n"
            + "\n".join(unexpected),
        )

        for module_name in WAVE2_MODULES:
            module_dir = _find_child(BENCHMARK_COMMON, module_name)
            self.assertIsNotNone(module_dir, f"Нет модуля {module_name}")
            _, masked = _strip_comments_and_mask_strings(
                _read_bsl(module_dir / "Module.bsl")
            )
            self.assertEqual(
                BARE_DYNAMIC_EXECUTE_RE.findall(masked),
                [],
                f"Модуль #60 {module_name} не должен использовать динамический Выполнить",
            )

    def test_wave2_common_modules_metadata_and_registration(self) -> None:
        cfg_root = ET.parse(
            BENCHMARK_SRC / "Configuration" / "Configuration.mdo"
        ).getroot()
        registered = {
            _nfc((elem.text or "").strip())
            for elem in cfg_root.findall("{*}commonModules")
        }

        project_uuids: dict[str, list[str]] = defaultdict(list)
        for mdo in sorted(BENCHMARK_SRC.rglob("*.mdo")):
            tree = ET.parse(mdo)
            rel = _nfc(mdo.relative_to(BENCHMARK_SRC).as_posix())
            for elem in tree.iter():
                for attr in ("uuid", "typeId", "valueTypeId"):
                    value = elem.attrib.get(attr)
                    if value:
                        project_uuids[value.lower()].append(f"{rel}@{attr}")

        wave2_uuids: dict[str, str] = {}
        for module_name, preset_name in WAVE2_MODULES.items():
            with self.subTest(module=module_name):
                module_dir = _find_child(BENCHMARK_COMMON, module_name)
                self.assertIsNotNone(module_dir, f"Нет каталога модуля {module_name}")
                mdo_path = module_dir / f"{module_dir.name}.mdo"
                bsl_path = module_dir / "Module.bsl"
                self.assertTrue(mdo_path.is_file(), f"Нет .mdo: {mdo_path}")
                self.assertTrue(bsl_path.is_file(), f"Нет Module.bsl: {bsl_path}")

                root = ET.parse(mdo_path).getroot()
                name = _nfc((root.findtext("{*}name") or "").strip())
                self.assertEqual(name, module_name)

                flags = (
                    _read_bool(root, "server"),
                    _read_bool(root, "externalConnection"),
                    _read_bool(root, "clientOrdinaryApplication"),
                    _read_bool(root, "clientManagedApplication"),
                    _read_bool(root, "serverCall"),
                )
                self.assertEqual(
                    flags,
                    PRESETS[preset_name],
                    f"{module_name}: ожидался пресет {preset_name}, получено {flags}",
                )

                raw_uuid = (root.attrib.get("uuid") or "").strip()
                self.assertTrue(raw_uuid, f"{module_name}: пустой uuid")
                uuid.UUID(raw_uuid)
                self.assertNotIn(
                    raw_uuid.lower(),
                    wave2_uuids,
                    f"{module_name}: uuid совпадает с другим модулем Wave 2",
                )
                wave2_uuids[raw_uuid.lower()] = module_name
                self.assertEqual(
                    len(project_uuids[raw_uuid.lower()]),
                    1,
                    f"{module_name}: uuid не уникален в проекте",
                )

                synonyms = root.findall("{*}synonym")
                self.assertTrue(synonyms, f"{module_name}: нет synonym")
                values = [
                    _nfc((syn.findtext("{*}value") or "").strip())
                    for syn in synonyms
                ]
                self.assertTrue(values, f"{module_name}: пустой synonym")
                self.assertTrue(all(values), f"{module_name}: пустой synonym")
                self.assertNotIn(
                    module_name,
                    values,
                    f"{module_name}: synonym совпадает с name",
                )
                self.assertTrue(
                    any(re.search(r"[А-Яа-яЁё]", value) for value in values),
                    f"{module_name}: synonym должен быть на русском",
                )

                self.assertIn(
                    f"CommonModule.{module_name}",
                    registered,
                    f"{module_name}: не зарегистрирован в Configuration.mdo",
                )

        self.assertEqual(len(wave2_uuids), len(WAVE2_MODULES))

    def test_form_has_no_direct_probe_module_calls(self) -> None:
        dp_dir = _find_child(BENCHMARK_SRC / "DataProcessors", "ЗапускБенчмарка")
        self.assertIsNotNone(dp_dir)
        forms_dir = _find_child(dp_dir, "Forms")
        self.assertIsNotNone(forms_dir)
        form_dir = _find_child(forms_dir, "Форма")
        self.assertIsNotNone(form_dir)
        form_module = form_dir / "Module.bsl"
        self.assertTrue(form_module.is_file())

        _, masked = _strip_comments_and_mask_strings(_read_bsl(form_module))
        for module_name in PROHIBITED_FORM_DIRECT_CALLS:
            pattern = (
                rf"(?<![А-Яа-яЁёA-Za-z0-9_]){re.escape(module_name)}"
                rf"(?![А-Яа-яЁёA-Za-z0-9_])"
            )
            self.assertIsNone(
                re.search(pattern, masked),
                f"Форма запуска содержит прямой вызов {module_name}",
            )

    def test_cfe_hook_signatures_are_stable(self) -> None:
        registry_dir = _find_child(BENCHMARK_COMMON, "БенчмаркРеестрТестов")
        dispatcher_dir = _find_child(BENCHMARK_COMMON, "БенчмаркДиспетчерТестов")
        self.assertIsNotNone(registry_dir)
        self.assertIsNotNone(dispatcher_dir)

        registry_src = _read_bsl(registry_dir / "Module.bsl")
        self.assertRegex(
            registry_src,
            r"Процедура\s+ПриСбореРеестраПроб\s*\(\s*Реестр\s*\)\s+Экспорт",
            "Изменена сигнатура хука ПриСбореРеестраПроб",
        )

        dispatcher_src = _read_bsl(dispatcher_dir / "Module.bsl")
        self.assertRegex(
            dispatcher_src,
            r"Процедура\s+ВыполнитьВнешнююПробу\s*\(\s*Знач\s+ИдПробы\s*,\s*"
            r"Знач\s+Контекст\s*,\s*Знач\s+Параметры\s*,\s*Результат\s*,\s*"
            r"Выполнено\s*\)\s+Экспорт",
            "Изменена сигнатура хука ВыполнитьВнешнююПробу",
        )

    def test_issue_60_bsl_files_have_utf8_bom(self) -> None:
        paths: list[Path] = []
        for module_name in ISSUE_60_COMMON_MODULES:
            module_dir = _find_child(BENCHMARK_COMMON, module_name)
            self.assertIsNotNone(module_dir, f"Нет модуля {module_name}")
            paths.append(module_dir / "Module.bsl")

        dp_dir = _find_child(BENCHMARK_SRC / "DataProcessors", "ЗапускБенчмарка")
        forms_dir = _find_child(dp_dir, "Forms")
        form_dir = _find_child(forms_dir, "Форма")
        paths.append(form_dir / "Module.bsl")

        test_dir = _find_child(TESTS_COMMON, "Тест_КонтрактПроб")
        self.assertIsNotNone(test_dir)
        paths.append(test_dir / "Module.bsl")

        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(path.is_file(), f"Нет файла: {path}")
                self.assertEqual(
                    path.read_bytes()[:3],
                    b"\xef\xbb\xbf",
                    f"Отсутствует UTF-8 BOM: {path}",
                )

    def test_client_dispatcher_has_no_server_side_calls(self) -> None:
        module_dir = _find_child(BENCHMARK_COMMON, "БенчмаркДиспетчерТестовКлиент")
        self.assertIsNotNone(module_dir)
        commented, masked = _strip_comments_and_mask_strings(
            _read_bsl(module_dir / "Module.bsl")
        )
        self.assertIsNone(
            re.search(r"ТекущаяУниверсальнаяДата\s*\(", masked),
            "Клиентский диспетчер не должен вызывать ТекущаяУниверсальнаяДата()",
        )
        self.assertNotIn(
            "БенчмаркРеестрТестов",
            commented,
            "Клиентский диспетчер не должен обращаться к БенчмаркРеестрТестов",
        )


if __name__ == "__main__":
    unittest.main()
