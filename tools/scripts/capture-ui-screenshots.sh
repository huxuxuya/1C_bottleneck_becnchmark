#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib-1c-bin.sh"
source "$SCRIPT_DIR/lib-ui-fast.sh"

# Запуск клиента 1С в виртуальном экране (Xvfb + openbox) внутри Docker
# и снятие скриншотов формы обработки для визуального контроля UI.

MODE="${MODE:-ibcmd}"
SKIP_BUILD=0
RUN_BENCHMARK=0
SCREEN_RES="${SCREEN_RES:-1440x900x24}"
WAIT_WINDOW_SEC="${WAIT_WINDOW_SEC:-30}"
RUN_WAIT_SEC="${RUN_WAIT_SEC:-8}"
DISPLAY_NUM="${DISPLAY_NUM:-:99}"
INTERACTIVE=0
INTERACT_WAIT_SEC="${INTERACT_WAIT_SEC:-180}"
CAPTURE_TABS=0
DEBUG_TAB_Y=0
SKIP_INITIAL_SCROLL=0
UI_PLAN=""
VERIFY_CLASSIFICATION=0
VERIFY_WAIT_SEC="${VERIFY_WAIT_SEC:-150}"
VERIFY_PASSPORT=0
PASSPORT_WAIT_SEC="${PASSPORT_WAIT_SEC:-90}"
STOP_RUN=0
# Сколько секунд ждать старта фонового прогона (рост строк регистра) перед
# кликом «Стоп». Клик в ещё не стартовавший прогон не доказывает остановку.
STOP_START_TIMEOUT_SEC="${STOP_START_TIMEOUT_SEC:-30}"
# Файловая выгрузка прогона (задача #32, упрощение): 1С при завершении прогона
# пишет JSON (схема BenchmarkRun/1) в /workspace/build/runs/state/<runId>.json;
# каталог смонтирован из корня репозитория, поэтому хост-путь ниже.
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
STATE_EXPORT_DIR="${STATE_EXPORT_DIR:-${REPO_ROOT}/build/runs/state}"
STATE_POLL_INTERVAL_SEC="${STATE_POLL_INTERVAL_SEC:-5}"
# RUN_ID прогона для точечного ожидания его файла выгрузки. Пустой RUN_ID =
# ожидание самого свежего файла, появившегося после клика запуска.
RUN_ID="${RUN_ID:-}"
# Миссия 2 (схема B): клик по единственному главному действию
# «Открыть проверки узкого звена». Клик возможен только после --interactive:
# кнопка появляется лишь при наличии сигнала хуже бюджета (гейт D2).
PRIMARY_ACTION=0
PRIMARY_ACTION_WAIT_SEC="${PRIMARY_ACTION_WAIT_SEC:-3}"
# Дефект #2 (QA): кадры прогресса снимались с фиксированным интервалом и
# оказывались посимвольно одинаковыми. Теперь кадр снимается при реальном
# изменении регистра результатов (см. блок capture в INTERACTIVE-секции);
# PROGRESS_SHOT_AFTER_CLICK_SEC — дедлайн ожидания изменений в секундах.
PROGRESS_SHOT_MAX_FRAMES="${PROGRESS_SHOT_MAX_FRAMES:-8}"
# Координаты дефолт привязан к кадру 1440x900 (кнопка под подсказкой триажа);
# при изменении компоновки сверить с эталонным кадром.
PRIMARY_BTN_X="${PRIMARY_BTN_X:-157}"
PRIMARY_BTN_Y="${PRIMARY_BTN_Y:-561}"
# Все координаты кликов переопределяются переменными окружения; дефолты
# привязаны к текущей компоновке шапки при 1440x900: DIAG_BTN_X/Y — кнопка
# «Полная диагностика + индекс», ADDITIONAL_GROUP_X/Y — ссылка «Дополнительные
# замеры», TAB_DETAILS_X/Y и TAB_FILES_X/Y — вкладки, NATIVE_BTN_X/Y —
# «Расширенный нативный замер CPU», PASSPORT_PANEL_X/Y — панель паспорта,
# STOP_BTN_X/Y — кнопка «Стоп» (тот же ряд шапки, что и DIAG_BTN_X/Y).
# При изменении шапки сверьте дефолты с эталонным кадром (см. runbook).

while [[ $# -gt 0 ]]; do
  case "$1" in
    --mode)
      MODE="${2:?Укажите режим: ibcmd или postgres}"
      shift 2
      ;;
    --skip-build)
      SKIP_BUILD=1
      shift
      ;;
    --run-benchmark)
      RUN_BENCHMARK=1
      shift
      ;;
    --screen)
      SCREEN_RES="${2:?Укажите разрешение, например 1440x900x24}"
      shift 2
      ;;
    --wait)
      WAIT_WINDOW_SEC="${2:?Укажите таймаут ожидания окна в секундах}"
      shift 2
      ;;
    --run-wait)
      RUN_WAIT_SEC="${2:?Укажите время ожидания после запуска теста в секундах}"
      shift 2
      ;;
    --interactive)
      INTERACTIVE=1
      shift
      ;;
    --interact-wait)
      INTERACT_WAIT_SEC="${2:?Укажите таймаут интерактивного ожидания в секундах}"
      shift 2
      ;;
    --capture-tabs)
      CAPTURE_TABS=1
      shift
      ;;
    --no-initial-scroll)
      SKIP_INITIAL_SCROLL=1
      shift
      ;;
    --debug-tabs-y)
      DEBUG_TAB_Y=1
      shift
      ;;
    --ui-plan)
      UI_PLAN="${2:?Укажите путь к плану UI}"
      shift 2
      ;;
    --below-fold)
      BELOW_FOLD=1
      shift
      ;;
    --verify-classification)
      VERIFY_CLASSIFICATION=1
      shift
      ;;
    --verify-wait)
      VERIFY_WAIT_SEC="${2:?Укажите таймаут ожидания прогона в секундах}"
      shift 2
      ;;
    --verify-passport)
      VERIFY_PASSPORT=1
      shift
      ;;
    --stop-run)
      STOP_RUN=1
      shift
      ;;
    --primary-action)
      PRIMARY_ACTION=1
      shift
      ;;
    --primary-action-wait)
      PRIMARY_ACTION_WAIT_SEC="${2:?Укажите таймаут ожидания клика по главному действию в секундах}"
      shift 2
      ;;
    --stop-start-timeout)
      STOP_START_TIMEOUT_SEC="${2:?Укажите таймаут ожидания старта прогона в секундах}"
      shift 2
      ;;
    --passport-wait)
      PASSPORT_WAIT_SEC="${2:?Укажите таймаут ожидания паспорта в секундах}"
      shift 2
      ;;
    *)
      echo "Неизвестный аргумент: $1" >&2
      exit 2
      ;;
  esac
done

if [[ "${INTERACTIVE}" -eq 1 && "${RUN_BENCHMARK}" -eq 1 ]]; then
  echo "Ошибка: используйте либо --interactive, либо --run-benchmark, чтобы не запустить прогон дважды." >&2
  exit 2
fi

if [[ "${VERIFY_CLASSIFICATION}" -eq 1 && ( "${RUN_BENCHMARK}" -eq 1 || "${INTERACTIVE}" -eq 1 ) ]]; then
  echo "Ошибка: --verify-classification нельзя совмещать с --run-benchmark или --interactive." >&2
  exit 2
fi

if [[ "${PRIMARY_ACTION}" -eq 1 && "${INTERACTIVE}" -ne 1 ]]; then
  echo "Ошибка: --primary-action требует --interactive (кнопка появляется после прогона с сигналом)." >&2
  exit 2
fi

if [[ "${VERIFY_PASSPORT}" -eq 1 && "${MODE}" != postgres ]]; then
  echo "Ошибка: --verify-passport поддерживает только режим postgres (benchmark_ib)." >&2
  exit 2
fi

if [[ "${STOP_RUN}" -eq 1 ]]; then
  if [[ "${RUN_BENCHMARK}" -eq 1 || "${INTERACTIVE}" -eq 1 || "${VERIFY_CLASSIFICATION}" -eq 1 || "${VERIFY_PASSPORT}" -eq 1 ]]; then
    echo "Ошибка: --stop-run нельзя совмещать с --run-benchmark, --interactive, --verify-classification или --verify-passport." >&2
    exit 2
  fi
  if [[ "${MODE}" != postgres ]]; then
    echo "Ошибка: --stop-run поддерживает только режим postgres (benchmark_ib)." >&2
    exit 2
  fi
fi


WORKSPACE="${WORKSPACE:-/workspace}"
XML_DIR="${XML_DIR:-${WORKSPACE}/build/exports/xml}"
IB_DIR="${IB_DIR:-${WORKSPACE}/build/runs/ib-ui}"
SCREENSHOTS_DIR="${SCREENSHOTS_DIR:-${WORKSPACE}/build/ui/screenshots}"

