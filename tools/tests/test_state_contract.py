"""Тесты логического контракта /state (issue #32, путь2).

Покрывает: парсинг канонических ответов 200/404/500, терминальные статусы,
rowCount=0, отказ соединения, таймаут опроса, приоритет RESULT_TABLE и
fallback-сообщения в capture-ui-screenshots.sh. Живая БД и живой sidecar
не нужны: HTTP-мок на локальном порту и bash-харнесс на извлечённой функции.
"""

import contextlib
import io
import json
import socket
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from tools.scripts import state_contract

ROOT = Path(__file__).resolve().parents[2]
CAPTURE_SCRIPT = ROOT / "tools" / "scripts" / "capture-ui-screenshots.sh"


def state_payload(status="Выполняется", row_count=5, run_id="run-1", result_table="_inforg105"):
    return json.dumps({
        "ok": True,
        "runId": run_id,
        "status": status,
        "startedUtc": "2026-12-23T10:00:00Z",
        "finishedUtc": None,
        "rowCount": row_count,
        "metrics": [{"code": "m1", "value": 42, "unit": None}],
        "discovery": {"documentTable": "_docg1", "resultTable": result_table},
    }, ensure_ascii=False).encode("utf-8")


def make_handler(responses):
    """Handler, отдающий ответы из списка по порядку; последний повторяется."""

    class Handler(BaseHTTPRequestHandler):
        index = 0

        def do_GET(self):
            i = min(Handler.index, len(responses) - 1)
            Handler.index += 1
            status, body = responses[i]
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    return Handler


@contextlib.contextmanager
def serve(responses):
    server = HTTPServer(("127.0.0.1", 0), make_handler(responses))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:%d" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def dead_url():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return "http://127.0.0.1:%d" % port


def run_main(argv):
    buf = io.StringIO()
    code = 0
    try:
        with contextlib.redirect_stdout(buf):
            state_contract.main(argv)
    except SystemExit as exc:
        code = exc.code if exc.code is not None else 0
    return code, json.loads(buf.getvalue())


class ParseStateTests(unittest.TestCase):
    def test_canonical_200_is_normalized(self):
        parsed = state_contract.parse_state(state_payload(status="Завершён", row_count=12))
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["status"], "Завершён")
        self.assertEqual(parsed["rowCount"], 12)
        self.assertEqual(parsed["discovery"]["resultTable"], "_inforg105")
        self.assertEqual(len(parsed["metrics"]), 1)

    def test_404_body_maps_to_http_404(self):
        body = json.dumps({"ok": False, "error": "run_not_found"}).encode()
        parsed = state_contract.parse_state(body)
        self.assertFalse(parsed["ok"])
        self.assertEqual(parsed["reason"], "http_404")

    def test_500_body_maps_to_http_5xx(self):
        body = json.dumps({"ok": False, "error": "внутренняя ошибка"}).encode()
        parsed = state_contract.parse_state(body)
        self.assertEqual(parsed["reason"], "http_5xx")

    def test_bad_json_maps_to_bad_payload(self):
        parsed = state_contract.parse_state("{не json".encode("utf-8"))
        self.assertEqual(parsed["reason"], "bad_payload")

    def test_missing_row_count_maps_to_bad_payload(self):
        data = json.loads(state_payload())
        del data["rowCount"]
        parsed = state_contract.parse_state(json.dumps(data).encode())
        self.assertEqual(parsed["reason"], "bad_payload")

    def test_unknown_status_maps_to_bad_payload(self):
        parsed = state_contract.parse_state(state_payload(status="В процессе"))
        self.assertEqual(parsed["reason"], "bad_payload")

    def test_partial_completion_is_terminal(self):
        self.assertIn("Частично завершён", state_contract.TERMINAL_STATUSES)
        parsed = state_contract.parse_state(state_payload(status="Частично завершён"))
        self.assertTrue(parsed["ok"])


