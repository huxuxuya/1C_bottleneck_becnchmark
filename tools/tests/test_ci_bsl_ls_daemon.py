import importlib.util
import io
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import threading
import unittest
from unittest.mock import MagicMock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
spec = importlib.util.spec_from_file_location("ci_bsl_ls_daemon", SCRIPTS / "ci-bsl-ls-daemon.py")
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


class TestCiBslLsDaemon(unittest.TestCase):
    def test_lsp_framing_roundtrip(self):
        msg = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"name": "тест"}}
        raw = mod.encode_lsp_message(msg)
        decoded = mod.read_lsp_message(io.BytesIO(raw))
        self.assertEqual(decoded, msg)

    def test_lsp_diag_conversion(self):
        diags = [
            {
                "range": {"start": {"line": 10, "character": 2}, "end": {"line": 10, "character": 8}},
                "severity": 1,
                "code": {"value": "LineLength"},
                "message": "Too long",
            },
            {
                "range": {"start": {"line": 3, "character": 0}, "end": {"line": 3, "character": 5}},
                "severity": 2,
                "code": "EmptyCodeBlock",
                "message": "Empty",
            },
        ]
        report = mod.build_bsl_json([("C:\\repo\\a.bsl", diags)])
        self.assertEqual(len(report["fileinfos"]), 1)
        fi = report["fileinfos"][0]
        self.assertEqual(fi["path"], "C:/repo/a.bsl")
        self.assertEqual(fi["diagnostics"][0]["severity"], "Error")
        self.assertEqual(fi["diagnostics"][0]["code"], "LineLength")
        self.assertEqual(fi["diagnostics"][1]["severity"], "Warning")
        self.assertEqual(fi["diagnostics"][1]["range"]["start"]["line"], 3)

    def test_http_health_and_analyze_auth(self):
        session = MagicMock()
        session.is_alive.return_value = True
        session.proc = MagicMock(pid=9999)
        session.cfg_hash = "abc123def456"
        session.requests = 7
        session.last_error = ""
        session.analyze.return_value = (200, {"ok": True, "files": 1, "elapsed_s": 0.4, "report": {"fileinfos": []}})

        srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.make_handler(session, "tok"))
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["status"], "ok")
                self.assertEqual(data["cfg_hash"], "abc123def456")

            req_bad = Request(
                f"http://127.0.0.1:{port}/analyze",
                data=json.dumps({"files": []}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req_bad, timeout=2)
            self.assertEqual(ctx.exception.code, 401)

            req_ok = Request(
                f"http://127.0.0.1:{port}/analyze",
                data=json.dumps({"files": ["C:/a.bsl"]}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-CI-Token": "tok"},
                method="POST",
            )
            with urlopen(req_ok, timeout=2) as resp:
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(body["ok"])
                self.assertEqual(body["files"], 1)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