if [[ -n "$UI_PLAN" ]]; then
  if [[ ! -s "$UI_PLAN" || "$MODE" != postgres ]] ||
     (( INTERACTIVE || RUN_BENCHMARK || CAPTURE_TABS || VERIFY_CLASSIFICATION ||
        VERIFY_PASSPORT || STOP_RUN || PRIMARY_ACTION || ${BELOW_FOLD:-0} )); then
    echo "План UI требует непустой файл и отдельный запуск --mode postgres без других сценариев" >&2
    exit 2
  fi
  command -v cmp >/dev/null || { echo "Для плана UI нужна утилита cmp" >&2; exit 2; }
  mkdir -p "$SCREENSHOTS_DIR"
  SCREENSHOTS_DIR="$(mktemp -d "$SCREENSHOTS_DIR/ui-plan.XXXXXXXX")"
  echo "Каталог плана: $SCREENSHOTS_DIR"
fi

PG_HOST="postgres"
PG_PORT="5432"
PG_USER="${PG_USER:-postgres}"
PG_PASSWORD="${PG_PASSWORD:-postgres}"
PG_DB_NAME="benchmark_ib"

# Число сохранённых строк регистра в единственной проектной ИБ benchmark_ib.
# Таблицы специфичны для данной базы; ошибку подключения нельзя считать нулём.
# Результат кэшируется (RESOLVE_CACHE): опрос идёт каждую секунду, а метаданные
# базы за время прогона не меняются.
RESOLVE_CACHE=""
# Режимы запроса к таблице регистра: "count" — число строк (по умолчанию),
# "latest-id" — ИдентификаторПрогона (_fld113) самой свежей записи по
# _fld115. Резолвер гарантирует наличие обеих колонок в найденной таблице.
run_result_count() {
  [[ -n "${PG_DB_NAME}" ]] || return 1
  command -v python3 >/dev/null 2>&1 || return 1
  # Явный аргумент (например _inforg207 для паспортов) имеет приоритет над
  # кэшем таблицы результатов; пустая таблица — ошибка, а не тихий ноль.
  local table="${1:-${RESOLVE_CACHE}}"
  local mode="${2:-count}"
  [[ -n "${table}" ]] || return 1
  python3 - "${PG_HOST}" "${PG_PORT}" "${PG_USER}" "${PG_PASSWORD}" "${PG_DB_NAME}" "${table}" "${mode}" <<'PYEOF' 2>/dev/null
import base64, hashlib, hmac, os, socket, struct, sys

host, port, user, password, dbname, table = sys.argv[1:7]
mode = sys.argv[7] if len(sys.argv) > 7 else "count"
port = int(port)

def send_msg(sock, typ, body):
    sock.sendall(typ + struct.pack("!I", len(body) + 4) + body)

def read_msg(sock):
    hdr = b""
    while len(hdr) < 5:
        chunk = sock.recv(5 - len(hdr))
        if not chunk:
            return None, None
        hdr += chunk
    typ = hdr[:1]
    ln, = struct.unpack("!I", hdr[1:5])
    data = b""
    while len(data) < ln - 4:
        chunk = sock.recv(ln - 4 - len(data))
        if not chunk:
            break
        data += chunk
    return typ, data

def auth_code(data):
    code, = struct.unpack("!I", data[:4])
    return code

def do_scram(sock, mech):
    # SCRAM-SHA-256 по RFC 5802; mech уже получен внешним циклом.
    if mech != b"SCRAM-SHA-256":
        return False
    c_nonce = base64.b64encode(os.urandom(16)).decode()
    # client-first-message = gs2-header ("n,,") + client-first-message-bare
    client_first_bare = "n=,r=" + c_nonce
    client_first_message = "n,," + client_first_bare
    body = mech + b"\x00" + struct.pack("!I", len(client_first_message)) + client_first_message.encode()
    send_msg(sock, b"p", body)  # SASLInitialResponse
    typ, data = read_msg(sock)
    if typ != b"R" or auth_code(data) != 11:  # SASLContinue
        return False
    server_first = data[4:].rstrip(b"\x00").decode()
    parts = dict(p.split("=", 1) for p in server_first.split(",") if "=" in p)
    s_nonce = parts.get("r", "")
    if not s_nonce.startswith(c_nonce):
        return False
    salt = base64.b64decode(parts.get("s", ""))
    iterations = int(parts.get("i", "4096"))
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    client_final_no_proof = "c=biws,r=" + s_nonce
    auth_message = ",".join((client_first_bare, server_first, client_final_no_proof))
    client_sig = hmac.new(stored_key, auth_message.encode(), hashlib.sha256).digest()
    client_proof = base64.b64encode(bytes(a ^ b for a, b in zip(client_key, client_sig))).decode()
    client_final = client_final_no_proof + ",p=" + client_proof
    send_msg(sock, b"p", client_final.encode())  # SASLResponse
    typ, data = read_msg(sock)
    if typ != b"R":
        return False
    return auth_code(data) == 12  # SASLFinal

def handle_auth(sock, data):
    """Обрабатывает уже прочитанное сообщение Authentication. True — OK."""
    code = auth_code(data)
    if code == 0:  # AuthenticationOk
        return True
    if code == 3:  # cleartext password
        send_msg(sock, b"p", password.encode() + b"\x00")
        return True
    if code == 5:  # md5
        salt = data[4:8]
        inner = hashlib.md5((password + user).encode()).hexdigest()
        outer = hashlib.md5(salt + inner.encode()).hexdigest()
        send_msg(sock, b"p", b"md5" + outer.encode() + b"\x00")
        return True
    if code == 10:  # AuthenticationSASL: механизмы в data[4:], завершены \0
        mech = data[4:].split(b"\x00", 1)[0]
        return do_scram(sock, mech)
    return False  # Error/неожиданный шаг

try:
    sock = socket.create_connection((host, port), timeout=5)
    params = b"".join(
        k.encode() + b"\x00" + v.encode() + b"\x00"
        for k, v in (("user", user), ("database", dbname))
    ) + b"\x00"
    body = struct.pack("!I", 196608) + params  # protocol 3.0
    send_msg(sock, b"", body)  # StartupMessage: только длина + тело
    # Читаем до ReadyForQuery; каждый R — шаг аутентификации.
    ready = False
    while not ready:
        typ, data = read_msg(sock)
        if typ is None:
            break
        if typ == b"R":
            if not handle_auth(sock, data):
                break
        elif typ == b"Z":
            ready = True
        # прочие сообщения (ParameterStatus и т.п.) просто пропускаем
    if not ready:
        sys.exit(1)
    if mode == "latest-id":
        sql = 'SELECT "_fld113" FROM ' + table + ' ORDER BY "_fld115" DESC LIMIT 1;'
    else:
        sql = "SELECT count(*) FROM " + table + ";"
    send_msg(sock, b"Q", sql.encode() + b"\x00")
    active = None
    while True:
        typ, data = read_msg(sock)
        if typ is None:
            break
        if typ == b"E":  # ErrorResponse: текст ошибки для диагностики
            fields = data.split(b"\x00")
            msg = next((f.decode("utf-8", "replace") for f in fields if len(f) > 2 and f[1:2] == b"M"), "?")
            sys.stderr.write("PG ERROR: " + msg + "\n")
            sys.exit(1)
        if typ == b"D":  # DataRow: int16 число полей + int4 длина + текст
            ln, = struct.unpack("!I", data[2:6])
            raw = data[6:6 + ln].decode().strip()
            if mode == "latest-id":
                active = raw or None  # UUID-текст; NULL — прогон не найден
            else:
                active = int(raw or 0)
        elif typ == b"Z":
            break
    sock.close()
    if active is None:
        sys.exit(1)
    print(active)
    sys.exit(0)
except Exception as e:
    sys.stderr.write("EXC: %r\n" % (e,))
    sys.exit(1)
PYEOF
  return $?
}

