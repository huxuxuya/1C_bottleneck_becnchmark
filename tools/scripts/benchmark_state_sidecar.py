#!/usr/bin/env python3
"""benchmark_state_sidecar.py — HTTP-сайдкар состояния прогонов 1С-бенчмарка.

Задача #32-путь2: заменить сырые имена _inforgNNN/_fldNNN в
capture-ui-screenshots.sh живым чтением postgres без HTTP-публикации 1С.

Только stdlib. SQL выполняется через psql (subprocess), если бинарник есть
в PATH (контейнер postgres, хост с Homebrew). В образов python:*-alpine
psql нет — там используется минимальный wire-протокол PostgreSQL
(startup + trust/MD5-аутентификация + simple query, только текстовый формат).

GET /health                          -> {"ok": true}
GET /state                            -> режим «последний прогон»: для каждой
                                          ^_document[0-9]+$ таблице верхние 20
                                          строк по первой timestamp-колонке DESC,
                                          таблицы по убыванию максимума времени,
                                          первое _fld-значение в UUID-формате
GET /state?runId=<uuid>              -> контракт из задачи #32-путь2:
  200 {"ok":true,"runId":...,"status":...,"startedUtc":...,"finishedUtc":...,
       "rowCount":N,"metrics":[{"code","value","unit"}],
       "discovery":{"documentTable","resultTable"}}
  rowCount = число строк discovery.resultTable, сматчивших runId (метрики —
  отдельное поле, на rowCount не влияет).
  finishedUtc: максимум остальных timestamp-колонок строки (сравнение через
  datetime в UTC), если строго больше startedUtc, иначе null.
  404 {"ok":false,"error":"run_not_found"}
  500 {"ok":false,"error":"..."}

Env: STATE_PORT (дефолт 8082), PGHOST (дефолт postgres), PGPORT (5432),
PGUSER (postgres), PGPASSWORD (postgres), PGDATABASE (benchmark_ib).
"""

import hashlib
import json
import os
import re
import shutil
import socket
import struct
import subprocess
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

RUN_ID_RE = re.compile(r"^[0-9A-Za-z_-]{1,128}$")
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                      re.IGNORECASE)
DOC_TABLE_RE = re.compile(r"^_document[0-9]+$")
RESULT_TABLE_RE = re.compile(r"^_inforg[0-9]+$")
FLD_COL_RE = re.compile(r"^_fld[0-9]+$")
TOP_N_PER_TABLE = 20

STATUS_VALUES = {"Выполняется", "Завершён", "Частично завершён"}
STRING_TYPES = {
    "USER-DEFINED", "character varying", "text", "character", "bpchar",
    "mvarchar", "varchar",
}
NUMERIC_TYPES = {
    "numeric", "double precision", "real", "integer", "bigint", "smallint",
}
DATE_TYPES = {
    "timestamp without time zone", "timestamp with time zone", "date",
}

PGHOST = os.environ.get("PGHOST", "postgres")
PGPORT = os.environ.get("PGPORT", "5432")
PGUSER = os.environ.get("PGUSER", "postgres")
PGPASSWORD = os.environ.get("PGPASSWORD", "postgres")
PGDATABASE = os.environ.get("PGDATABASE", "benchmark_ib")
STATE_PORT = int(os.environ.get("STATE_PORT", "8082"))


def log(msg):
    print(f"[benchmark-state] {msg}", flush=True)


