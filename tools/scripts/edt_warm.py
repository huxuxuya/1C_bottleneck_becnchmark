"""Opt-in live 1cedtcli for a series of edits to existing benchmark BSL files."""
import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from edt_dev import checked_report, digest, sources

PROJECTS = ['benchmark']


def snapshot(root):
    return sources(root, PROJECTS)


class WarmEDT:
    def __init__(self, root, run, cli, java, vmargs, timeout):
        self.root, self.run = root, run
        self.timeout = int(timeout)
        self.project = run / 'edt/benchmark'
        self.inputs = snapshot(root)
        shutil.copytree(root / 'edt/benchmark', self.project)
        if snapshot(run) != self.inputs:
            raise RuntimeError('Проект изменился при копировании')
        ws = run / 'ws'
        prefs = ws / '.metadata/.plugins/org.eclipse.core.runtime/.settings'
        prefs.mkdir(parents=True)
        (prefs / 'org.eclipse.core.resources.prefs').write_text(
            'eclipse.preferences.version=1\nrefresh.enabled=true\n')
        config = ws / '.configuration'
        config.mkdir()
        lines = cli.with_name('1cedt.ini').read_text().splitlines()
        index = lines.index('-vmargs')
        lines[index:index] = ['-configuration', str(config)] + (['-vm', java] if java else [])
        ini = run / 'warm.ini'
        ini.write_text('\n'.join(lines) + '\n')
        self.log = run / 'cli.log'
        self.report = None
        self.sequence = 0
        with self.log.open('wb') as output:
            self.proc = subprocess.Popen(
                [cli, '-data', ws, '-timeout', timeout, '-ini-file', ini, '-nl', 'ru_RU',
                 '-vmargs', *vmargs.split()], stdin=subprocess.PIPE, stdout=output,
                stderr=subprocess.STDOUT, start_new_session=True)

    def send(self, command):
        self.proc.stdin.write((command+'\n').encode())
        self.proc.stdin.flush()

    def prompt(self, offset, deadline):
        while self.proc.poll() is None and time.monotonic() < deadline:
            with self.log.open('rb') as f:
                f.seek(offset)
                if b'1C:EDT>' in f.read():
                    return
            time.sleep(.2)
        raise RuntimeError(f'Нет приглашения CLI, см. {self.log}')

    def validate(self, deadline):
        self.sequence += 1
        path = self.run / f'sample-{self.sequence}.tsv'
        offset = self.log.stat().st_size
        self.send(f'validate --file "{path}" --project-list "{self.project}"')
        self.prompt(offset, deadline)
        checked_report(path, PROJECTS)
        return path

    def close(self):
        if self.proc.poll() is None:
            try:
                self.send('exit --yes')
                self.proc.wait(timeout=20)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                if self.proc.poll() is None:
                    os.killpg(self.proc.pid, signal.SIGTERM)
                    try:
                        self.proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(self.proc.pid, signal.SIGKILL)
                        self.proc.wait()
        self.proc.stdin.close()

    def until(self, markers, present, seconds=55):
        deadline = time.monotonic() + seconds
        previous = None
        while time.monotonic() < deadline:
            time.sleep(1)
            part = self.validate(deadline)
            data = part.read_bytes()
            hits = [tag.encode() in data for tag in markers]
            if present and all(hits):
                part.unlink()
                return
            if not present and not any(hits) and previous == data:
                return part
            previous = data
            part.unlink()
        raise RuntimeError('Не удалось подтвердить обновление модулей. Используй make edt-main')

    def check(self):
        target = snapshot(self.root)
        if self.report is None:
            self.report = self.validate(time.monotonic() + self.timeout)
        if self.inputs.keys() != target.keys():
            raise RuntimeError('Изменился состав проекта. Перезапусти EDT или используй make edt-main')
        changed = [p for p in target if target[p] != self.inputs[p]]
        if any(not p.endswith('.bsl') for p in changed):
            raise RuntimeError('Изменились метаданные. Нужен новый импорт через make edt-main')
        if changed:
            data = {p: (self.root / p).read_bytes() for p in changed}
            markers = {p: 'WarmEDT' + secrets.token_hex(10) for p in changed}
            # Eclipse notices external edits asynchronously. Observe a unique
            # diagnostic in EACH changed module, then its removal on real bytes.
            for p, tag in markers.items():
                probe = (f'\nПроцедура Проверить{tag}()\n'
                         f'    ПроверкаEDT = {tag};\nКонецПроцедуры\n')
                (self.run / p).write_bytes(data[p] + probe.encode())
            self.until(markers.values(), True)
            for p in changed:
                (self.run / p).write_bytes(data[p])
            result = self.until(markers.values(), False)
            self.report = result
        if snapshot(self.run) != target or snapshot(self.root) != target:
            raise RuntimeError('Исходники изменились во время проверки. Результат отклонён')
        self.inputs = target
        return self.report