# Определение таблицы регистра «РезультатыПрогонов» (РезультатыПрогонов)
# по сигнатуре колонок в PostgreSQL: колонка-измерение «ИдентификаторПрогона»
# + ресурс «ДлительностьМс». Имена _inforgNNN зависят от порядка создания
# объектов конфигурации и не могут быть захардкожены (дефект #32: старый
# _inforg105 в свежей базе отсутствовал, счётчик всегда падал в ноль).
resolve_result_table() {
  [[ -n "${PG_DB_NAME}" ]] || return 1
  command -v python3 >/dev/null 2>&1 || return 1
  python3 - "${PG_HOST}" "${PG_PORT}" "${PG_USER}" "${PG_PASSWORD}" "${PG_DB_NAME}" <<'PYEOF' 2>/dev/null
import base64, hashlib, hmac, os, socket, struct, sys

host, port, user, password, dbname = sys.argv[1:6]
port = int(port)

def send_msg(sock, typ, body):
    sock.sendall(typ + struct.pack("!I", len(body) + 4) + body)

def read_msg(sock):
    hdr = b""
    while len(hdr) < 5:
        chunk = sock.recv(5 - len(hdr))
        if not chunk:
            return None, None
        hdr += chunk
    typ = hdr[:1]
    ln, = struct.unpack("!I", hdr[1:5])
    data = b""
    while len(data) < ln - 4:
        chunk = sock.recv(ln - 4 - len(data))
        if not chunk:
            break
        data += chunk
    return typ, data

def auth_code(data):
    code, = struct.unpack("!I", data[:4])
    return code

def do_scram(sock, mech):
    if mech != b"SCRAM-SHA-256":
        return False
    c_nonce = base64.b64encode(os.urandom(16)).decode()
    client_first_bare = "n=,r=" + c_nonce
    client_first_message = "n,," + client_first_bare
    body = mech + b"\x00" + struct.pack("!I", len(client_first_message)) + client_first_message.encode()
    send_msg(sock, b"p", body)
    typ, data = read_msg(sock)
    if typ != b"R" or auth_code(data) != 11:
        return False
    server_first = data[4:].rstrip(b"\x00").decode()
    parts = dict(p.split("=", 1) for p in server_first.split(",") if "=" in p)
    s_nonce = parts.get("r", "")
    if not s_nonce.startswith(c_nonce):
        return False
    salt = base64.b64decode(parts.get("s", ""))
    iterations = int(parts.get("i", "4096"))
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
    stored_key = hashlib.sha256(client_key).digest()
    client_final_no_proof = "c=biws,r=" + s_nonce
    auth_message = ",".join((client_first_bare, server_first, client_final_no_proof))
    client_sig = hmac.new(stored_key, auth_message.encode(), hashlib.sha256).digest()
    client_proof = base64.b64encode(bytes(a ^ b for a, b in zip(client_key, client_sig))).decode()
    client_final = client_final_no_proof + ",p=" + client_proof
    send_msg(sock, b"p", client_final.encode())
    typ, data = read_msg(sock)
    if typ != b"R":
        return False
    return auth_code(data) == 12

def handle_auth(sock, data):
    code = auth_code(data)
    if code == 0:
        return True
    if code == 3:
        send_msg(sock, b"p", password.encode() + b"\x00")
        return True
    if code == 5:
        salt = data[4:8]
        inner = hashlib.md5((password + user).encode()).hexdigest()
        outer = hashlib.md5(salt + inner.encode()).hexdigest()
        send_msg(sock, b"p", b"md5" + outer.encode() + b"\x00")
        return True
    if code == 10:
        mech = data[4:].split(b"\x00", 1)[0]
        return do_scram(sock, mech)
    return False

def query(sock, sql):
    send_msg(sock, b"Q", sql.encode() + b"\x00")
    rows = []
    err = None
    while True:
        typ, data = read_msg(sock)
        if typ is None:
            break
        if typ == b"E":
            fields = data.split(b"\x00")
            err = next((f.decode("utf-8", "replace") for f in fields if len(f) > 2 and f[1:2] == b"M"), "?")
        elif typ == b"D":
            rows.append(data)
        elif typ == b"Z":
            break
    return rows, err

def data_row_text(row):
    n, = struct.unpack("!H", row[:2])
    off = 2
    vals = []
    for _ in range(n):
        ln, = struct.unpack("!i", row[off:off + 4])
        off += 4
        if ln < 0:
            vals.append(None)
        else:
            vals.append(row[off:off + ln].decode("utf-8", "replace"))
            off += ln
    return vals

try:
    sock = socket.create_connection((host, port), timeout=5)
    params = b"".join(
        k.encode() + b"\x00" + v.encode() + b"\x00"
        for k, v in (("user", user), ("database", dbname))
    ) + b"\x00"
    body = struct.pack("!I", 196608) + params
    send_msg(sock, b"", body)
    ready = False
    while not ready:
        typ, data = read_msg(sock)
        if typ is None:
            break
        if typ == b"R":
            if not handle_auth(sock, data):
                break
        elif typ == b"Z":
            ready = True
    if not ready:
        sys.exit(1)
    # 1. Все таблицы _inforgNNN и их колонки.
    rows, err = query(sock, "SELECT table_name, column_name FROM information_schema.columns WHERE table_name LIKE '_inforg%' ORDER BY table_name, ordinal_position;")
    if err:
        sys.stderr.write("PG ERROR: " + err + "\n")
        sys.exit(1)
    cols = {}
    for row in rows:
        t, c = data_row_text(row)
        cols.setdefault(t, []).append(c)
    # 2. Сигнатура регистра результатов прогонов: _fld113=ИдентификаторПрогона
    # (первое измерение), _fld115=ДлительностьМс (первый ресурс). Имена колонок
    # фиксированы схемой 1С: _fldNNN, где NN — сквозной номер объекта.
    candidates = []
    for t, cs in sorted(cols.items()):
        if "_fld113" in cs and "_fld115" in cs:
            candidates.append(t)
    if not candidates:
        sys.stderr.write("Регистр результатов не найден: нет таблицы с _fld113+_fld115. Таблицы: %s\n" % ", ".join(sorted(cols)))
        sys.exit(1)
    # 3. При нескольких кандидатах выбираем таблицу с максимумом строк
    # (основной регистр результатов; служебные регистры обычно пусты).
    best = None
    best_cnt = -1
    for t in candidates:
        rows2, err2 = query(sock, "SELECT count(*) FROM " + t + ";")
        cnt = int(data_row_text(rows2[0])[0]) if rows2 and not err2 else 0
        if cnt > best_cnt:
            best, best_cnt = t, cnt
    print(best)
    sys.exit(0)
except Exception as e:
    sys.stderr.write("EXC: %r\n" % (e,))
    sys.exit(1)
PYEOF
}

# Гейт свежести по файлу выгрузки прогона (задача #32, упрощение).
# Аргументы: export_file run_id_in_file explicit_run_id click_epoch.
# Exit 0 — файл принадлежит текущему прогону, 1 — иначе.
#   * RUN_ID задан явно → в файле обязан быть тот же ИдентификаторПрогона;
#   * RUN_ID пуст → файл выбран по mtime ≥ момента клика, дополнительно
#     сверяем, что он не старше клика (защита от «последнего» старого файла).
state_gate_fresh() {
  local export_file="$1" file_run_id="$2" explicit_run="$3" click_epoch="$4"
  if [[ -z "${export_file}" || ! -f "${export_file}" ]]; then
    return 1
  fi
  if [[ -n "${explicit_run}" ]]; then
    [[ "${file_run_id}" == "${explicit_run}" ]]
    return $?
  fi
  local file_mtime
  file_mtime="$(stat -c %Y "${export_file}" 2>/dev/null || stat -f %m "${export_file}" 2>/dev/null || echo 0)"
  (( file_mtime >= click_epoch ))
}

# Читает файл выгрузки прогона и печатает одну JSON-строку:
# {"runId":...,"status":...,"rowCount":...,"endUtc":...}.
# UTF-8 BOM (ЗаписьТекста UTF8 в 1С) снимается utf-8-sig.
state_export_parse() {
  python3 - "$1" <<'PY'
import json, sys
try:
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        data = json.load(f)
except Exception:
    sys.exit(0)
results = data.get("Результаты") or []
print(json.dumps({
    "runId": str(data.get("ИдентификаторПрогона", "")),
    "status": str(data.get("СтатусПрогона", "")),
    "rowCount": len(results),
    "endUtc": str(data.get("КонецUtc", "")),
}, ensure_ascii=False))
PY
}

ONEC_SERVER_HOST="1c-server"
ONEC_IB_NAME="benchmark_ib"


CLIENT_BIN="${CLIENT_BIN:-$(find_1c_bin 1cv8c || find_1c_bin 1cv8 || true)}"
if [[ -z "${CLIENT_BIN}" ]]; then
  echo "Ошибка: не найден клиент 1С (1cv8c или 1cv8)" >&2
  exit 1
fi

for cmd in Xvfb openbox scrot xdotool timeout; do
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    echo "Ошибка: не найдена утилита ${cmd}. Пересоберите UI Docker-образ: make build-ui-client" >&2
    exit 1
  fi
done

mkdir -p "${SCREENSHOTS_DIR}"
rm -f "${SCREENSHOTS_DIR}/client.log"

case "${MODE}" in
  ibcmd)
    CLIENT_CONN="/F${IB_DIR}\\"
    if [[ "${SKIP_BUILD}" -eq 0 ]]; then
      IBCMD_BIN="$(find_1c_bin ibcmd || true)"
      if [[ -z "${IBCMD_BIN}" ]]; then
        if [[ -f "${IB_DIR}/1Cv8.1CD" ]]; then
          echo "Предупреждение: ibcmd не найден, используется готовая ИБ ${IB_DIR}"
        else
          echo "Ошибка: утилита ibcmd не найдена и готовая ИБ ${IB_DIR}/1Cv8.1CD отсутствует" >&2
          exit 1
        fi
      else
        if [[ ! -f "${XML_DIR}/cf/Configuration.xml" ]]; then
          echo "Ошибка: не найден ${XML_DIR}/cf/Configuration.xml. Выполните make export-xml." >&2
          exit 1
        fi
        echo "=== [1/3] Сборка файловой ИБ для UI в ${IB_DIR} ==="
        rm -rf "${IB_DIR}"
        mkdir -p "${IB_DIR}/server-data"
        DB_ARGS=(--db-path="${IB_DIR}" --data="${IB_DIR}/server-data")
        "${IBCMD_BIN}" infobase create "${DB_ARGS[@]}"
        "${IBCMD_BIN}" infobase config import "${DB_ARGS[@]}" "${XML_DIR}/cf"
        "${IBCMD_BIN}" infobase config apply "${DB_ARGS[@]}" --force
      fi
    fi
    ;;
  postgres)
    CLIENT_CONN="/S${ONEC_SERVER_HOST}\\${ONEC_IB_NAME}"
    ;;
  *)
    echo "Неподдерживаемый режим: ${MODE}" >&2
    exit 2
    ;;
esac

XVFB_PID=""
WM_PID=""
CLIENT_PID=""