class PgWire:
    """Минимальный клиент PostgreSQL v3: startup + trust/MD5 + simple query.

    Только текстовый формат (по умолчанию): bytea-колонки отсеиваются по
    information_schema до SELECT, бинарный парсинг не нужен.
    """

    def __init__(self, host, port, user, password, database, timeout=15):
        self._sock = socket.create_connection((host, int(port)), timeout=timeout)
        self._buf = b""
        params = b"user\x00" + user.encode() + b"\x00" + \
                 b"database\x00" + database.encode() + b"\x00\x00"
        self._sock.sendall(struct.pack("!ii", 8 + len(params), 196608) + params)
        self._startup()

    def _recv_exact(self, n):
        while len(self._buf) < n:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise RuntimeError("postgres connection closed")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _msg(self):
        tag = self._recv_exact(1)
        length = struct.unpack("!i", self._recv_exact(4))[0]
        return tag, self._recv_exact(length - 4)

    def _startup(self):
        while True:
            tag, body = self._msg()
            if tag == b"R":
                code = struct.unpack("!i", body[:4])[0]
                if code == 0:  # AuthenticationOk
                    continue
                if code == 5:  # MD5
                    digest = hashlib.md5((PGPASSWORD + PGUSER).encode()).hexdigest()
                    salt = body[4:8]
                    resp = b"md5" + hashlib.md5(digest.encode() + salt).hexdigest().encode() + b"\x00"
                    self._sock.sendall(b"p" + struct.pack("!i", 4 + len(resp)) + resp)
                    continue
                raise RuntimeError(f"unsupported postgres auth code {code}")
            if tag == b"E":
                raise RuntimeError("startup error: " + body.decode("utf-8", "replace"))
            if tag == b"Z":  # ReadyForQuery
                return

    def query(self, sql):
        payload = sql.encode("utf-8") + b"\x00"
        self._sock.sendall(b"Q" + struct.pack("!i", 4 + len(payload)) + payload)
        rows = []
        while True:
            tag, body = self._msg()
            if tag == b"D":
                nfields = struct.unpack("!h", body[:2])[0]
                values, off = [], 2
                for _ in range(nfields):
                    flen = struct.unpack("!i", body[off:off + 4])[0]
                    off += 4
                    if flen < 0:
                        values.append("")
                    else:
                        values.append(body[off:off + flen].decode("utf-8", "replace"))
                        off += flen
                rows.append(values)
            elif tag == b"E":
                raise RuntimeError("query error: " + body.decode("utf-8", "replace"))
            elif tag == b"Z":
                return rows


def psql_query(sql):
    """Выполнить SQL: psql через subprocess, иначе wire-протокол. TSV-строки."""
    psql = shutil.which("psql")
    if psql:
        env = dict(os.environ, PGPASSWORD=PGPASSWORD)
        proc = subprocess.run(
            [psql, "-h", PGHOST, "-p", PGPORT, "-U", PGUSER, "-d", PGDATABASE,
             "-At", "-F", "\t", "-q", "-v", "ON_ERROR_STOP=1", "--no-psqlrc", "-c", sql],
            capture_output=True, text=True, env=env, timeout=60,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"psql failed rc={proc.returncode}: {proc.stderr.strip()[:500]}")
        return [line for line in proc.stdout.splitlines() if line != ""]
    conn = PgWire(PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE)
    try:
        return ["\t".join(row) for row in conn.query(sql)]
    finally:
        conn._sock.close()


def sql_like(value):
    """Экранировать значение для LIKE ... ESCAPE '\'."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def sql_str(value):
    """Экранировать значение для литерала в одинарных кавычках."""
    return value.replace("'", "''")


def parse_ts(ts_text):
    """'YYYY-MM-DD[ T]HH:MM:SS[.fff][±HH[:MM]|Z]' -> datetime в UTC.

    Наивные таймстемпы считаются UTC; значения с смещением конвертируются
    в UTC вычитанием смещения. Фрактальные секунды сохраняются.
    """
    ts_text = (ts_text or "").strip()
    if not ts_text:
        return None
    m = re.match(
        r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(\.\d+)?\s*([+-]\d{2}:?\d{2}|Z)?$",
        ts_text)
    if not m:
        return None
    try:
        dt = datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    if m.group(3):
        dt = dt.replace(microsecond=int(round(float(m.group(3)) * 1_000_000)))
    tz = m.group(4)
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1
        body = tz[1:].replace(":", "")
        dt -= sign * timedelta(hours=int(body[:2]), minutes=int(body[2:]))
    return dt.replace(tzinfo=timezone.utc)


def fmt_iso(dt):
    """datetime -> валидный ISO-8601 с Z и фрактальными секундами."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    out = dt.strftime("%Y-%m-%dT%H:%M:%S")
    if dt.microsecond:
        out += ".%06d" % dt.microsecond
    return out + "Z"


def to_iso(ts_text):
    """Текст таймстемпа -> ISO-8601 с Z (конвертация в UTC), либо None."""
    return fmt_iso(parse_ts(ts_text))


def load_columns():
    """table -> [{column, data_type, ordinal}] по всем таблицам-кандидатам."""
    rows = psql_query(
        "SELECT table_name, column_name, data_type, ordinal_position "
        "FROM information_schema.columns "
        "WHERE table_schema='public' "
        "AND (table_name ~ '^_document[0-9]+$' OR table_name ~ '^_inforg[0-9]+$') "
        "ORDER BY table_name, ordinal_position"
    )
    tables = {}
    for row in rows:
        parts = row.split("\t")
        if len(parts) != 4:
            continue
        tname, cname, dtype, ordinal = parts
        tables.setdefault(tname, []).append(
            {"column": cname, "type": dtype, "ordinal": int(ordinal)})
    return tables


