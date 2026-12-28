#!/usr/bin/env python3
"""Warm loopback HTTP daemon wrapping interactive 1cedtcli.exe for Windows CI (#236).

Opt-in accelerator:
- Listens only on 127.0.0.1:<port> (default 17836).
- Keeps one warm 1cedtcli.exe process with a dedicated workspace.
- Handles incremental sync + export + validate for existing .bsl/.form edits.
- Returns HTTP 409 {"fallback": true, ...} on structural/metadata changes so
  ci-edt-validate-export.ps1 transparently falls back to cold 1cedtcli.exe.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

PROJECTS = ("benchmark", "BenchmarkTests")
ALLOWED_EXTS = {".bsl", ".form"}


def hash_project_tree(root: Path, projects: tuple[str, ...] = PROJECTS) -> dict[str, str]:
    """Return {posix_rel_path: sha256} for all files inside edt/<project>."""
    out: dict[str, str] = {}
    for proj in projects:
        base = root / "edt" / proj
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file():
                rel = path.relative_to(root).as_posix()
                out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def classify_changes(
    prev_state: dict[str, str], next_state: dict[str, str]
) -> tuple[bool, list[str], str]:
    """Check whether changes are safe for warm EDT incremental run.

    Returns (is_safe, changed_paths, reason).
    """
    if prev_state.keys() != next_state.keys():
        return False, [], "project-file-set-changed"
    changed = [p for p in next_state if next_state[p] != prev_state[p]]
    non_incremental = [p for p in changed if Path(p).suffix.lower() not in ALLOWED_EXTS]
    if non_incremental:
        return False, changed, f"non-incremental-file:{non_incremental[0]}"
    return True, changed, "ok"


class EdtSession:
    """Manages one interactive 1cedtcli.exe process."""

    def __init__(
        self,
        edt_cli: Path,
        ws_dir: Path,
        seed_repo: Path | None = None,
        timeout_s: int = 1800,
    ) -> None:
        self.edt_cli = edt_cli
        self.ws_dir = ws_dir
        self.seed_repo = seed_repo
        self.timeout_s = timeout_s
        self.edt_root = ws_dir.parent / "edt-daemon-projects"
        self.log_path = ws_dir / "daemon-cli.log"
        self.proc: subprocess.Popen[bytes] | None = None
        self.state: dict[str, str] = {}
        self.requests = 0
        self.started_at = 0.0
        self.last_error = ""
        self.lock = threading.Lock()

    def _prepare_workspace(self) -> None:
        prefs = self.ws_dir / ".metadata/.plugins/org.eclipse.core.runtime/.settings"
        prefs.mkdir(parents=True, exist_ok=True)
        (prefs / "org.eclipse.core.resources.prefs").write_text(
            "eclipse.preferences.version=1\nrefresh.enabled=true\n",
            encoding="utf-8",
        )
        if self.seed_repo and self.seed_repo.is_dir():
            for proj in PROJECTS:
                src = self.seed_repo / "edt" / proj
                dst = self.edt_root / "edt" / proj
                if src.is_dir() and not dst.is_dir():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(src, dst)
            self.state = hash_project_tree(self.edt_root)

    def start(self) -> None:
        self.stop()
        self._prepare_workspace()
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("wb") as log_f:
            self.proc = subprocess.Popen(
                [str(self.edt_cli), "-data", str(self.ws_dir), "-timeout", str(self.timeout_s)],
                stdin=subprocess.PIPE,
                stdout=log_f,
                stderr=subprocess.STDOUT,
                cwd=str(self.edt_cli.parent),
            )
        self.started_at = time.monotonic()
        self._wait_prompt(0, self.started_at + 120)
        self.last_error = ""

    def stop(self) -> None:
        if self.proc is not None:
            if self.proc.poll() is None:
                try:
                    if self.proc.stdin:
                        self.proc.stdin.write(b"exit --yes\n")
                        self.proc.stdin.flush()
                    self.proc.wait(timeout=15)
                except (BrokenPipeError, OSError, subprocess.TimeoutExpired):
                    self.proc.kill()
                    self.proc.wait(timeout=5)
            if self.proc.stdin:
                try:
                    self.proc.stdin.close()
                except OSError:
                    pass
            self.proc = None

    def is_alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _wait_prompt(self, offset: int, deadline: float) -> None:
        assert self.proc is not None
        while self.proc.poll() is None and time.monotonic() < deadline:
            if self.log_path.is_file():
                with self.log_path.open("rb") as f:
                    f.seek(offset)
                    chunk = f.read()
                if b"1C:EDT>" in chunk:
                    return
            time.sleep(0.25)
        raise TimeoutError(f"1cedtcli prompt timeout; see {self.log_path}")

    def _run_cmd(self, cmd: str, timeout_s: int = 180) -> None:
        if not self.is_alive() or self.proc is None or self.proc.stdin is None:
            raise RuntimeError("1cedtcli process is not running")
        offset = self.log_path.stat().st_size if self.log_path.is_file() else 0
        self.proc.stdin.write((cmd + "\n").encode("utf-8"))
        self.proc.stdin.flush()
        self._wait_prompt(offset, time.monotonic() + timeout_s)

    def _sync_from(self, repo_root: Path) -> tuple[bool, list[str], str]:
        target = hash_project_tree(repo_root)
        if not self.state:
            # First request initializes the working copy.
            for proj in PROJECTS:
                src = repo_root / "edt" / proj
                dst = self.edt_root / "edt" / proj
                if dst.exists():
                    shutil.rmtree(dst)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src, dst)
            self.state = target
            return False, [], "cold-seed-needs-fallback"

        safe, changed, reason = classify_changes(self.state, target)
        if not safe:
            return False, changed, reason

        for rel in changed:
            src = repo_root / rel
            dst = self.edt_root / rel
            shutil.copy2(src, dst)
        self.state = target
        return True, changed, "ok"

    def handle_run(self, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        t0 = time.monotonic()
        repo_root = Path(str(payload.get("repo_root", "")))
        if not repo_root.is_dir():
            return 400, {"ok": False, "error": f"repo_root not found: {repo_root}"}

        with self.lock:
            if not self.is_alive():
                try:
                    self.start()
                except Exception as exc:
                    self.last_error = str(exc)
                    return 503, {"ok": False, "fallback": True, "reason": str(exc)}

            safe, changed, reason = self._sync_from(repo_root)
            if not safe:
                return 409, {"ok": False, "fallback": True, "reason": reason}

            if changed:
                # Allow Eclipse resource refresh thread to observe external writes.
                time.sleep(1.0)

            cmds: list[str] = []
            bench_proj = (self.edt_root / "edt/benchmark").as_posix()
            tests_proj = (self.edt_root / "edt/BenchmarkTests").as_posix()
            if payload.get("need_cf"):
                xml_cf = Path(payload["xml_cf_out"]).as_posix()
                val_cf = Path(payload["val_cf_out"]).as_posix()
                Path(payload["xml_cf_out"]).mkdir(parents=True, exist_ok=True)
                Path(payload["val_cf_out"]).parent.mkdir(parents=True, exist_ok=True)
                cmds.append(f'export --project "{bench_proj}" --configuration-files "{xml_cf}"')
                cmds.append(f'validate --file "{val_cf}" --project-list "{bench_proj}"')
            if payload.get("need_cfe_xml"):
                xml_cfe = Path(payload["xml_cfe_out"]).as_posix()
                Path(payload["xml_cfe_out"]).mkdir(parents=True, exist_ok=True)
                cmds.append(f'export --project "{tests_proj}" --configuration-files "{xml_cfe}"')
            if payload.get("need_cfe_val"):
                val_cfe = Path(payload["val_cfe_out"]).as_posix()
                Path(payload["val_cfe_out"]).parent.mkdir(parents=True, exist_ok=True)
                cmds.append(f'validate --file "{val_cfe}" --project-list "{tests_proj}"')

            try:
                for cmd in cmds:
                    self._run_cmd(cmd, timeout_s=int(payload.get("timeout_s", 180)))
            except Exception as exc:
                self.last_error = str(exc)
                self.stop()
                return 500, {"ok": False, "fallback": True, "reason": str(exc)}

            self.requests += 1
            return 200, {
                "ok": True,
                "changed": len(changed),
                "commands": len(cmds),
                "elapsed_s": round(time.monotonic() - t0, 2),
                "requests": self.requests,
            }


def make_handler(session: EdtSession, token: str) -> type[BaseHTTPRequestHandler]:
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
            hdr = self.headers.get("X-CI-Token", "")
            return hmac.compare_digest(hdr, token)

        def log_message(self, format: str, *args: Any) -> None:
            sys.stderr.write(f"[ci-edt-daemon] {format % args}\n")

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(
                    200,
                    {
                        "status": "ok" if session.is_alive() else "starting",
                        "ready": session.is_alive(),
                        "pid": os.getpid(),
                        "edt_pid": session.proc.pid if session.is_alive() and session.proc else None,
                        "requests": session.requests,
                        "last_error": session.last_error,
                    },
                )
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            if self.path != "/run":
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
            code, resp = session.handle_run(payload)
            self._send_json(code, resp)

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="Warm 1cedtcli loopback daemon (#236)")
    parser.add_argument("--edt-cli", required=True, help="Path to 1cedtcli.exe")
    parser.add_argument("--workspace", default=r"C:\ci-cache\edt-daemon-ws")
    parser.add_argument("--seed-repo", default="", help="Optional repo path to pre-seed projects")
    parser.add_argument("--port", type=int, default=17836)
    parser.add_argument("--token-file", default="")
    args = parser.parse_args()

    token = os.environ.get("CI_EDT_DAEMON_TOKEN", "")
    if args.token_file and Path(args.token_file).is_file():
        token = Path(args.token_file).read_text(encoding="utf-8").strip()

    seed = Path(args.seed_repo) if args.seed_repo else None
    session = EdtSession(Path(args.edt_cli), Path(args.workspace), seed_repo=seed)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(session, token))
    threading.Thread(target=session.start, daemon=True).start()
    print(f"[ci-edt-daemon] listening on http://127.0.0.1:{args.port}", flush=True)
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