cleanup() {
  set +e
  if [[ -n "${CLIENT_PID}" ]] && kill -0 "${CLIENT_PID}" 2>/dev/null; then
    kill "${CLIENT_PID}" 2>/dev/null || true
    sleep 1
    kill -9 "${CLIENT_PID}" 2>/dev/null || true
  fi
  if [[ -n "${WM_PID}" ]] && kill -0 "${WM_PID}" 2>/dev/null; then
    kill "${WM_PID}" 2>/dev/null || true
  fi
  if [[ -n "${XVFB_PID}" ]] && kill -0 "${XVFB_PID}" 2>/dev/null; then
    kill "${XVFB_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT

echo "=== [2/3] Запуск Xvfb (${SCREEN_RES}) и клиента 1С ==="
Xvfb "${DISPLAY_NUM}" -screen 0 "${SCREEN_RES}" -ac +extension GLX +render -noreset >/dev/null 2>&1 &
XVFB_PID=$!
export DISPLAY="${DISPLAY_NUM}"
sleep 1

openbox >/dev/null 2>&1 &
WM_PID=$!
sleep 1

SYS_LIBSTDCPP=""
for candidate in /lib/aarch64-linux-gnu/libstdc++.so.6 /lib/x86_64-linux-gnu/libstdc++.so.6 /usr/lib/aarch64-linux-gnu/libstdc++.so.6 /usr/lib/x86_64-linux-gnu/libstdc++.so.6; do
  if [[ -f "${candidate}" ]]; then
    SYS_LIBSTDCPP="${candidate}"
    break
  fi
done

if [[ -n "${SYS_LIBSTDCPP}" ]]; then
  export LD_PRELOAD="${SYS_LIBSTDCPP}${LD_PRELOAD:+:${LD_PRELOAD}}"
fi

"${CLIENT_BIN}" ENTERPRISE \
  "${CLIENT_CONN}" \
  /DisableStartupDialogs \
  /DisableStartupMessages \
  /Out "${SCREENSHOTS_DIR}/client.log" -NoTruncate >"${SCREENSHOTS_DIR}/client-stdout.log" 2>&1 &
CLIENT_PID=$!

# Закрыть все малые модальные диалоги клиента (установка компоненты,
# результаты замеров). Модалка блокирует главное окно, поэтому без
# закрытия клик по панели паспорта уходит в пустоту.
dismiss_client_modals() {
  local w width height
  for w in $(xdotool search --onlyvisible --pid "${CLIENT_PID}" 2>/dev/null || true); do
    [[ "$w" == "${WIN_ID}" ]] && continue
    width="$(xdotool getwindowgeometry --shell "$w" 2>/dev/null | awk -F= '/^WIDTH=/{print $2}')" || continue
    height="$(xdotool getwindowgeometry --shell "$w" 2>/dev/null | awk -F= '/^HEIGHT=/{print $2}')" || continue
    [[ -n "$width" && -n "$height" ]] || continue
    (( width < 900 && height < 400 )) || continue
    xdotool windowactivate --sync "$w" 2>/dev/null || continue
    xdotool key --clearmodifiers Return 2>/dev/null || true
  done
}

WIN_ID=""
for ((i=1; i<=WAIT_WINDOW_SEC; i++)); do
  if ! kill -0 "${CLIENT_PID}" 2>/dev/null; then
    echo "Ошибка: клиент 1С завершился раньше времени. Логи:" >&2
    cat "${SCREENSHOTS_DIR}/client-stdout.log" "${SCREENSHOTS_DIR}/client.log" 2>/dev/null || true
    exit 1
  fi
  WIN_ID="$(xdotool search --onlyvisible --pid "${CLIENT_PID}" 2>/dev/null | tail -n 1 || true)"
  if [[ -n "${WIN_ID}" ]]; then
    break
  fi
  sleep 1
done

if [[ -z "${WIN_ID}" ]]; then
  echo "Предупреждение: окно 1С не найдено за ${WAIT_WINDOW_SEC}с, снимаем экран как есть." >&2
else
  SCREEN_W="${SCREEN_RES%%x*}"
  REST="${SCREEN_RES#*x}"
  SCREEN_H="${REST%%x*}"
  # Ищем top-level окно по имени «Бенчмарк» (окно формы может быть
  # вложенным, и windowmove/windowsize на него падают с BadWindow).
  FORM_WIN=""
  for ((w=1; w<=10; w++)); do
    FORM_WIN="$(xdotool search --name 'Бенчмарк' 2>/dev/null | head -n 1 || true)"
    [[ -n "${FORM_WIN}" ]] && break
    sleep 1
  done
  if [[ -n "${FORM_WIN}" ]]; then
    echo "Окно формы: ${FORM_WIN}" >&2
    # Разворачиваем именно его; alt+F10 не используем — он переключатель.
    for ((g=1; g<=6; g++)); do
      xdotool windowactivate --sync "${FORM_WIN}" 2>/dev/null || true
      xdotool windowmove "${FORM_WIN}" 0 0 2>/dev/null || true
      xdotool windowsize "${FORM_WIN}" "${SCREEN_W}" "${SCREEN_H}" 2>/dev/null || true
      sleep 1
      if xdotool getwindowgeometry "${FORM_WIN}" 2>/dev/null | grep -q "${SCREEN_W}x${SCREEN_H}"; then
        echo "Окно развёрнуто (${SCREEN_W}x${SCREEN_H}) с попытки ${g}" >&2
        break
      fi
    done
    WIN_ID="${FORM_WIN}"
  else
    echo "Предупреждение: окно по имени 'Бенчмарк' не найдено, используем ${WIN_ID}" >&2
  fi
fi

# Даём форме время на полную отрисовку
sleep 3

# Таблица регистра результатов: приоритет источников (задача #32, упрощение):
# 1) RESULT_TABLE — аварийное переопределение поверх всего;
# 2) psql-сигнатура (_fld113+_fld115, тайбрейкер «максимум строк»).
# HTTP-контракт /state убран вместе с сайдкаром: завершение прогона
# определяется файлом выгрузки, таблица нужна только для счётчиков строк.
if [[ "${MODE}" = postgres && -n "${PG_DB_NAME}" ]]; then
  if [[ -n "${RESULT_TABLE:-}" ]]; then
    RESOLVE_CACHE="${RESULT_TABLE}"
    echo "Таблица регистра результатов: ${RESOLVE_CACHE} (аварийное переопределение RESULT_TABLE)."
  else
    RESOLVE_CACHE="$(resolve_result_table)" || {
      echo "Ошибка: не удалось определить таблицу регистра результатов в ${PG_DB_NAME} (задайте RESULT_TABLE)." >&2
      exit 1
    }
  fi
  echo "Таблица регистра результатов: ${RESOLVE_CACHE}"
fi

# Форма при сигнале ставит фокус на кнопку вердикта и открывается
# проскролленной: первый кадр обязан показывать шапку и начало первого
# экрана, поэтому перед снимком прокручиваем вверх колесом мыши.
if (( SKIP_INITIAL_SCROLL == 1 )); then
  echo "Первый кадр без клика, раскрытия и прокрутки (--no-initial-scroll)."
elif [[ -n "${WIN_ID}" ]]; then
  xdotool windowactivate --sync "${WIN_ID}" 2>/dev/null || true
  ui_move $(( ${SCREEN_W:-1440} / 2 )) $(( ${SCREEN_H:-900} / 2 ))
  # Заполненный гостевой блок длинный: прокрутка к фокусу вердикта может
  # уводить начало экрана далеко вверх; лишние щелчки безопасны (упор).
  if (( ${SCREEN_H:-900} > 720 )); then WHEEL_CLICKS=12; else WHEEL_CLICKS=30; fi
  ui_wheel 4 "$WHEEL_CLICKS"
  # Клик по полосе прокрутки выше ползунка — постранично вверх к началу.
  ui_click $(( ${SCREEN_W:-1440} - 12 )) 120
  sleep 1
fi

echo "=== [3/3] Снятие скриншотов в ${SCREENSHOTS_DIR} ==="
scrot -o "${SCREENSHOTS_DIR}/01-initial.png"
echo "Сохранён скриншот: ${SCREENSHOTS_DIR}/01-initial.png"

if [[ -n "$UI_PLAN" ]]; then
  [[ -n "$WIN_ID" ]] || { echo "Окно 1С не найдено" >&2; exit 1; }
  ui_plan "$UI_PLAN" "$SCREENSHOTS_DIR" "$SCREEN_W" "$SCREEN_H" 2>&1 | tee "$SCREENSHOTS_DIR/steps.log"
fi

if [[ "${BELOW_FOLD:-0}" -eq 1 ]]; then
  # Досъёмка ниже сгиба без запуска бенчмарка: поэтапная прокрутка вниз
  # колесом с кадром после каждого этапа. Клики по заголовкам групп и
  # кнопке предпросмотра — только по env-координатам, снятым оператором
  # с предыдущего кадра (GROUP_LIMIT_X/Y, GROUP_COMPARE_X/Y,
  # EXPORT_PREVIEW_X/Y); unset — клик пропускается, кадр всё равно есть.
  scroll_down_clicks() {
    local clicks="${1:-0}"
    ui_move $(( ${SCREEN_W:-1440} / 2 )) $(( ${SCREEN_H:-900} / 2 ))
    ui_wheel 5 "$clicks"
    sleep 1
  }
  click_if_set() {
    if [[ -n "${2:-}" && -n "${3:-}" ]]; then
      ui_click "$2" "$3"
      sleep 1
      echo "ЭТАП below-fold: клик $1 по ($2,$3)."
    else
      echo "ЭТАП below-fold: клик $1 пропущен (координаты не заданы)."
    fi
  }
  scroll_down_clicks "${BELOW_WHEEL1:-15}"
  scrot -o "${SCREENSHOTS_DIR}/below-01-plan-coverage.png"
  echo "ЭТАП below-fold: кадр хода плана/покрытия ${SCREENSHOTS_DIR}/below-01-plan-coverage.png."
  click_if_set "GROUP_LIMIT" "${GROUP_LIMIT_X:-}" "${GROUP_LIMIT_Y:-}"
  scrot -o "${SCREENSHOTS_DIR}/below-02-limit.png"
  echo "ЭТАП below-fold: кадр группы предел/матрица ${SCREENSHOTS_DIR}/below-02-limit.png."
  scroll_down_clicks "${BELOW_WHEEL2:-5}"
  click_if_set "GROUP_COMPARE" "${GROUP_COMPARE_X:-}" "${GROUP_COMPARE_Y:-}"
  scrot -o "${SCREENSHOTS_DIR}/below-03-compare.png"
  echo "ЭТАП below-fold: кадр группы сравнение/заявка ${SCREENSHOTS_DIR}/below-03-compare.png."
  scroll_down_clicks "${BELOW_WHEEL3:-15}"
  scrot -o "${SCREENSHOTS_DIR}/below-03b-before-preview.png"
  click_if_set "EXPORT_PREVIEW" "${EXPORT_PREVIEW_X:-}" "${EXPORT_PREVIEW_Y:-}"
  sleep 2
  scrot -o "${SCREENSHOTS_DIR}/below-04-export-preview.png"
  echo "ЭТАП below-fold: кадр предпросмотра экспорта ${SCREENSHOTS_DIR}/below-04-export-preview.png."
fi

if [[ "${STOP_RUN}" -eq 1 ]]; then
  # Фаза 5, итерация 2: runtime-доказательство клика по «Стоп».
  # Критерии: (a) кадр до клика — прогон живой (строки растут); (b) после
  # клика рост строк прекращается (freeze по последним 10 с наблюдения);
  # (c) кнопки восстановлены; (d) модала платформы нет — (c)/(d) по кадрам.
  if [[ -z "${WIN_ID}" ]]; then
    echo "Ошибка: для проверки «Стоп» нужно окно формы." >&2
    exit 1
  fi
  BASE_COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов benchmark_ib (${RESOLVE_CACHE:-?})." >&2; exit 1; }
  echo "Строк результатов до запуска: ${BASE_COUNT}"
  xdotool windowactivate --sync "${WIN_ID}"
  ui_click "${DIAG_BTN_X:-109}" "${DIAG_BTN_Y:-253}"
  # Ждём старта фонового прогона: строки регистра должны начать расти.
  # Клик «Стоп» в ещё не стартовавший прогон не доказывает остановку.
  STARTED=0
  for ((s=1; s<=STOP_START_TIMEOUT_SEC; s++)); do
    sleep 1
    COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов." >&2; exit 1; }
    if (( COUNT > BASE_COUNT )); then STARTED=1; break; fi
  done
  if (( STARTED == 0 )); then
    scrot -o "${SCREENSHOTS_DIR}/10-stop-run-not-started.png"
    echo "Ошибка: прогон не стартовал за ${STOP_START_TIMEOUT_SEC}с — клик «Стоп» не доказывает остановку. Кадр: 10-stop-run-not-started.png" >&2
    exit 1
  fi
  PRE_COUNT="${COUNT}"
  # Кадр (a): прогон в фоне живой (строки растут с ${BASE_COUNT} до ${PRE_COUNT}).
  scrot -o "${SCREENSHOTS_DIR}/10a-stop-before-click.png"
  echo "Прогон стартовал (${BASE_COUNT} → ${PRE_COUNT} строк). Кадр до клика «Стоп»: 10a-stop-before-click.png"
  # Клик по «Стоп» — координаты параметризованы как у остальных кнопок.
  ui_click "${STOP_BTN_X:-359}" "${STOP_BTN_Y:-184}"
  scrot -o "${SCREENSHOTS_DIR}/10b-stop-immediately.png"
  echo "Клик по «Стоп» выполнен. Кадр: 10b-stop-immediately.png"
  # Критерий (b): остановка подтверждается остановкой роста строк регистра.
  # Прямое сравнение stop+10s и stop+25s может попасть в легальный
  # клиентский хвост (пробы 027/078 дописываются уже после статуса
  # «Остановлен пользователем»), поэтому freeze считается по последним
  # 10 секундам наблюдения (t+31…t+40): COUNT не изменился ни на секунду,
  # а дельта stop+10s/stop+25s остаётся справочной метрикой в отчёте.
  COUNTS=()
  for ((t=1; t<=40; t++)); do
    sleep 1
    COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов после остановки." >&2; exit 1; }
    COUNTS+=("${COUNT}")
  done
  TIMELINE=""
  for ((t=0; t<40; t++)); do TIMELINE="${TIMELINE}t+$((t+1))s=${COUNTS[$t]} "; done
  echo "Временная шкала COUNT после клика: ${TIMELINE}"
  # Freeze: все замеры t+31…t+40 равны финальному COUNT.
  FINAL_COUNT="${COUNTS[39]}"
  for ((t=30; t<40; t++)); do
    if [[ "${COUNTS[$t]}" != "${FINAL_COUNT}" ]]; then
      echo "ОШИБКА_ФРИЗ: строки менялись в последние 10 секунд наблюдения (t+$((t+1))s=${COUNTS[$t]} ≠ ${FINAL_COUNT}) — остановка не подтверждена." >&2
      exit 1
    fi
  done
  # Момент freezes: последний отсчёт, на котором COUNT вырос относительно предыдущего.
  FREEZE_AT="не определён (роста не было и после клика)"
  for ((t=1; t<40; t++)); do
    if [[ "${COUNTS[$t]}" != "${COUNTS[$((t-1))]}" ]]; then
      FREEZE_AT="t+$((t+1))s (рост ${COUNTS[$((t-1))]} → ${COUNTS[$t]})"
    fi
  done
  echo "FREEZE_OK: COUNT=${FINAL_COUNT} без изменений на t+31…t+40; последний рост строк: ${FREEZE_AT}."
  COUNT10="${COUNTS[9]}"
  COUNT25="${COUNTS[24]}"
  DELTA=$((COUNT25 - COUNT10))
  echo "Справочно: stop+10s=${COUNT10}, stop+25s=${COUNT25}, дельта=${DELTA} (хвост 027/078 может дописываться уже после статуса останова — freeze доказан шкалой выше)."
  # Кадр (c)/(d): итоговое состояние формы — кнопки восстановлены, модалы нет.
  scrot -o "${SCREENSHOTS_DIR}/10c-stop-final.png"
  echo "Итоговый кадр (после временной шкалы): 10c-stop-final.png"
  if (( COUNT10 <= BASE_COUNT )); then
    echo "ОШИБКА_КЛИК: после клика строк не прибавилось (до клика ${BASE_COUNT}, stop+10s ${COUNT10}) — клик не попал в живой прогон." >&2
    exit 1
  fi
fi

if [[ "${RUN_BENCHMARK}" -eq 1 ]]; then
  if [[ "${MODE}" = postgres && -n "${WIN_ID}" ]]; then
    # Надёжный маршрут (issue #32): явный клик по кнопке прогона, а не
    # Return по фокусу. При фокусе на другом элементе Return не запускал
    # прогон, и 02-after-run.png оставался байт-идентичен 01-initial.png.
    # Координаты и порядок действий — как в интерактивном режиме.
    BASE_COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов benchmark_ib (${RESOLVE_CACHE:-?})." >&2; exit 1; }
    echo "Строк результатов до прогона: ${BASE_COUNT}"
    # Момент клика — нижняя граница свежести файла выгрузки (гейт без пре-пробы).
    CLICK_EPOCH="$(date +%s)"
    xdotool windowactivate --sync "${WIN_ID}" 2>/dev/null || true
    # Форма могла открыться проскролленной к кнопке вердикта; к шапке
    # возвращаемся колесом вверх (упор безопасен).
    ui_move "$((SCREEN_W / 2))" "$((SCREEN_H / 2))"
    ui_wheel 4 12
    sleep 1
    # Кандидаты координат кнопки «Запустить диагностику» по раскладкам:
    # локальный Linux-клиент без баннера разработчика (~419,216) и CI-окно
    # Windows с баннером (~414,245). Перебираем до подтверждения старта
    # ростом строк регистра; координаты задаются через DIAG_BTN_X/Y.
    CLICK_CANDIDATES=()
    if [[ -n "${DIAG_BTN_X:-}" && -n "${DIAG_BTN_Y:-}" ]]; then
      CLICK_CANDIDATES+=("${DIAG_BTN_X} ${DIAG_BTN_Y}")
    else
      CLICK_CANDIDATES+=("419 216" "414 245")
    fi
    RUN_START_CONFIRM_SEC="${RUN_START_CONFIRM_SEC:-30}"
    STARTED_OK=0
    COUNT_NOW="${BASE_COUNT}"
    READ_FAILS=0
    for cand in "${CLICK_CANDIDATES[@]}"; do
      read -r CX CY <<<"${cand}"
      echo "Клик по кнопке прогона: (${CX},${CY})"
      ui_click "${CX}" "${CY}"
      for ((s=1; s<=RUN_START_CONFIRM_SEC; s++)); do
        sleep 1
        # Дефект #3: сбой чтения регистра не должен молча означать «роста нет».
        # 10 подряд неудачных чтений — явная ошибка БД, а не таймаут запуска.
        if COUNT_NOW="$(run_result_count)"; then
          READ_FAILS=0
        else
          READ_FAILS=$((READ_FAILS + 1))
          COUNT_NOW="${BASE_COUNT}"
          if (( READ_FAILS >= 10 )); then
            echo "Ошибка: регистр результатов не читается 10 с подряд (таблица ${RESOLVE_CACHE:-?}); проверка БД/сети, прогон не подтверждён." >&2
            exit 1
          fi
        fi
        if [[ "${COUNT_NOW}" -gt "${BASE_COUNT}" ]]; then STARTED_OK=1; break; fi
      done
      if (( STARTED_OK == 1 )); then break; fi
      # Клик не дал роста: следующий кандидат.
    done
    if (( STARTED_OK == 0 )); then
      scrot -o "${SCREENSHOTS_DIR}/02-after-run.png"
      echo "Ошибка: за ${RUN_START_CONFIRM_SEC} с на каждого кандидата нет новых строк результатов (${BASE_COUNT}); ни один клик не запустил прогон. Кадр: 02-after-run.png." >&2
      exit 1
    fi
    echo "Прогон стартовал за ${s} с: строк ${BASE_COUNT} → ${COUNT_NOW}."
    # Issue #32 (упрощение): ожидание завершения по файлу выгрузки прогона.
    # 1С пишет <STATE_EXPORT_DIR>/<runId>.json в терминальном переходе формы.
    # RUN_ID задан → ждём ровно его файл; пуст → самый свежий файл новее клика.
    # Fallback при отсутствии файла — прежняя логика стабильности числа строк.
    RUN_COMPLETION_WAIT_SEC="${RUN_COMPLETION_WAIT_SEC:-120}"
    STATE_EXPORT_FILE=""
    for ((s=1; s<=RUN_COMPLETION_WAIT_SEC / STATE_POLL_INTERVAL_SEC; s++)); do
      sleep "${STATE_POLL_INTERVAL_SEC}"
      if [[ -n "${RUN_ID}" ]]; then
        CAND_FILE="${STATE_EXPORT_DIR}/${RUN_ID}.json"
        if [[ -f "${CAND_FILE}" ]]; then STATE_EXPORT_FILE="${CAND_FILE}"; fi
      else
        # `|| true`: пустой каталог даёт ls кодом 2, а pipefail+set -e убивал скрипт.
        NEWEST_FILE="$(ls -t "${STATE_EXPORT_DIR}"/*.json 2>/dev/null | head -1 || true)"
        if [[ -n "${NEWEST_FILE}" ]]; then
          NEWEST_MTIME="$(stat -c %Y "${NEWEST_FILE}" 2>/dev/null || stat -f %m "${NEWEST_FILE}" 2>/dev/null || echo 0)"
          (( NEWEST_MTIME >= CLICK_EPOCH )) && STATE_EXPORT_FILE="${NEWEST_FILE}"
        fi
      fi
      if [[ -n "${STATE_EXPORT_FILE}" ]]; then break; fi
    done
    if [[ -n "${STATE_EXPORT_FILE}" ]]; then
      EXPORT_JSON="$(state_export_parse "${STATE_EXPORT_FILE}")"
      EXPORT_RUN_ID="$(printf '%s' "${EXPORT_JSON}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["runId"])' 2>/dev/null || true)"
      EXPORT_STATUS="$(printf '%s' "${EXPORT_JSON}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["status"])' 2>/dev/null || true)"
      EXPORT_ROWS="$(printf '%s' "${EXPORT_JSON}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["rowCount"])' 2>/dev/null || true)"
      CONTRACT_FRESH=0
      if state_gate_fresh "${STATE_EXPORT_FILE}" "${EXPORT_RUN_ID}" "${RUN_ID}" "${CLICK_EPOCH}"; then
        CONTRACT_FRESH=1
      fi
      if (( CONTRACT_FRESH == 1 )); then
        echo "Файл выгрузки: ${STATE_EXPORT_FILE} — прогон '${EXPORT_RUN_ID:-<нет>}', статус '${EXPORT_STATUS:-<нет>}', строк ${EXPORT_ROWS:-<нет>}."
        # Перекрёстная проверка при пустом RUN_ID: файл мог быть перезаписан
        # при перезагрузке формы со СТАРЫМ прогоном (живой инцидент issue-32:
        # клик по дереву диагностики экспортировал эталонный bd8b2f57 вместо
        # свежего прогона). Предупреждение, а не отказ: явный RUN_ID точен.
        if [[ -z "${RUN_ID}" && -n "${RESOLVE_CACHE:-}" ]]; then
          LATEST_REG_ID="$(run_result_count "" latest-id 2>/dev/null || true)"
          if [[ -n "${LATEST_REG_ID}" && "${LATEST_REG_ID}" != "${EXPORT_RUN_ID}" ]]; then
            echo "Внимание: файл выгрузки — прогон '${EXPORT_RUN_ID}', а самый свежий в регистре '${LATEST_REG_ID}'; вероятно, перезапись старого прогона при перезагрузке формы." >&2
          fi
        fi
        if [[ "${EXPORT_ROWS}" =~ ^[0-9]+$ ]] && (( EXPORT_ROWS > 0 )); then
          LAST_COUNT="${EXPORT_ROWS}"
        else
          LAST_COUNT="${COUNT_NOW}"
        fi
      else
        echo "Файл выгрузки '${STATE_EXPORT_FILE}' не принадлежит прогону '${RUN_ID:-<после клика>}' (в файле '${EXPORT_RUN_ID:-<нет>}'); жду стабилизации числа строк."
        LAST_COUNT="${COUNT_NOW}"
        STABLE=0
        RUN_STABLE_SEC="${RUN_STABLE_SEC:-15}"
        for ((s=1; s<=RUN_COMPLETION_WAIT_SEC; s++)); do
          sleep 1
          COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов." >&2; exit 1; }
          if (( COUNT == LAST_COUNT )); then STABLE=$((STABLE + 1)); else STABLE=0; fi
          LAST_COUNT="${COUNT}"
          if (( STABLE >= RUN_STABLE_SEC )); then break; fi
        done
        if (( STABLE < RUN_STABLE_SEC )); then
          echo "Предупреждение: результаты не стабилизировались за ${RUN_COMPLETION_WAIT_SEC} с; кадр снимается как есть." >&2
        fi
      fi
    else
      # D-A: файл-выгрузки нет — явный сигнал, не молчаливый фолбэк.
      echo "Нет файла выгрузки в ${STATE_EXPORT_DIR}${RUN_ID:+ для прогона '${RUN_ID}'} за ${RUN_COMPLETION_WAIT_SEC} с; использую стабильность числа строк." >&2
      LAST_COUNT="${COUNT_NOW}"
      STABLE=0
      RUN_STABLE_SEC="${RUN_STABLE_SEC:-15}"
      for ((s=1; s<=RUN_COMPLETION_WAIT_SEC; s++)); do
        sleep 1
        COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов." >&2; exit 1; }
        if (( COUNT == LAST_COUNT )); then STABLE=$((STABLE + 1)); else STABLE=0; fi
        LAST_COUNT="${COUNT}"
        if (( STABLE >= RUN_STABLE_SEC )); then break; fi
      done
      if (( STABLE < RUN_STABLE_SEC )); then
        echo "Предупреждение: результаты не стабилизировались за ${RUN_COMPLETION_WAIT_SEC} с; кадр снимается как есть." >&2
      fi
    fi
    sleep "${RUN_WAIT_SEC}"
    scrot -o "${SCREENSHOTS_DIR}/02-after-run.png"
    echo "Сохранён скриншот: ${SCREENSHOTS_DIR}/02-after-run.png (строки регистра ${BASE_COUNT} → ${LAST_COUNT})."
  else
    # Резерв без регистра postgres: фокусный Return, подтверждение старта
    # невозможно — кадр снимается после фиксированной паузы.
    if [[ -n "${WIN_ID}" ]]; then
      xdotool windowactivate --sync "${WIN_ID}" 2>/dev/null || true
      xdotool key --window "${WIN_ID}" Return 2>/dev/null || true
    fi
    sleep "${RUN_WAIT_SEC}"
    scrot -o "${SCREENSHOTS_DIR}/02-after-run.png"
    echo "Сохранён скриншот: ${SCREENSHOTS_DIR}/02-after-run.png (резервный маршрут: подтверждение через регистр недоступен)."
  fi
