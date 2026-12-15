"""Host-side control of a ready-N/go-N UI driver mounted at /workspace."""
import argparse
import datetime
import fcntl
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]


def session(container):
    raw = subprocess.check_output(
        ['docker', 'inspect', '--type', 'container', '--', container], timeout=5)
    info = json.loads(raw)[0]
    if not info['State']['Running']:
        raise ValueError('Контейнер остановлен')
    mounts = {m['Destination']: m['Source'] for m in info['Mounts']}
    if Path(mounts.get('/workspace', '/')).resolve() != ROOT:
        raise ValueError('Контейнер не из этого проекта')
    env = dict(v.split('=', 1) for v in info['Config']['Env'] if '=' in v)
    path = Path(env['SCREENSHOTS_DIR']).relative_to('/workspace/build')
    out = (ROOT / 'build' / path).resolve(strict=True)
    out.relative_to((ROOT / 'build').resolve())
    if not path.parts or '..' in path.parts:
        raise ValueError('Неверный каталог кадров')
    started = datetime.datetime.fromisoformat(info['State']['StartedAt'][:19] + '+00:00')
    return out, started.timestamp(), tuple(map(int, env['SCREEN_RES'].split('x')[:2]))


def coords(action, values, size):
    if action == 'click' and len(values) == 2:
        x, y = values
        data = f'CLICK_X={x}\nCLICK_Y={y}\n'
    elif action == 'wheel' and len(values) == 4:
        button, count, x, y = values
        if button not in (4, 5) or not 1 <= count <= 99:
            raise ValueError('Неверное направление или число шагов')
        data = f'WHEEL_BTN={button}\nWHEEL_N={count}\nWHEEL_X={x}\nWHEEL_Y={y}\n'
    else:
        raise ValueError('Ожидается click X Y или wheel 4|5 N X Y')
    if not (0 <= x < size[0] and 0 <= y < size[1]):
        raise ValueError('Координаты вне экрана')
    return data


def step(out, started, size, number=None, action=None, values=()):
    log = out / 'steps.log'
    with log.open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        lines = lock.read().splitlines()
        ready = max((int(p.name[6:]) for p in out.glob('ready-*')
                     if p.name[6:].isdigit()), default=0)
        if not ready or (out / f'ready-{ready}').stat().st_mtime < started:
            raise ValueError('Нет актуального ready-N для этого запуска')
        print(f'{out} READY-{ready}', lines[-1] if lines else '', flush=True)
        if number is None and action is None and not values:
            return
        if number != ready or not lines or not re.search(fr'\bREADY-{ready}\b', lines[-1]):
            raise ValueError('Шаг не совпадает с текущим состоянием драйвера')
        go = out / f'go-{ready}'
        if go.exists() or go.is_symlink():
            raise ValueError('Шаг уже отправлен')
        data = coords(action, values, size)
        with tempfile.NamedTemporaryFile(dir=out, mode='w', delete=False) as tmp:
            tmp.write(data)
        tmp_path = Path(tmp.name)
        tmp_path.chmod(0o644)
        tmp_path.replace(out / 'coords.env')
        go.touch(exist_ok=False)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            tail = log.read_text().splitlines()[-1]
            if (out / f'ready-{ready+1}').exists() and f'READY-{ready+1} ' in tail:
                print(tail)
                return
            if any(w in tail for w in ('FAIL', 'DIED', 'TIMEOUT', 'CLEANUP', 'SESSION END')):
                raise ValueError(tail)
            time.sleep(.25)
        raise ValueError(f'Нет READY-{ready+1} за 15 с. Шаг уже отправлен, не повторять. {log}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('container')
    parser.add_argument('number', type=int, nargs='?')
    parser.add_argument('action', choices=['wheel', 'click'], nargs='?')
    parser.add_argument('values', type=int, nargs='*')
    args = parser.parse_args()
    try:
        step(*session(args.container), args.number, args.action, args.values)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f'UI — {error}\n')