def best_column_for_table(table, columns, run_id):
    """Максимум строк, где хотя бы одна _fld-колонка содержит runId.

    Возвращает (best_col_name, match_count) по максимому совпадений;
    при равном числе — меньший ordinal (детерминизм).
    """
    fld_cols = [c for c in columns if FLD_COL_RE.match(c["column"])]
    if not fld_cols:
        return None, 0
    like = f"%{sql_like(run_id)}%"
    filters = ", ".join(
        f"count(*) FILTER (WHERE \"{c['column']}\"::text LIKE '{like}' ESCAPE '\\') AS c{i}"
        for i, c in enumerate(fld_cols)
    )
    rows = psql_query(f'SELECT {filters} FROM "{table}"')
    if not rows:
        return None, 0
    counts = [int(x) for x in rows[0].split("\t")]
    best_i = max(range(len(counts)), key=lambda i: (counts[i], -fld_cols[i]["ordinal"]))
    if counts[best_i] == 0:
        return None, 0
    return fld_cols[best_i]["column"], counts[best_i]


def detect(run_id):
    """Обнаружить таблицы и собрать состояние прогона. None если не найдено."""
    tables = load_columns()
    doc_best, res_best = None, None
    for tname, cols in sorted(tables.items()):
        if DOC_TABLE_RE.match(tname):
            col, cnt = best_column_for_table(tname, cols, run_id)
            if col and (doc_best is None or cnt > doc_best[1]):
                doc_best = (tname, cnt, col)
        elif RESULT_TABLE_RE.match(tname):
            col, cnt = best_column_for_table(tname, cols, run_id)
            if col and (res_best is None or cnt > res_best[1]):
                res_best = (tname, cnt, col)
    if doc_best is None or res_best is None:
        return None

    doc_table, _, doc_key_col = doc_best
    res_table, res_cnt, res_key_col = res_best
    like = f"%{sql_like(run_id)}%"
    where = f'"{doc_key_col}"::text LIKE \'{like}\' ESCAPE \'\\\''

    # Колонки документа (без bytea — бинарный мусор в JSON не годится).
    doc_cols = [c for c in tables[doc_table] if c["type"].lower() != "bytea"]
    doc_names = [c["column"] for c in doc_cols]
    sel = ", ".join(f'"{c["column"]}"' for c in doc_cols)
    doc_rows = psql_query(f'SELECT {sel} FROM "{doc_table}" WHERE {where}')
    doc_parsed = [dict(zip(doc_names, row.split("\t"))) for row in doc_rows]

    # Даты: первая timestamp/date-колонка по ordinal_position — startedUtc.
    date_cols = [c for c in tables[doc_table] if c["type"] in DATE_TYPES]
    date_cols.sort(key=lambda c: c["ordinal"])
    ts_col = date_cols[0]["column"] if date_cols else None

    # D4: строки документа сортируются по первой timestamp-колонке DESC;
    # статус берётся из самой свежей строки, где есть известное значение.
    def row_ts(row_vals):
        if ts_col:
            dt = parse_ts(row_vals.get(ts_col, ""))
            if dt is not None:
                return dt
        return datetime.min.replace(tzinfo=timezone.utc)

    doc_parsed.sort(key=row_ts, reverse=True)
    doc_vals = doc_parsed[0] if doc_parsed else {}

    status = ""
    for row_vals in doc_parsed:
        for c in doc_cols:
            if not FLD_COL_RE.match(c["column"]):
                continue
            v = row_vals.get(c["column"], "").strip()
            if v in STATUS_VALUES:
                status = v
                break
        if status:
            break

    # finishedUtc: максимум остальных timestamp-колонок строки, если строго
    # больше startedUtc (сравнение datetime в UTC, не лексикографическое).
    started_utc = to_iso(doc_vals.get(ts_col, "")) if ts_col else None
    started_dt = parse_ts(doc_vals.get(ts_col, "")) if ts_col else None
    finished_utc = None
    if len(date_cols) >= 2:
        candidates = [parse_ts(doc_vals.get(c["column"], "")) for c in date_cols[1:]]
        candidates = [dt for dt in candidates if dt is not None]
        if candidates:
            latest = max(candidates)
            if started_dt is None or latest > started_dt:
                finished_utc = fmt_iso(latest)

    # Метрики: в таблице результатов code — первая строковая колонка после
    # колонки с runId; value — первое числовое значение той же строки.
    res_cols = [c for c in tables[res_table] if c["type"].lower() != "bytea"]
    key_idx = next((i for i, c in enumerate(res_cols) if c["column"] == res_key_col), -1)
    code_col = next((c for c in res_cols[key_idx + 1:] if c["type"] in STRING_TYPES), None)
    val_col = next((c for c in res_cols[key_idx + 1:] if c["type"] in NUMERIC_TYPES), None)
    metrics = []
    if code_col:
        sel_res = ", ".join(f'"{c["column"]}"' for c in res_cols)
        res_where = f'"{res_key_col}"::text LIKE \'{like}\' ESCAPE \'\\\''
        for row in psql_query(f'SELECT {sel_res} FROM "{res_table}" WHERE {res_where}'):
            vals = row.split("\t")
            idx_code = res_cols.index(code_col)
            idx_val = res_cols.index(val_col) if val_col else None
            code = vals[idx_code].strip() if idx_code < len(vals) else ""
            raw_val = vals[idx_val] if idx_val is not None and idx_val < len(vals) else None
            value = None
            if raw_val not in (None, ""):
                try:
                    value = int(raw_val)
                except ValueError:
                    try:
                        value = float(raw_val)
                    except ValueError:
                        value = None
            metrics.append({"code": code, "value": value, "unit": None})

    return {
        "runId": run_id,
        "status": status,
        "startedUtc": started_utc,
        "finishedUtc": finished_utc,
        # rowCount = строки discovery.resultTable, сматчившие runId
        # (cnt лучшего кандидата); метрики — отдельное поле.
        "rowCount": res_cnt,
        "metrics": metrics,
        "discovery": {"documentTable": doc_table, "resultTable": res_table},
    }