fi

if [[ "${INTERACTIVE}" -eq 1 ]]; then
  if [[ "${MODE}" != postgres || -z "${WIN_ID}" ]]; then
    echo "Ошибка: интерактивная проверка поддерживается для benchmark_ib в postgres и требует окно формы." >&2
    exit 1
  fi
  BASE_COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов benchmark_ib (${RESOLVE_CACHE:-?})." >&2; exit 1; }
  # Старые кадры прогона удаляем: иначе md5-отчёт засчитает их и завысит
  # количество уникальных кадров относительно текущего прогона.
  rm -f "${SCREENSHOTS_DIR}"/02b-progress-mid-*.png 2>/dev/null || true
  echo "Строк результатов до нажатия: ${BASE_COUNT}"
  xdotool windowactivate --sync "${WIN_ID}"
  # Этап «форма открыта»: форма может открыться проскролленной к кнопке
  # вердикта (фокус при сигнале). Колесо мыши вверх возвращает вид к
  # шапке; кадр 02a фиксирует фактическое положение перед кликом.
  ui_move "$((SCREEN_W / 2))" "$((SCREEN_H / 2))"
  ui_wheel 4 12
  sleep 1
  scrot -o "${SCREENSHOTS_DIR}/02a-pre-click.png"
  echo "ЭТАП «форма открыта»: кадр перед кликом ${SCREENSHOTS_DIR}/02a-pre-click.png (координаты кнопки DIAG_BTN_X/Y=${DIAG_BTN_X:-109}/${DIAG_BTN_Y:-253})."
  ui_click "${DIAG_BTN_X:-109}" "${DIAG_BTN_Y:-253}"
  sleep 2
  scrot -o "${SCREENSHOTS_DIR}/02c-after-click.png"
  echo "ЭТАП «клик выполнен»: кадр через 2 с ${SCREENSHOTS_DIR}/02c-after-click.png."
  # Этап «запуск подтверждён»: новый run ID/рост строк в течение
  # START_CONFIRM_SEC, иначе FAIL с кадрами и логом (не длинное ожидание).
  START_CONFIRM_SEC="${START_CONFIRM_SEC:-30}"
  STARTED_OK=0
  READ_FAILS=0
  for ((s=1; s<=START_CONFIRM_SEC; s++)); do
    sleep 1
    # Дефект #3: сбой чтения регистра отделён от «прогон не стартовал».
    if COUNT_NOW="$(run_result_count)"; then
      READ_FAILS=0
    else
      READ_FAILS=$((READ_FAILS + 1))
      COUNT_NOW="${BASE_COUNT}"
      if (( READ_FAILS >= 10 )); then
        echo "Ошибка ЭТАПА «запуск подтверждён»: регистр результатов не читается 10 с подряд (таблица ${RESOLVE_CACHE:-?})." >&2
        exit 1
      fi
    fi
    if [[ "${COUNT_NOW}" -gt "${BASE_COUNT}" ]]; then STARTED_OK=1; break; fi
  done
  if (( STARTED_OK == 0 )); then
    scrot -o "${SCREENSHOTS_DIR}/02d-start-not-confirmed.png"
    echo "Ошибка ЭТАПА «запуск подтверждён»: за ${START_CONFIRM_SEC} с нет новых строк результатов (${BASE_COUNT}); клик не запустил прогон. Кадры 02a/02c/02d. FAIL." >&2
    exit 1
  fi
  echo "ЭТАП «запуск подтверждён» за ${s} с: строк ${BASE_COUNT} → ${COUNT_NOW}."
  # Хук фазы 5: кадры во время прогона (прогресс «X из Y», активный «Стоп»).
  # Снимаются до цикла стабилизации, иначе прогон успевает завершиться.
  # Дефект #2 (QA): кадры снимались с фиксированным интервалом и оказывались
  # посимвольно одинаковыми (одинаковый md5) — прогон статичен, время не
  # различает кадры. Исправление: кадр снимается только при реальном изменении
  # регистра результатов (реальный прогресс), между кадрами — короткий poll.
  # Дедлайн и максимальное число кадров ограничивают ожидание; если прогон
  # статичен весь дедлайн, снимается кадр и честно сообщается об этом.
  if [[ -n "${PROGRESS_SHOT_AFTER_CLICK_SEC:-}" ]]; then
    PROGRESS_SHOT_DEADLINE=$((SECONDS + PROGRESS_SHOT_AFTER_CLICK_SEC))
    PROGRESS_SHOT_MAX=${PROGRESS_SHOT_MAX_FRAMES:-8}
    LAST_PROGRESS_COUNT="${BASE_COUNT}"
    shot=0
    while (( shot < PROGRESS_SHOT_MAX )) && (( SECONDS < PROGRESS_SHOT_DEADLINE )); do
      sleep 1
      COUNT="$(run_result_count)" || COUNT="${LAST_PROGRESS_COUNT}"
      if (( COUNT != LAST_PROGRESS_COUNT )); then
        shot=$((shot + 1))
        scrot -o "${SCREENSHOTS_DIR}/02b-progress-mid-${shot}.png"
        echo "Сохранён скриншот: ${SCREENSHOTS_DIR}/02b-progress-mid-${shot}.png (прогресс ${COUNT} строк, +$((COUNT - BASE_COUNT)) к базовой)"
        LAST_PROGRESS_COUNT="${COUNT}"
      fi
    done
    if (( shot == 0 )); then
      scrot -o "${SCREENSHOTS_DIR}/02b-progress-mid-1.png"
      echo "Сохранён единственный кадр: ${SCREENSHOTS_DIR}/02b-progress-mid-1.png (прогресс не менялся весь дедлайн ${PROGRESS_SHOT_AFTER_CLICK_SEC} с)."
    fi
    # Доказательство разнообразия: md5 кадров прогона. Одинарные md5 — честный
    # сигнал, что UI между кадрами не менялся (прогон уже завершён или прогресс
    # не перерисовывался); дефект #2 в этом случае не воспроизводится, но и не
    # опровергается — кадр нужно смотреть вместе с журналом.
    if command -v md5sum >/dev/null 2>&1; then
      UNIQUE_MD5="$(md5sum "${SCREENSHOTS_DIR}"/02b-progress-mid-*.png 2>/dev/null | awk '{print $1}' | sort -u | wc -l | tr -d ' ')"
      echo "Уникальных md5 кадров прогона: ${UNIQUE_MD5} из ${shot:-1}."
    fi
  fi
  LAST_COUNT="${BASE_COUNT}"
  STABLE=0
  CHANGED=0
  STABLE_SEC="${STABLE_SEC:-15}"
  for ((s=1; s<=INTERACT_WAIT_SEC; s++)); do
    sleep 1
    COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов." >&2; exit 1; }
    if (( COUNT > BASE_COUNT )); then CHANGED=1; fi
    if (( CHANGED == 1 && COUNT == LAST_COUNT )); then STABLE=$((STABLE + 1)); else STABLE=0; fi
    LAST_COUNT="${COUNT}"
    if (( STABLE >= STABLE_SEC )); then break; fi
  done
  scrot -o "${SCREENSHOTS_DIR}/03-after-interact.png"
  echo "Сохранён скриншот: ${SCREENSHOTS_DIR}/03-after-interact.png"
  if (( CHANGED == 0 )); then
    echo "Ошибка: новые строки результатов не обнаружены." >&2
    exit 1
  fi
  echo "Сохранены новые строки результатов: ${BASE_COUNT} → ${LAST_COUNT}."
  echo "Стабильность числа строк ${STABLE_SEC} секунд не доказывает завершение всех клиентских операций; проверьте кадр и журнал."
  if (( STABLE < STABLE_SEC )); then
    echo "Ошибка: не дождались стабилизации результатов." >&2
    exit 1
  fi
  if [[ "${PRIMARY_ACTION}" -eq 1 ]]; then
    # Миссия 2 (схема B): единственный главный шаг. Клик по «Открыть
    # проверки узкого звена» после завершения прогона; кадр доказывает
    # отсутствие модала и переключение на детали с фильтром худшего звена.
    xdotool windowactivate --sync "${WIN_ID}"
    ui_click "${PRIMARY_BTN_X}" "${PRIMARY_BTN_Y}"
    sleep "${PRIMARY_ACTION_WAIT_SEC}"
    scrot -o "${SCREENSHOTS_DIR}/04-after-primary-action.png"
    echo "Сохранён скриншот: ${SCREENSHOTS_DIR}/04-after-primary-action.png"
  fi