class OnceCliTests(unittest.TestCase):
    def test_success_via_real_server(self):
        with serve([(200, state_payload(status="Завершён", result_table="_inforg200"))]) as url:
            code, out = run_main(["once", "--base", url])
        self.assertEqual(code, 0)
        self.assertTrue(out["ok"])
        self.assertEqual(out["discovery"]["resultTable"], "_inforg200")

    def test_404_exit_two(self):
        with serve([(404, json.dumps({"ok": False, "error": "run_not_found"}).encode())]) as url:
            code, out = run_main(["once", "--base", url])
        self.assertEqual(code, 2)
        self.assertEqual(out["reason"], "http_404")

    def test_500_exit_two(self):
        with serve([(500, json.dumps({"ok": False, "error": "сбой"}).encode())]) as url:
            code, out = run_main(["once", "--base", url])
        self.assertEqual(code, 2)
        self.assertEqual(out["reason"], "http_5xx")

    def test_connection_refused_exit_two(self):
        code, out = run_main(["once", "--base", dead_url(), "--timeout", "2"])
        self.assertEqual(code, 2)
        self.assertEqual(out["reason"], "connection")


class PollCliTests(unittest.TestCase):
    def test_terminal_after_running_exits_zero(self):
        responses = [
            (200, state_payload(status="Выполняется", row_count=3)),
            (200, state_payload(status="Выполняется", row_count=7)),
            (200, state_payload(status="Завершён", row_count=12)),
        ]
        with serve(responses) as url:
            code, out = run_main(["poll", "--base", url, "--timeout", "10", "--interval", "0.05"])
        self.assertEqual(code, 0)
        self.assertEqual(out["status"], "Завершён")
        self.assertEqual(out["rowCount"], 12)

    def test_timeout_keeps_last_payload(self):
        with serve([(200, state_payload(status="Выполняется", row_count=4))]) as url:
            code, out = run_main(["poll", "--base", url, "--timeout", "0.6", "--interval", "0.1"])
        self.assertEqual(code, 2)
        self.assertEqual(out["reason"], "timeout")
        self.assertIsNotNone(out["last"])
        self.assertEqual(out["last"]["status"], "Выполняется")

    def test_zero_row_count_terminal_passes_through(self):
        with serve([(200, state_payload(status="Частично завершён", row_count=0))]) as url:
            code, out = run_main(["poll", "--base", url, "--timeout", "5", "--interval", "0.05"])
        self.assertEqual(code, 0)
        self.assertEqual(out["rowCount"], 0)
        self.assertEqual(out["status"], "Частично завершён")

    def test_dead_sidecar_fails_fast_on_connection(self):
        code, out = run_main(["poll", "--base", dead_url(), "--timeout", "10", "--interval", "0.05"])
        self.assertEqual(code, 2)
        self.assertEqual(out["reason"], "connection")


