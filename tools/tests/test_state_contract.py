"""Тесты файловой выгрузки прогона (задача #32, упрощение).

Схема: 1С при завершении прогона пишет JSON (схема BenchmarkRun/1, русские
ключи) в build/runs/state/<runId>.json; capture-ui-screenshots.sh читает
файл с хоста. Покрывает реальные функции state_export_parse и state_gate_fresh
из capture-ui-screenshots.sh (BOM от ЗаписьТекста UTF8, битый JSON, пустой
прогон, явный RUN_ID, mtime-порог), структуру скрипта и отсутствие мёртвых
HTTP-артефактов. Живая 1С и БД не нужны.
"""

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CAPTURE_SCRIPT = ROOT / "tools" / "scripts" / "capture-ui-screenshots.sh"


def run_export_payload(status="Завершён", row_count=5, run_id="run-1",
                       results=None):
    """JSON-выгрузка в формате СформироватьJSONПрогона (схема BenchmarkRun/1)."""
    if results is None:
        results = [{"НомерСтроки": i + 1} for i in range(row_count)]
    return json.dumps({
        "СхемаОбмена": "BenchmarkRun/1",
        "ИдентификаторПрогона": run_id,
        "СтатусПрогона": status,
        "НачалоUtc": "2026-12-23T08:41:00Z",
        "КонецUtc": "2026-12-23T08:44:00Z",
        "Результаты": results,
        "ПаспортаСистем": [],
    }, ensure_ascii=False)