fi

if [[ "${VERIFY_CLASSIFICATION}" -eq 1 ]]; then
  if [[ "${MODE}" != postgres ]]; then
    echo "Ошибка: --verify-classification поддерживает только режим postgres (benchmark_ib)." >&2
    exit 1
  fi
  if [[ -z "${WIN_ID}" ]]; then
    echo "Ошибка: для проверки классификации нужно окно формы." >&2
    exit 1
  fi
  BASE_COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов benchmark_ib (${RESOLVE_CACHE:-?})." >&2; exit 1; }
  echo "Строк результатов до проверки: ${BASE_COUNT}"
  xdotool windowactivate --sync "${WIN_ID}"
  # Кнопка «Полная диагностика + индекс» по умолчанию — те же координаты, что в интерактивном режиме.
  ui_click "${DIAG_BTN_X:-109}" "${DIAG_BTN_Y:-253}"
  LAST_COUNT="${BASE_COUNT}"
  STABLE=0
  CHANGED=0
  for ((s=1; s<=VERIFY_WAIT_SEC; s++)); do
    sleep 1
    COUNT="$(run_result_count)" || { echo "Ошибка чтения регистра результатов." >&2; exit 1; }
    if (( COUNT > BASE_COUNT )); then CHANGED=1; fi
    if (( CHANGED == 1 && COUNT == LAST_COUNT )); then STABLE=$((STABLE + 1)); else STABLE=0; fi
    LAST_COUNT="${COUNT}"
    if (( STABLE >= 15 )); then break; fi
  done
  scrot -o "${SCREENSHOTS_DIR}/06-verify-verdict.png"
  echo "Сохранён скриншот вердикта: ${SCREENSHOTS_DIR}/06-verify-verdict.png"
  if (( CHANGED == 0 )); then
    echo "Ошибка: новые строки результатов не обнаружены (прогон не стартовал?)." >&2
    exit 1
  fi
  echo "Новые строки результатов: ${BASE_COUNT} → ${LAST_COUNT}."
  # Открываем вкладку «Детали проверок», чтобы в кадре была таблица классификации.
  # Координаты привязаны к компоновке: при однострочной шапке и однострочной среде ряд вкладок на y≈277.
  xdotool windowactivate --sync "${WIN_ID}"
  ui_click "${TAB_DETAILS_X:-135}" "${TAB_DETAILS_Y:-277}"
  sleep 2
  scrot -o "${SCREENSHOTS_DIR}/07-verify-results.png"
  echo "Сохранён скриншот таблицы результатов: ${SCREENSHOTS_DIR}/07-verify-results.png"