class CaptureScriptHarnessTests(unittest.TestCase):
    def _script_text(self):
        return CAPTURE_SCRIPT.read_text(encoding="utf-8")

    def _extract_function(self, name):
        lines = self._script_text().splitlines()
        out = []
        inside = False
        for line in lines:
            if line.startswith("%s() {" % name):
                inside = True
            if inside:
                out.append(line)
                if line == "}":
                    break
        self.assertTrue(out, "функция %s не найдена в скрипте" % name)
        return "\n".join(out)

    def test_state_json_field_extracts_nested_value(self):
        func = self._extract_function("state_json_field")
        script = "%s\nprintf '%%s' '%s' | state_json_field discovery.resultTable" % (
            func, json.dumps({"discovery": {"resultTable": "_inforg105"}}))
        proc = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "_inforg105")

    def test_state_json_field_empty_on_broken_json(self):
        func = self._extract_function("state_json_field")
        script = "%s\nprintf '%%s' '{битый' | state_json_field status" % func
        proc = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "")

    def test_source_priority_result_table_then_contract_then_psql(self):
        text = self._script_text()
        idx_override = text.find('RESULT_TABLE:-}')
        idx_contract = text.find('state_contract.py" once')
        idx_psql = text.find('resolve_result_table)"')
        self.assertNotEqual(idx_override, -1)
        self.assertNotEqual(idx_contract, -1)
        self.assertNotEqual(idx_psql, -1)
        self.assertLess(idx_override, idx_contract)
        self.assertLess(idx_contract, idx_psql)

    def test_fallback_and_contract_messages_present(self):
        text = self._script_text()
        for marker in (
            "использую psql-сигнатуру",
            "Контрактный путь (/state)",
            "прогон пустой",
            'state_contract.py" once',
            'state_contract.py" poll',
            "${RUN_ID:+--run-id",
            "Пре-проба /state",
            "state_gate_fresh",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, text)

    def test_defaults_declared(self):
        text = self._script_text()
        self.assertIn('STATE_API_BASE="${STATE_API_BASE:-http://benchmark-state:8082}"', text)
        self.assertIn('STATE_POLL_INTERVAL_SEC="${STATE_POLL_INTERVAL_SEC:-5}"', text)
        self.assertIn('RUN_ID="${RUN_ID:-}"', text)

    # --- Гейт свежести state_gate_fresh (контракт v2, дефект D1) ---

    def _gate(self, poll_ok, row_count, resolved_run, prev_run, prev_count, explicit_run=""):
        func = self._extract_function("state_gate_fresh")
        script = (
            '%s\n'
            'if state_gate_fresh "%s" "%s" "%s" "%s" "%s" "%s"; then\n'
            '  echo FRESH\n'
            'else\n'
            '  echo STALE\n'
            'fi'
        ) % (func, poll_ok, row_count, resolved_run, prev_run, prev_count, explicit_run)
        proc = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout.strip(), proc.stderr

    def test_gate_new_run_is_fresh(self):
        # Разрешённый runId отличается от пре-пробы и rowCount вырос: 25 > 5.
        verdict, _ = self._gate("true", 25, "run-2", "run-1", 5)
        self.assertEqual(verdict, "FRESH")

    def test_gate_old_run_is_stale_despite_growth(self):
        # runId совпал с пре-пробой — /state отдал тот же прогон, даже если
        # rowCount больше PREV_COUNT (ложная свежесть по росту отброшена).
        verdict, _ = self._gate("true", 30, "run-1", "run-1", 5)
        self.assertEqual(verdict, "STALE")

    def test_gate_same_runid_no_growth_is_stale(self):
        verdict, _ = self._gate("true", 5, "run-1", "run-1", 5)
        self.assertEqual(verdict, "STALE")

    def test_gate_pre_probe_unavailable_falls_back_to_row_count(self):
        # Пре-проба 404/отказ: PREV_RUN_ID пуст → достаточно rowCount>0,
        # и сообщаем о переключении правила.
        verdict, stderr = self._gate("true", 25, "run-9", "", 0)
        self.assertEqual(verdict, "FRESH")
        self.assertIn("Пре-проба /state недоступна", stderr)
        verdict, _ = self._gate("true", 0, "run-9", "", 0)
        self.assertEqual(verdict, "STALE")

    def test_gate_explicit_run_id_ignores_pre_probe(self):
        # Явный RUN_ID: точечный прогон, свеж = rowCount>0 при любом пре-пробе.
        verdict, _ = self._gate("true", 12, "run-x", "run-y", 999, explicit_run="run-x")
        self.assertEqual(verdict, "FRESH")
        verdict, _ = self._gate("true", 0, "run-x", "run-y", 999, explicit_run="run-x")
        self.assertEqual(verdict, "STALE")

    def test_gate_poll_failure_is_stale(self):
        verdict, _ = self._gate("false", 25, "run-2", "run-1", 5)
        self.assertEqual(verdict, "STALE")
        # Нечисловой rowCount (пустой вывод state_json_field) тоже STALE.
        verdict, _ = self._gate("true", "", "run-2", "run-1", 5)
        self.assertEqual(verdict, "STALE")


if __name__ == "__main__":
    unittest.main()