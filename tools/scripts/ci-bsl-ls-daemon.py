#!/usr/bin/env python3
"""Warm loopback HTTP daemon wrapping bsl-language-server LSP over stdio (#237).

Opt-in accelerator for fast PR diff mode in sonar.yml:
- Keeps one live JVM running bsl-language-server-<ver>-exec.jar in LSP mode.
- Listens only on 127.0.0.1:<port> (default 17837).
- Automatically restarts JVM when .bsl-language-server.json hash changes.
- Converts textDocument/publishDiagnostics into bsl-json.json format compatible
  with tools/scripts/sonar_pr_fast_comment.py.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import unquote, urlparse

SEVERITY_MAP = {
    1: "Error",
    2: "Warning",
    3: "Information",
    4: "Hint",
}


def file_to_uri(path: Path) -> str:
    return path.resolve().as_uri()


def uri_to_norm_path(uri: str) -> str:
    parsed = urlparse(uri)
    raw = unquote(parsed.path)
    if os.name == "nt" and raw.startswith("/") and len(raw) > 2 and raw[2] == ":":
        raw = raw[1:]
    return raw.replace("\\", "/")


def lsp_diag_to_bsl_json(diag: dict[str, Any]) -> dict[str, Any]:
    sev_val = diag.get("severity", 3)
    if isinstance(sev_val, int):
        severity = SEVERITY_MAP.get(sev_val, "Information")
    else:
        severity = str(sev_val)
    code = diag.get("code", "")
    if isinstance(code, dict):
        code = code.get("value", "")
    return {
        "range": diag.get("range", {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 0}}),
        "severity": severity,
        "code": str(code),
        "source": str(diag.get("source", "bsl-language-server")),
        "message": str(diag.get("message", "")),
    }


def build_bsl_json(results: list[tuple[str, list[dict[str, Any]]]]) -> dict[str, Any]:
    return {
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "fileinfos": [
            {
                "path": path.replace("\\", "/"),
                "mdoRef": "",
                "diagnostics": [lsp_diag_to_bsl_json(d) for d in diags],
            }
            for path, diags in results
        ],
    }


def encode_lsp_message(obj: dict[str, Any]) -> bytes:
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
    return header + body


def read_lsp_message(stream: Any) -> dict[str, Any] | None:
    headers: dict[str, str] = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        if line in (b"\r\n", b"\n"):
            break
        decoded = line.decode("ascii", errors="replace").strip()
        if ":" in decoded:
            k, v = decoded.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    length = int(headers.get("content-length", "0"))
    if length <= 0:
        return None
    body = stream.read(length)
    if len(body) < length:
        return None
    return json.loads(body.decode("utf-8"))


def sha256_file(path: Path) -> str:
    if not path.is_file():
        return ""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


class BslLspSession:
    """Manages one live bsl-language-server LSP process."""

    def __init__(self, java_exe: Path, jar_path: Path, cfg_path: Path | None = None) -> None:
        self.java_exe = java_exe
        self.jar_path = jar_path
        self.cfg_path = cfg_path
        self.cfg_hash = ""
        self.proc: subprocess.Popen[bytes] | None = None
        self.reader_thread: threading.Thread | None = None
        self.msg_id = 0
        self.lock = threading.Lock()
        self.responses: dict[int, dict[str, Any]] = {}
        self.diagnostics: dict[str, queue.Queue[list[dict[str, Any]]]] = {}
        self.resp_cond = threading.Condition()
        self.requests = 0
        self.last_error = ""

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _reader_loop(self, proc: subprocess.Popen[bytes]) -> None:
        assert proc.stdout is not None
        while True:
            try:
                msg = read_lsp_message(proc.stdout)
            except Exception as exc:
                self.last_error = f"reader error: {exc}"
                break
            if msg is None:
                break
            if "id" in msg and "method" not in msg:
                with self.resp_cond:
                    self.responses[int(msg["id"])] = msg
                    self.resp_cond.notify_all()
            elif msg.get("method") == "textDocument/publishDiagnostics":
                params = msg.get("params", {})
                norm = uri_to_norm_path(str(params.get("uri", ""))).lower()
                q = self.diagnostics.get(norm)
                if q is not None:
                    q.put(list(params.get("diagnostics", [])))

    def _send(self, obj: dict[str, Any]) -> None:
        if not self.proc or not self.proc.stdin:
            raise RuntimeError("LSP process is not running")
        self.proc.stdin.write(encode_lsp_message(obj))
        self.proc.stdin.flush()

    def _request(self, method: str, params: dict[str, Any], timeout_s: float = 30.0) -> dict[str, Any]:
        self.msg_id += 1
        req_id = self.msg_id
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout_s
        with self.resp_cond:
            while req_id not in self.responses:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"LSP request {method} timed out")
                if not self.is_alive():
                    raise RuntimeError(f"LSP process exited during {method}")
                self.resp_cond.wait(timeout=remaining)
            return self.responses.pop(req_id)

    def start(self, cfg_path: Path | None = None) -> None:
        self.stop()
        if cfg_path is not None:
            self.cfg_path = cfg_path
        args = [
            str(self.java_exe),
            "-XX:+UseParallelGC",
            "-XX:TieredStopAtLevel=1",
            "-Dfile.encoding=UTF-8",
            "-Dsun.jnu.encoding=UTF-8",
            "--enable-native-access=ALL-UNNAMED",
            "-jar",
            str(self.jar_path),
        ]
        if self.cfg_path and self.cfg_path.is_file():
            args += ["-c", str(self.cfg_path)]
            self.cfg_hash = sha256_file(self.cfg_path)
        else:
            self.cfg_hash = ""
        self.proc = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.reader_thread = threading.Thread(target=self._reader_loop, args=(self.proc,), daemon=True)
        self.reader_thread.start()
        self._request(
            "initialize",
            {
                "processId": os.getpid(),
                "rootUri": None,
                "capabilities": {
                    "textDocument": {
                        "publishDiagnostics": {"relatedInformation": True}
                    }
                },
            },
            timeout_s=60.0,
        )
        self._send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        self.last_error = ""

    def stop(self) -> None:
        if self.proc is not None:
            if self.proc.poll() is None:
                try:
                    self._request("shutdown", {}, timeout_s=5.0)
                    self._send({"jsonrpc": "2.0", "method": "exit", "params": {}})
                    self.proc.wait(timeout=5)
                except Exception:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
            for stream in (self.proc.stdin, self.proc.stdout):
                if stream:
                    try:
                        stream.close()
                    except OSError:
                        pass
            self.proc = None

    def analyze(self, files: list[str], cfg_path: str = "", timeout_s: float = 30.0) -> tuple[int, dict[str, Any]]:
        t0 = time.monotonic()
        with self.lock:
            cfg = Path(cfg_path) if cfg_path else self.cfg_path
            new_hash = sha256_file(cfg) if cfg else ""
            if not self.is_alive() or (cfg and new_hash != self.cfg_hash):
                try:
                    self.start(cfg)
                except Exception as exc:
                    self.last_error = str(exc)
                    return 503, {"ok": False, "fallback": True, "reason": str(exc)}

            results: list[tuple[str, list[dict[str, Any]]]] = []
            try:
                for raw_path in files:
                    p = Path(raw_path)
                    if not p.is_file():
                        continue
                    uri = file_to_uri(p)
                    norm = uri_to_norm_path(uri).lower()
                    q: queue.Queue[list[dict[str, Any]]] = queue.Queue()
                    self.diagnostics[norm] = q
                    try:
                        text = p.read_text(encoding="utf-8-sig")
                        self._send(
                            {
                                "jsonrpc": "2.0",
                                "method": "textDocument/didOpen",
                                "params": {
                                    "textDocument": {
                                        "uri": uri,
                                        "languageId": "bsl",
                                        "version": 1,
                                        "text": text,
                                    }
                                },
                            }
                        )
                        diags = q.get(timeout=timeout_s)
                        self._send(
                            {
                                "jsonrpc": "2.0",
                                "method": "textDocument/didClose",
                                "params": {"textDocument": {"uri": uri}},
                            }
                        )
                        results.append((str(p), diags))
                    finally:
                        self.diagnostics.pop(norm, None)
            except Exception as exc:
                self.last_error = str(exc)
                self.stop()
                return 500, {"ok": False, "fallback": True, "reason": str(exc)}

            self.requests += 1
            return 200, {
                "ok": True,
                "elapsed_s": round(time.monotonic() - t0, 2),
                "files": len(results),
                "report": build_bsl_json(results),
            }


def make_handler(session: BslLspSession, token: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, obj: dict[str, Any]) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _authorized(self) -> bool:
            if not token:
                return True
            return hmac.compare_digest(self.headers.get("X-CI-Token", ""), token)

        def log_message(self, format: str, *args: Any) -> None:
            sys.stderr.write(f"[ci-bsl-ls-daemon] {format % args}\n")

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(
                    200,
                    {
                        "status": "ok" if session.is_alive() else "starting",
                        "ready": session.is_alive(),
                        "pid": os.getpid(),
                        "java_pid": session.proc.pid if session.is_alive() and session.proc else None,
                        "cfg_hash": session.cfg_hash,
                        "requests": session.requests,
                        "last_error": session.last_error,
                    },
                )
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            if self.path != "/analyze":
                self._send_json(404, {"error": "not found"})
                return
            if not self._authorized():
                self._send_json(401, {"ok": False, "error": "unauthorized"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError as exc:
                self._send_json(400, {"ok": False, "error": f"bad json: {exc}"})
                return
            files = payload.get("files", [])
            if not isinstance(files, list):
                self._send_json(400, {"ok": False, "error": "files must be a list"})
                return
            code, resp = session.analyze(
                [str(f) for f in files],
                cfg_path=str(payload.get("cfg_path", "")),
                timeout_s=float(payload.get("timeout_s", 30.0)),
            )
            self._send_json(code, resp)

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="Warm BSL LS LSP loopback daemon (#237)")
    parser.add_argument("--java", default="java", help="Path to java.exe")
    parser.add_argument("--jar", required=True, help="Path to bsl-language-server-<ver>-exec.jar")
    parser.add_argument("--config", default="", help="Optional default .bsl-language-server.json")
    parser.add_argument("--port", type=int, default=17837)
    parser.add_argument("--token-file", default="")
    args = parser.parse_args()

    token = os.environ.get("CI_BSL_LS_DAEMON_TOKEN", "")
    if args.token_file and Path(args.token_file).is_file():
        token = Path(args.token_file).read_text(encoding="utf-8").strip()

    cfg = Path(args.config) if args.config else None
    session = BslLspSession(Path(args.java), Path(args.jar), cfg_path=cfg)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(session, token))
    threading.Thread(target=session.start, daemon=True).start()
    print(f"[ci-bsl-ls-daemon] listening on http://127.0.0.1:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        session.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