fi

if [[ "${VERIFY_PASSPORT}" -eq 1 ]]; then
  if [[ -z "${WIN_ID}" ]]; then
    echo "Ошибка: для проверки паспорта нужно окно формы." >&2
    exit 1
  fi
  # Паспорт хранится в _inforg207 (единственный пустой регистр с timestamp-колонкой ДатаСбора).
  BASE_PASSPORTS="$(run_result_count _inforg207)" || { echo "Ошибка чтения регистра паспортов benchmark_ib (_inforg207)." >&2; exit 1; }
  echo "Строк паспортов до запуска: ${BASE_PASSPORTS}"
  xdotool windowactivate --sync "${WIN_ID}"
  # 1. Раскрыть сворачиваемую группу «Дополнительные замеры» (заголовок-ссылка в шапке).
  ui_click "${ADDITIONAL_GROUP_X:-345}" "${ADDITIONAL_GROUP_Y:-180}"
  sleep 1
  scrot -o "${SCREENSHOTS_DIR}/08-passport-group-expanded.png"
  echo "Сохранён кадр раскрытой группы: ${SCREENSHOTS_DIR}/08-passport-group-expanded.png"
  # 2. Кликнуть «Расширенный нативный замер CPU» (координаты сверены с кадром 08-passport-group-expanded.png).
  ui_click "${NATIVE_BTN_X:-907}" "${NATIVE_BTN_Y:-205}"
  sleep 1
  LAST_COUNT="${BASE_PASSPORTS}"
  STABLE=0
  CHANGED=0
  for ((s=1; s<=PASSPORT_WAIT_SEC; s++)); do
    # На каждом шаге закрывать модалки («Внешняя компонента успешно установлена»,
    # «Нативные CPU-пробы сохранены…») — они блокируют форму.
    dismiss_client_modals
    sleep 1
    COUNT="$(run_result_count _inforg207)" || { echo "Ошибка чтения регистра паспортов." >&2; exit 1; }
    if (( COUNT > BASE_PASSPORTS )); then CHANGED=1; fi
    if (( CHANGED == 1 && COUNT == LAST_COUNT )); then STABLE=$((STABLE + 1)); else STABLE=0; fi
    LAST_COUNT="${COUNT}"
    if (( STABLE >= 5 )); then break; fi
  done
  # Финально закрыть оставшиеся модалки и дать панели обновиться.
  dismiss_client_modals
  sleep 2
  # 3. Раскрыть панель «Паспорт системы (железо, с которого получены результаты)» (координаты сверены с кадром 09-passport-panel.png).
  xdotool windowactivate --sync "${WIN_ID}"
  ui_click "${PASSPORT_PANEL_X:-267}" "${PASSPORT_PANEL_Y:-469}"
  sleep 1
  scrot -o "${SCREENSHOTS_DIR}/09-passport-panel.png"
  echo "Сохранён кадр панели паспорта: ${SCREENSHOTS_DIR}/09-passport-panel.png"
  if (( CHANGED == 0 )); then
    echo "Ошибка: новые строки паспортов не обнаружены (нативный замер не стартовал?)." >&2
    exit 1
  fi
  echo "Новые строки паспортов: ${BASE_PASSPORTS} → ${LAST_COUNT}."
