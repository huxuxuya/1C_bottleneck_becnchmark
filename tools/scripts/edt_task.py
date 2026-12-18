"""Nonblocking launcher and read-only progress for the isolated main EDT check."""
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from edt_dev import cached, sources

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'build/edt/edt-dev'
PROJECTS = ['benchmark']


def phase(run):
    if (run / 'benchmark.tsv').exists():
        return 'выгрузка отчёта и завершение EDT'
    log = run / 'ws/.metadata/.log'
    if not log.exists():
        return 'запуск JVM и EDT'
    stage = 'импорт проекта'
    for line in log.read_text(errors='replace').splitlines():
        if line.startswith('!MESSAGE Starting phase '):
            stage = 'загрузка проекта ' + line.split()[3]
        elif line.startswith('!MESSAGE Project context is started'):
            stage = 'проект загружен, ожидание отчёта'
        elif line.startswith('!MESSAGE Project context is being stopped'):
            stage = 'закрытие проекта'
    return stage


def status():
    files = sorted(BASE.glob('*/run-*/inputs.json'), key=lambda p: p.stat().st_mtime, reverse=True)
    current = sources(ROOT, PROJECTS)
    for path in files:
        try:
            info = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if info.get('projects') != PROJECTS:
            continue
        run = path.parent
        original = info['sources']
        changes = sorted(k for k in current.keys() | original.keys() if current.get(k) != original.get(k))
        if changes:
            print(f'Последний снимок отличается от диска, файлов {len(changes)}')
            print(*changes[:5], sep='\n')
        marker = run / 'complete.json'
        if marker.exists():
            counts = cached(run, run.parent.name, PROJECTS)
            if not counts:
                sys.exit('Отчёт не прошёл проверку целостности')
            print(f"Последний EDT занял {marker.stat().st_mtime-path.stat().st_mtime:.1f} с, диагностик {counts['benchmark']}")
            print(run / 'result.tsv')
            if changes:
                sys.exit('Отчёт устарел')
            print('Исходники совпадают. Проверка ключа среды и кэша — make edt-main.')
            return
        with (run.parent / 'lock').open() as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                print(f'EDT выполняется {time.time()-path.stat().st_mtime:.0f} с. Последний этап — {phase(run)}')
                print(run / 'validate.log')
                return
        sys.exit(f'EDT не оставил подтверждённого отчёта. См. {run}/validate.log')
    sys.exit('Снимков edt-main пока нет')


def start():
    BASE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=BASE, prefix='main-', suffix='.log', delete=False) as log:
        proc = subprocess.Popen(['bash', 'tools/scripts/validate-edt.sh', '--main'], cwd=ROOT,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        try:
            rc = proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            print(f'EDT отправлен в фон, PID {proc.pid}. Журнал {log.name}')
            print('Проверить этап — make edt-status. Итоговый код и отчёт — make edt-main после завершения.')
            return
    print(Path(log.name).read_text(errors='replace'), end='')
    sys.exit(rc)


if __name__ == '__main__':
    {'start': start, 'status': status}[sys.argv[1]]()
