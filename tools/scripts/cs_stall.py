"""Read-only host diagnostic for a quiet CS run. Never controls the client."""
import os
from pathlib import Path
import re
import subprocess
import sys
import time


def diagnose(folder, start, now):
    log = folder / 'yaxunit.log'
    if (folder / 'junit.xml').exists() or not log.exists():
        return
    last = log.stat().st_mtime
    if last < start or now - last < 45:
        return
    with log.open('rb') as stream:
        stream.seek(max(0, log.stat().st_size - 65536))
        modules = re.findall(r'Запуск тестов модуля `([\w.]+)`', stream.read().decode('utf8', 'replace'))
    if not modules:
        return
    message = f'CS {modules[-1]} — YAxUnit молчит {int(now-last)} с, JUnit пока нет. '
    try:
        result = subprocess.run(
            ['docker', 'logs', '--timestamps', '--since', str(max(start, int(last)-5)),
             '--until', str(int(now)), '--tail', '2000', 'cluster-lic-851-license-1'],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=4, check=True)
        hits = re.findall(
            rb'(?m)^([0-9T:.Z+-]+) .*Unsupported binary RPC request mode=4 '
            rb'iid=(?:Some\()?7f58f27d-5ad8-43a1-aa1e-c982f41bed5c\)? '
            rb'method=(?:Some\()?2\)?(?:\s|$)', result.stdout)
    except (OSError, subprocess.SubprocessError):
        return message + 'Журнал license недоступен.'
    if hits:
        return message + (f'В общем журнале license есть Unsupported binary RPC (callPutEventContext) в {hits[-1].decode()}. '
                          'Сверь сессию rphost и транзакцию ИБ до повтора. Связь с тестом не доказана.')
    return message + 'В выборке license нет совпадения с RPC инцидента DBPoint. Проверь сессию rphost.'


if __name__ == '__main__':
    folder = Path(sys.argv[1])
    parent = os.getppid()
    while parent == os.getppid() and parent != 1 and not (folder / 'launcher.status').exists():
        hint = diagnose(folder, int(sys.argv[2]), time.time())
        if hint:
            print(hint, file=sys.stderr, flush=True)
            (folder / 'stall.txt').write_text(hint + '\n', encoding='utf8')
            break
        time.sleep(5)