def _extract_bash_function(script_path: Path, name: str) -> str:
    """Извлекает определение bash-функции верхнего уровня без запуска скрипта."""
    lines = script_path.read_text(encoding="utf-8").splitlines(keepends=True)
    header = re.compile(rf"^{re.escape(name)}\(\)\s*\{{\s*$")
    heredoc_re = re.compile(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?")
    captured: list[str] = []
    inside = False
    heredoc_end: str | None = None
    for line in lines:
        if not inside:
            if header.match(line):
                inside = True
                captured.append(line)
            continue
        captured.append(line)
        if heredoc_end is not None:
            if line.strip() == heredoc_end:
                heredoc_end = None
            continue
        hd = heredoc_re.search(line)
        if hd:
            heredoc_end = hd.group(1)
            continue
        if line.rstrip("\r\n") == "}":
            return "".join(captured)
    raise AssertionError(f"Функция {name}() не найдена в {script_path}")


def _call_capture_function(name: str, *args: str) -> subprocess.CompletedProcess[str]:
    func_def = _extract_bash_function(CAPTURE_SCRIPT, name)
    return subprocess.run(
        ["bash", "-c", f'{func_def}\n{name} "$@"', "_", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


class ExportParserTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _parse(self, payload, bom=False, name="run-1.json"):
        raw = payload.encode("utf-8")
        if bom:
            raw = b"\xef\xbb\xbf" + raw
        path = self.dir / name
        path.write_bytes(raw)
        res = _call_capture_function("state_export_parse", str(path))
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_full_payload(self):
        parsed = self._parse(run_export_payload())
        self.assertEqual(parsed["runId"], "run-1")
        self.assertEqual(parsed["status"], "Завершён")
        self.assertEqual(parsed["rowCount"], 5)
        self.assertEqual(parsed["endUtc"], "2026-12-23T08:44:00Z")

    def test_bom_from_1c_write_text_utf8(self):
        # ЗаписьТекста(..., КодировкаТекста.UTF8) в 1С пишет BOM.
        parsed = self._parse(run_export_payload(), bom=True)
        self.assertEqual(parsed["rowCount"], 5)
        self.assertEqual(parsed["status"], "Завершён")

    def test_empty_results(self):
        parsed = self._parse(run_export_payload(row_count=0, results=[]))
        self.assertEqual(parsed["rowCount"], 0)

    def test_partial_status(self):
        parsed = self._parse(run_export_payload(status="Частично завершён"))
        self.assertEqual(parsed["status"], "Частично завершён")

    def test_missing_keys_do_not_crash(self):
        parsed = self._parse(json.dumps({"ИдентификаторПрогона": "x"}))
        self.assertEqual(parsed["runId"], "x")
        self.assertEqual(parsed["status"], "")
        self.assertEqual(parsed["rowCount"], 0)

    def test_broken_json_yields_nothing(self):
        path = self.dir / "broken.json"
        path.write_text("{не json", encoding="utf-8")
        res = _call_capture_function("state_export_parse", str(path))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, "")


class FreshnessGateTests(unittest.TestCase):
    """Тесты реального state_gate_fresh из capture-ui-screenshots.sh."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "run-9.json"
        self.path.write_text("{}", encoding="utf-8")
        self.mtime = int(self.path.stat().st_mtime)

    def tearDown(self):
        self.tmp.cleanup()

    def _gate(self, explicit_run: str, click_epoch: int | None = None,
              export_file: str | None = None) -> bool:
        target = str(self.path) if export_file is None else export_file
        epoch = str(self.mtime if click_epoch is None else click_epoch)
        res = _call_capture_function("state_gate_fresh", target, "run-9", explicit_run, epoch)
        return res.returncode == 0

    def test_explicit_run_match(self):
        self.assertTrue(self._gate("run-9"))

    def test_explicit_run_mismatch(self):
        # Дефект #6 по построению: файл чужого прогона не принимается.
        self.assertFalse(self._gate("run-other"))

    def test_mtime_after_click(self):
        self.assertTrue(self._gate("", click_epoch=self.mtime - 10))

    def test_mtime_before_click_is_stale(self):
        self.assertFalse(self._gate("", click_epoch=self.mtime + 10))

    def test_missing_file_is_rejected(self):
        self.assertFalse(self._gate("run-9", export_file=str(self.path.parent / "absent.json")))


class ScriptStructureTests(unittest.TestCase):
    """Скрипт читает файл выгрузки, а не HTTP-контракт; мёртвых артефактов нет."""

    @classmethod
    def setUpClass(cls):
        cls.text = CAPTURE_SCRIPT.read_text(encoding="utf-8")

    def test_reads_export_file(self):
        self.assertIn("STATE_EXPORT_DIR", self.text)
        self.assertIn("state_export_parse", self.text)
        self.assertIn("utf-8-sig", self.text)

    def test_no_http_contract_left(self):
        for dead in ("state_contract.py", "STATE_API_BASE", "benchmark-state:8082",
                     "PREV_RUN_ID", "state_json_field"):
            self.assertNotIn(dead, self.text, f"мёртвый артефакт: {dead}")

    def test_explicit_run_and_mtime_gate(self):
        self.assertIn('[[ "${file_run_id}" == "${explicit_run}" ]]', self.text)
        self.assertIn("CLICK_EPOCH", self.text)
        self.assertIn("NEWEST_MTIME", self.text)

    def test_missing_file_is_explicit(self):
        self.assertIn("Нет файла выгрузки", self.text)

    def test_terminal_statuses_documented(self):
        # Терминальные статусы формы — Завершён/Частично завершён; скрипт
        # печатает статус из файла как есть, решение о свежести — по файлу.
        self.assertIn("EXPORT_STATUS", self.text)


class ComposeCleanupTests(unittest.TestCase):
    def test_state_service_removed(self):
        compose = (ROOT / "docker" / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertNotIn("benchmark-state:", compose)
        self.assertNotIn("8082:8082", compose)


class SidecarFilesGoneTests(unittest.TestCase):
    def test_scripts_deleted(self):
        for name in ("state_contract.py", "benchmark_state_sidecar.py"):
            self.assertFalse((ROOT / "tools" / "scripts" / name).exists(),
                             f"{name} не удалён")


if __name__ == "__main__":
    unittest.main()
