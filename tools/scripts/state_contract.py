#!/usr/bin/env python3
"""Опрос логического контракта /state у sidecar'а бенчмарка (issue #32, путь2).

Контракт (зафиксирован в задаче, реализует benchmark-integration):
  GET {base}/state[?runId=<id>]
    200: {"ok":true,"runId":"...","status":"Завершён|Частично завершён|Выполняется|",
          "startedUtc":ISO|null,"finishedUtc":ISO|null,"rowCount":N,
          "metrics":[{"code":"...","value":N,"unit":null}],
          "discovery":{"documentTable":"...","resultTable":"..."}}
    404: {"ok":false,"error":"run_not_found"}
    500: {"ok":false,"error":"..."}

Режимы CLI:
  once  --base URL [--run-id ID] [--timeout SEC]
        Один запрос. Exit 0 — валидный 200-пейлоад; exit 2 — отказ.
  poll  --base URL [--run-id ID] [--timeout SEC] [--interval SEC]
        Опрос каждые interval секунд до терминального статуса
        («Завершён», «Частично завершён»). Exit 0 — терминальный статус;
        exit 2 — таймаут либо 3 подряд отказа (соединение/HTTP/бизнес).

Всегда печатает один JSON-объект в stdout:
  успех:   {"ok":true,"reason":null,"status":...,"rowCount":N,...}
  отказ:   {"ok":false,"reason":"connection|http_404|http_5xx|bad_payload|timeout",
            "error":"...","last":<последний успешный пейлоад>|null}
В контейнере нет jq — разбор делает вызывающий bash-скрипт инлайн-python.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TERMINAL_STATUSES = frozenset({"Завершён", "Частично завершён"})
KNOWN_STATUSES = TERMINAL_STATUSES | frozenset({"Выполняется", ""})
MAX_CONSECUTIVE_FAILURES = 3


def parse_state(payload):
    """Валидирует тело ответа /state. Никогда не выходит из процесса.

    Возвращает нормализованный словарь: при успехе {"ok":True,...},
    при отказе {"ok":False,"reason":...,"error":...}.
    """
    try:
        data = json.loads(payload.decode("utf-8") if isinstance(payload, bytes) else payload)
    except Exception as exc:
        return {"ok": False, "reason": "bad_payload", "error": "невалидный JSON: %s" % exc}
    if not isinstance(data, dict):
        return {"ok": False, "reason": "bad_payload", "error": "корень ответа — не объект"}
    if data.get("ok") is False:
        err = data.get("error")
        reason = "http_404" if err == "run_not_found" else "http_5xx"
        return {"ok": False, "reason": reason, "error": err or "ok:false без поля error"}
    if data.get("ok") is not True:
        return {"ok": False, "reason": "bad_payload", "error": "поле ok отсутствует или не булево"}
    status = data.get("status")
    if status not in KNOWN_STATUSES:
        return {"ok": False, "reason": "bad_payload", "error": "неизвестный статус: %r" % (status,)}
    row_count = data.get("rowCount")
    if not isinstance(row_count, int) or isinstance(row_count, bool) or row_count < 0:
        return {"ok": False, "reason": "bad_payload", "error": "rowCount не целое >= 0: %r" % (row_count,)}
    metrics = data.get("metrics")
    if metrics is None:
        metrics = []
    if not isinstance(metrics, list):
        return {"ok": False, "reason": "bad_payload", "error": "metrics — не список"}
    discovery = data.get("discovery")
    if not isinstance(discovery, dict):
        discovery = {}
    return {
        "ok": True,
        "reason": None,
        "error": None,
        "status": status,
        "runId": data.get("runId"),
        "startedUtc": data.get("startedUtc"),
        "finishedUtc": data.get("finishedUtc"),
        "rowCount": row_count,
        "metrics": metrics,
        "discovery": discovery,
    }


def fetch(base, run_id=None, timeout=5.0):
    """Один GET /state. Возвращает (код_статуса_или_None, тело_байт_или_ошибка)."""
    url = base.rstrip("/") + "/state"
    if run_id:
        url += "?" + urllib.parse.urlencode({"runId": run_id})
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except Exception:
            body = b""
        return exc.code, body
    except Exception as exc:
        return None, str(exc).encode("utf-8", "replace")


def _emit_ok(parsed):
    print(json.dumps(parsed, ensure_ascii=False))
    sys.exit(0)


def _emit_fail(reason, error=None, last=None):
    print(json.dumps({"ok": False, "reason": reason, "error": error, "last": last}, ensure_ascii=False))
    sys.exit(2)


def cmd_once(args):
    code, body = fetch(args.base, args.run_id, timeout=args.timeout)
    if code is None:
        _emit_fail("connection", body.decode("utf-8", "replace")[:300])
    if code == 200:
        parsed = parse_state(body)
        if parsed["ok"]:
            _emit_ok(parsed)
        _emit_fail(parsed["reason"], parsed.get("error"))
    if code == 404:
        err = None
        try:
            data = json.loads(body.decode("utf-8"))
            if isinstance(data, dict):
                err = data.get("error")
        except Exception:
            pass
        _emit_fail("http_404", err or "HTTP 404")
    _emit_fail("http_5xx", "HTTP %d: %r" % (code, body[:300]))


def cmd_poll(args):
    deadline = time.monotonic() + args.timeout
    consecutive = 0
    last = None
    while time.monotonic() < deadline:
        code, body = fetch(args.base, args.run_id, timeout=min(args.interval, max(1.0, args.timeout)))
        parsed = None
        if code == 200:
            parsed = parse_state(body)
            if parsed["ok"]:
                consecutive = 0
                last = parsed
                if parsed["status"] in TERMINAL_STATUSES:
                    _emit_ok(parsed)
            else:
                consecutive += 1
                last = parsed
        elif code is None:
            consecutive += 1
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                _emit_fail("connection", body.decode("utf-8", "replace")[:300], last)
        else:
            consecutive += 1
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                reason = "http_404" if code == 404 else "http_5xx"
                _emit_fail(reason, "HTTP %d" % code, last)
        if consecutive >= MAX_CONSECUTIVE_FAILURES and parsed is not None and not parsed["ok"]:
            _emit_fail(parsed["reason"], parsed.get("error"), last)
        time.sleep(args.interval)
    _emit_fail("timeout", "терминальный статус не достигнут за %s с" % args.timeout, last)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("once", "poll"):
        p = sub.add_parser(name)
        p.add_argument("--base", required=True, help="базовый URL sidecar, например http://benchmark-state:8082")
        p.add_argument("--run-id", default=None, help="RUN_ID прогона; пусто = «последний прогон» по контракту")
        p.add_argument("--timeout", type=float, default=5.0)
        if name == "poll":
            p.add_argument("--interval", type=float, default=5.0)
    args = parser.parse_args(argv)
    if args.mode == "once":
        cmd_once(args)
    else:
        cmd_poll(args)


if __name__ == "__main__":
    main()