fi

if [[ "${CAPTURE_TABS}" -eq 1 ]]; then
  if [[ -z "${WIN_ID}" || "${SCREEN_RES}" != "1440x900x24" ]]; then
    echo "Ошибка: для снимков вкладок нужно окно формы и разрешение 1440x900x24." >&2
    exit 1
  fi
  xdotool windowactivate --sync "${WIN_ID}"
  # Ряд вкладок «ВкладкиПульта» (TabsOnTop) в 1440x900 находится на y≈243–264
  # (центр ≈254) при форме, прокрученной вверх. Возвращаем форму к шапке:
  # без этого ряд вкладок уходит за верхний край и кадр обрезается (дефект #4 QA).
  ui_move "$((SCREEN_W / 2))" "$((SCREEN_H / 2))"
  ui_wheel 4 12
  sleep 1
  # Отладочный кадр ряда вкладок после прокрутки: сверяет фактическое
  # положение TAB_*_Y перед кликом.
  scrot -o "${SCREENSHOTS_DIR}/03a-tabs-row.png"
  xdotool getmouselocation --shell
  if [[ "${DEBUG_TAB_Y:-0}" == "1" ]]; then
    shot() { scrot -o "${SCREENSHOTS_DIR}/$1.png"; md5sum "${SCREENSHOTS_DIR}/$1.png"; }
    shot m0-baseline
    # Координаты центров вкладок по кадру m0 (1440x900):
    # «Старт»≈41, «Общие замеры»≈122, «Разбор»≈213, «Сравнение и эталоны»≈318, y=254.
    ui_click 213 254; sleep 2; shot t1-razbor
    ui_click 122 254; sleep 2; shot t2-obshie
    ui_click 318 254; sleep 2; shot t3-sravnenie
    ui_click 41 254;  sleep 2; shot t4-start
    ui_click 213 254; sleep 2; shot t5-razbor-again
    ui_move 720 450; ui_wheel 4 12; sleep 1; shot t6-scrolltop-after-razbor
  fi
  # Координаты ряда вкладок по живому кадру m0 (1440x900, форма сверху):
  # «Старт» x≈25–57, «Общие замеры» x≈64–180, «Разбор» x≈186–240,
  # «Сравнение и эталоны» x≈246–390; y≈243–263.
  # «Разбор» = СтраницаПроверки (таблица деталей проверок),
  # «Общие замеры» = СтраницаДиагноз (первый экран после прогона, файлы 042/Native CPU).
  ui_click "${TAB_DETAILS_X:-213}" "${TAB_DETAILS_Y:-254}"
  sleep 2
  scrot -o "${SCREENSHOTS_DIR}/04-details.png"
  ui_click "${TAB_FILES_X:-122}" "${TAB_FILES_Y:-254}"
  sleep 2
  scrot -o "${SCREENSHOTS_DIR}/05-files-native.png"
  echo "Сохранены снимки вкладок: 04-details.png, 05-files-native.png"
fi

# Манифест к кадрам: версия 1С и состояние экрана сопровождают снимки, чтобы
# кадр всегда можно было соотнести с версией клиента и состоянием формы.
CLIENT_VER="$(ls -d /opt/1cv8/*/8* 2>/dev/null | head -1 | xargs -n1 basename 2>/dev/null)"
[[ -n "${CLIENT_VER}" ]] || CLIENT_VER="не определена"
MANIFEST="${SCREENSHOTS_DIR}/MANIFEST-$(date -u +%Y%m%d).txt"
{
  echo "Версия клиента 1С: ${CLIENT_VER}"
  echo "Разрешение экрана: ${SCREEN_RES}"
  echo "Дата захвата (UTC): $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "Состояния кадров:"
  echo "  01-initial.png — первый экран клиента"
  if [[ -n "$UI_PLAN" ]]; then echo "  step-*.png — план $UI_PLAN, журнал steps.log"; fi
  if compgen -G "${SCREENSHOTS_DIR}/below-*.png" >/dev/null 2>&1; then
    echo "  below-*.png — досъёмка ниже сгиба (ход плана/покрытие, предел/матрица, сравнение/заявка, предпросмотр)"
  fi
  if compgen -G "${SCREENSHOTS_DIR}/02b-progress-mid-*.png" >/dev/null 2>&1; then
    echo "  02b-progress-mid-*.png — кадры во время выполнения (реальный прогресс строк)"
  fi
  if [[ "${INTERACTIVE}" -eq 1 ]]; then
    echo "  03-after-interact.png — состояние после клика по диагностике (вердикт, подсказка, покрытие)"
  fi
  if [[ "${PRIMARY_ACTION}" -eq 1 ]]; then
    echo "  04-after-primary-action.png — состояние после клика по главному шагу (схема B: фильтр и детали)"
  fi
} > "${MANIFEST}"
echo "Манифест записан: ${MANIFEST}"
