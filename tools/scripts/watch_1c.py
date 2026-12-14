"""Run one 1C client, watching fresh YAxUnit and platform logs on POSIX."""
import argparse
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

FATAL = re.compile(
    r"Ошибка инициализации модуля|\[ОшибкаКомпиляцииВстроенногоЯзыка\]|"
    r"Невосстановимая ошибка\. Работа будет прекращена|"
    r"Зацикливание обработки глобальной ошибки|"
    r"\{[^\r\n}]+\(\d+,\s*\d+\)\}:\s*(?:Ожидается |Переменная не определена|"
    r"Процедура или функция с указанным именем не определена|Синтаксическая ошибка)"
)


class Log:
    def __init__(self, path):
        self.path = path
        self.offset = 0
        self.tail = b""
        self.inode = None

    def read(self):
        try:
            stream = self.path.open("rb")
        except FileNotFoundError:
            return ""
        with stream:
            info = os.fstat(stream.fileno())
            if self.inode != info.st_ino or info.st_size < self.offset:
                self.inode = info.st_ino
                self.offset = 0
                self.tail = b""
            stream.seek(self.offset)
            chunk = stream.read()
            self.offset += len(chunk)
        if not chunk:
            return ""
        data = self.tail + chunk
        self.tail = data[-4096:]
        return data.decode("utf-8-sig", errors="replace")


def monitor(proc, logs, startup, idle):
    start = last = time.monotonic()
    report = start + 30
    started = False
    while True:
        status = proc.poll()
        now = time.monotonic()
        for log in logs:
            text = log.read()
            if not text:
                continue
            last = now
            match = FATAL.search(text)
            if match:
                print(f"Ошибка 1С ({log.path})\n{text[match.start():match.start()+1200]}",
                      file=sys.stderr, flush=True)
                return 65
            if log is logs[0] and not started:
                started = True
                print(f"YAxUnit начал запись в {log.path}", flush=True)
        if status is not None:
            return status if status >= 0 else 128 - status
        if not started and startup and now - start >= startup:
            print(f"Нет записей YAxUnit за {startup} с. Проверьте запуск клиента и диалоги.", file=sys.stderr)
            return 124
        if started and idle and now - last >= idle:
            print(f"Логи 1С не менялись {idle} с", file=sys.stderr)
            return 124
        if now >= report:
            print(f"1С PID {proc.pid}, прошло {int(now-start)} с, "
                  f"без новых записей {int(now-last)} с, YAxUnit активен={started}", flush=True)
            report = now + 30
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("yaxunit", type=Path)
    parser.add_argument("platform", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    startup = int(os.getenv("YAXUNIT_STARTUP_TIMEOUT", "120"))
    idle = int(os.getenv("YAXUNIT_IDLE_TIMEOUT", "0"))
    if not args.command or min(startup, idle) < 0:
        parser.error("Нужна команда клиента и неотрицательные таймауты")
    logs = [Log(args.yaxunit), Log(args.platform)]
    for log in logs:
        if log.path.exists() and log.path.stat().st_size:
            parser.error(f"Архивируйте прежний лог перед запуском: {log.path}")

    def terminate(signum, frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, terminate)
    proc = subprocess.Popen(args.command, start_new_session=True)
    try:
        return monitor(proc, logs, startup, idle)
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
            except ProcessLookupError:
                proc.wait()


if __name__ == "__main__":
    sys.exit(main())