def resolve_latest_run_id(tables):
    """Режим «последний прогон».

    Для каждой ^_document[0-9]+$ таблице берутся верхние TOP_N_PER_TABLE строк
    по первой timestamp-колонке DESC; таблицы упорядочиваются по убыванию
    максимума времени; внутри таблицы перебираются все N строк — первое
    _fld-значение в полном UUID-формате побеждает. Верхние N строк закрывают
    ловушку обрезанных токенов (RUN_<uuid>_WAR) в верхней строке служебной
    таблицы по построению, а не случайно. None если UUID не найден нигде.
    """
    candidates = []  # (max_ts, tname, [row dicts, уже по ts DESC])
    for tname in sorted(tables):
        if not DOC_TABLE_RE.match(tname):
            continue
        date_cols = [c for c in tables[tname] if c["type"] in DATE_TYPES]
        if not date_cols:
            continue
        ts_col = min(date_cols, key=lambda c: c["ordinal"])["column"]
        doc_cols = [c for c in tables[tname] if c["type"].lower() != "bytea"]
        sel = ", ".join(f'"{c["column"]}"' for c in doc_cols)
        rows = psql_query(
            f'SELECT {sel} FROM "{tname}" '
            f'ORDER BY "{ts_col}" DESC NULLS LAST LIMIT {TOP_N_PER_TABLE}')
        parsed = [dict(zip([c["column"] for c in doc_cols], row.split("\t")))
                  for row in rows]
        max_dt = datetime.min.replace(tzinfo=timezone.utc)
        for row in parsed:
            dt = parse_ts(row.get(ts_col, ""))
            if dt is not None and dt > max_dt:
                max_dt = dt
        candidates.append((max_dt, tname, parsed))
    candidates.sort(key=lambda item: item[0], reverse=True)
    for _max_dt, _tname, parsed in candidates:
        for row in parsed:
            for col, val in row.items():
                if FLD_COL_RE.match(col):
                    m = UUID_RE.search(val or "")
                    if m:
                        return m.group(0)
    return None


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/health":
                self._send(200, {"ok": True})
            elif parsed.path == "/state":
                qs = parse_qs(parsed.query)
                run_ids = qs.get("runId", [])
                run_id = run_ids[0].strip() if run_ids else ""
                if run_id:
                    if not RUN_ID_RE.match(run_id):
                        self._send(404, {"ok": False, "error": "run_not_found"})
                        return
                    state = detect(run_id)
                else:
                    resolved = resolve_latest_run_id(load_columns())
                    if not resolved:
                        self._send(404, {"ok": False, "error": "run_not_found"})
                        return
                    state = detect(resolved)
                if state is None:
                    self._send(404, {"ok": False, "error": "run_not_found"})
                else:
                    self._send(200, dict(state, ok=True))
            else:
                self._send(404, {"ok": False, "error": "not_found"})
        except Exception as exc:  # noqa: BLE001 — контракт: 500 с текстом ошибки
            log(f"ERROR {self.path}: {exc}")
            self._send(500, {"ok": False, "error": str(exc)[:300]})

    def log_message(self, fmt, *args):
        log(f"{self.address_string()} {fmt % args}")


def main():
    log(f"listening on :{STATE_PORT}, pg={PGHOST}:{PGPORT}/{PGDATABASE}")
    server = ThreadingHTTPServer(("0.0.0.0", STATE_PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()