def publish(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)


def serve(base, root, binary, java, vmargs, timeout):
    cli = Path(shutil.which(binary) or binary).resolve()
    if cli.name != '1cedtcli' or any(c in str(root) for c in '"\r\n\\'):
        raise RuntimeError('Нужны 1cedtcli и путь проекта без кавычек и обратных слешей')
    with (base / 'server.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run = Path(tempfile.mkdtemp(dir=base, prefix='run-'))
        print(f'EDT watch — {run}. Остановка через make edt-warm-stop или Ctrl+C.')
        start = time.monotonic()
        session = WarmEDT(root, run, cli, java, vmargs, timeout)
        done = False
        try:
            publish(base / 'current.json', {'run': run.name})
            session.prompt(0, start + 120)
            session.report = session.validate(time.monotonic() + session.timeout)
            if snapshot(run) != session.inputs:
                raise RuntimeError('Снимок изменён во время импорта')
            print(f'Первый отчёт за {time.monotonic()-start:.1f} с — {session.report}')
            idle = time.monotonic()
            while time.monotonic() - idle < 900:
                if session.proc.poll() is not None:
                    raise RuntimeError(f'Процесс EDT завершился, см. {session.log}')
                if (run / 'stop').exists():
                    break
                request = run / 'request.json'
                if not request.exists():
                    time.sleep(.25)
                    continue
                token = json.loads(request.read_text())['token']
                request.unlink()
                start = time.monotonic()
                try:
                    path = session.check()
                    publish(run / 'answer.json', dict(token=token, report=path.name,
                            sha256=digest(path), inputs=session.inputs))
                    print(f'{time.monotonic()-start:.1f} с — {path}')
                except BaseException as error:
                    publish(run / 'answer.json', dict(token=token, error=str(error)))
                    raise
                idle = time.monotonic()
            done = True
        finally:
            session.close()
            if done and os.getenv('EDT_KEEP_WS') != '1':
                log = run / 'ws/.metadata/.log'
                if log.exists():
                    shutil.copy2(log, run / 'eclipse.log')
                # Eclipse can remove its force-kill tag during shutdown.
                def cleanup_error(func, path, exc):
                    if not isinstance(exc[1], FileNotFoundError):
                        raise exc[1]
                shutil.rmtree(run / 'ws', onerror=cleanup_error)


def active(base):
    with (base / 'server.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return base / json.loads((base / 'current.json').read_text())['run']
    raise RuntimeError('Нет активного EDT. Запусти make edt-watch в отдельном терминале')


def request(base, root, stop=False):
    with (base / 'client.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run = active(base)
        if stop:
            (run / 'stop').touch()
            print('Запрошена остановка после текущей операции')
            return
        started = time.monotonic()
        token = secrets.token_hex(16)
        inputs = snapshot(root)
        print(f'Предварительная проверка EDT — {run}')
        publish(run / 'request.json', dict(token=token))
        answer = run / 'answer.json'
        while time.monotonic() - started < 420:
            if answer.exists():
                data = json.loads(answer.read_text())
                if data['token'] == token:
                    if 'error' in data:
                        raise RuntimeError(data['error'])
                    report = run / data['report']
                    if (inputs != data['inputs'] or snapshot(root) != inputs
                            or digest(report) != data['sha256']):
                        raise RuntimeError('Изменились файлы или отчёт, запроси проверку заново')
                    counts = checked_report(report, PROJECTS)
                    print(f'Диагностик {counts["benchmark"]}, {time.monotonic()-started:.1f} с')
                    print(report)
                    return
            if active(base) != run:
                raise RuntimeError('Сессия EDT сменилась. Повтори проверку')
            time.sleep(.25)
        raise RuntimeError('Истекло время ожидания. Проверь журнал EDT')


def main(mode, workspace, *args):
    root = Path(workspace).resolve()
    base = root / 'build/edt-warm'
    base.mkdir(parents=True, exist_ok=True)
    if mode == 'watch':
        serve(base, root, *args)
    else:
        request(base, root, mode == 'stop')


if __name__ == '__main__':
    try:
        main(*sys.argv[1:])
    except BlockingIOError:
        sys.exit('EDT уже занят. Не запускай второй экземпляр')
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(f'EDT watch — {error}')
