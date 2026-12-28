import json
from pathlib import Path
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import MagicMock
from urllib.request import Request, urlopen
from urllib.error import HTTPError

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import importlib.util

spec = importlib.util.spec_from_file_location("ci_edt_daemon", SCRIPTS / "ci-edt-daemon.py")
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


class TestCiEdtDaemon(unittest.TestCase):
    def test_classify_changes_bsl_and_form_allowed(self):
        prev = {"edt/benchmark/src/a.bsl": "1", "edt/benchmark/src/f.form": "2"}
        nxt = {"edt/benchmark/src/a.bsl": "3", "edt/benchmark/src/f.form": "4"}
        safe, changed, reason = mod.classify_changes(prev, nxt)
        self.assertTrue(safe)
        self.assertEqual(set(changed), set(nxt.keys()))
        self.assertEqual(reason, "ok")

    def test_classify_changes_rejects_mdo_and_file_set_change(self):
        prev = {"edt/benchmark/src/a.bsl": "1", "edt/benchmark/src/obj.mdo": "2"}
        safe, _, reason = mod.classify_changes(
            prev, {"edt/benchmark/src/a.bsl": "1", "edt/benchmark/src/obj.mdo": "9"}
        )
        self.assertFalse(safe)
        self.assertTrue(reason.startswith("non-incremental-file:"))

        safe2, _, reason2 = mod.classify_changes(prev, {"edt/benchmark/src/a.bsl": "1"})
        self.assertFalse(safe2)
        self.assertEqual(reason2, "project-file-set-changed")

    def test_http_health_and_auth(self):
        session = MagicMock()
        session.is_alive.return_value = True
        session.proc = MagicMock(pid=4242)
        session.requests = 3
        session.last_error = ""
        session.handle_run.return_value = (200, {"ok": True, "elapsed_s": 1.2})

        srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.make_handler(session, "secret"))
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["status"], "ok")
                self.assertEqual(data["requests"], 3)

            req_bad = Request(
                f"http://127.0.0.1:{port}/run",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(req_bad, timeout=2)
            self.assertEqual(ctx.exception.code, 401)

            req_ok = Request(
                f"http://127.0.0.1:{port}/run",
                data=b"{}",
                headers={"Content-Type": "application/json", "X-CI-Token": "secret"},
                method="POST",
            )
            with urlopen(req_ok, timeout=2) as resp:
                self.assertEqual(resp.status, 200)
                self.assertTrue(json.loads(resp.read().decode("utf-8"))["ok"])
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
