"""Isolated, content-addressed EDT checks for development. Called by validate-edt.sh."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources(root, projects):
    result = {}
    for name in projects:
        project = root / "edt" / name
        if not project.is_dir():
            raise SystemExit(f"Нет проекта {project}")
        for path in project.rglob("*"):
            if path.name == ".DS_Store":
                continue
            if path.is_symlink():
                raise SystemExit(f"Ссылка вне изолированного снимка не поддерживается: {path}")
            if path.is_file():
                result[str(path.relative_to(root))] = digest(path)
    return result


def checked_report(path, projects):
    counts = dict.fromkeys(projects, 0)
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        fields = line.split("\t")
        if len(fields) < 8 or fields[3] not in counts:
            raise ValueError(f"Неизвестный формат TSV: {path}")
        counts[fields[3]] += 1
    if not all(counts.values()):
        raise ValueError(f"Неполный отчёт: {path}")
    return counts


def cached(run, key, projects):
    try:
        record = json.loads((run / "complete.json").read_text())
        report = run / "result.tsv"
        if (record["key"] == key and record["sha256"] == digest(report)
                and record["sources"] == sources(run, projects)):
            return checked_report(report, projects)
    except (OSError, KeyError, ValueError, TypeError, SystemExit):
        pass
    return None


def main(mode, workspace, binary, java, vmargs, timeout):
    start = time.monotonic()
    root = Path(workspace).resolve()
    cli = Path(shutil.which(binary) or binary).resolve()
    ini = cli.with_name("1cedt.ini")
    if os.getenv("EDT_INI_FILE") or os.getenv("VALIDATE_OUTPUT") or os.getenv("EDT_WS"):
        sys.exit("Быстрый режим сам назначает ini, EDT_WS и отчёт. Для своих путей используйте полный режим.")
    if any(c in str(root) for c in '"\r\n\\'):
        sys.exit("Путь несовместим с командным файлом EDT")
    projects = ["benchmark"]
    if mode == "--both":
        projects.append("BenchmarkTests")
        print("Разработка без подключения YAxUnit. Диагностика ЮТ* остаётся в TSV.")
    version = subprocess.check_output([cli, "-version"], text=True).strip()
    inputs = sources(root, projects)
    identity = {"projects": projects, "sources": inputs, "edt": version, "cli": str(cli),
                "vmargs": vmargs, "java": java, "platform": sys.platform,
                "files": {str(p): digest(p) for p in (cli, ini, Path(__file__),
                          Path(__file__).with_name("validate-edt.sh"))},
                "env": {k: os.getenv(k) for k in ("JAVA_HOME", "JAVA_TOOL_OPTIONS",
                                                  "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS")}}
    if java:
        identity["files"][java] = digest(Path(java))
        for vm in ("server", "client"):
            lib = Path(java).parent.parent / "lib" / vm / "libjvm.dylib"
            if lib.is_file():
                identity["files"][str(lib)] = digest(lib)
    # A different set of installed validators can change the report.
    plugins = cli.parent / "plugins"
    if plugins.is_dir():
        identity["plugins"] = sorted((p.name, p.stat().st_size, p.stat().st_mtime_ns)
                                     for p in plugins.iterdir())
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    base = root / "build" / "edt-dev" / key
    base.mkdir(parents=True, exist_ok=True)
    with (base / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit(f"Проверка уже выполняется. Лог в {base}/run-*/validate.log")
        if os.getenv("EDT_FRESH") != "1":
            for run in sorted(base.glob("run-*"), key=lambda p: p.stat().st_mtime, reverse=True):
                counts = cached(run, key, projects)
                if counts and sources(root, projects) == inputs:
                    print(f"Кэш EDT {version}, диагностик {counts}, {time.monotonic()-start:.2f} с")
                    print(run / "result.tsv")
                    return
        run = Path(tempfile.mkdtemp(prefix="run-", dir=base))
        print(f"EDT {version}, {projects}, лог {run}/validate.log")
        for project in projects:
            shutil.copytree(root / "edt" / project, run / "edt" / project)
        if sources(run, projects) != inputs:
            sys.exit("Дерево изменилось при копировании")
        ws = run / "ws"
        config = ws / ".configuration"
        config.mkdir(parents=True)
        args = ["-configuration", str(config)]
        if java:
            args += ["-vm", java]
        lines = ini.read_text().splitlines()
        index = lines.index("-vmargs")
        lines[index:index] = args
        settings = run / "dev.ini"
        settings.write_text("\n".join(lines) + "\n")
        commands = run / "commands"
        paths = {p: run / "edt" / p for p in projects}
        commands.write_text("".join(f'import --project "{path}"\n' for path in paths.values())
                            + "".join(f'validate --file "{run}/{p}.tsv" --project-list "{path}"\n'
                                      for p, path in paths.items()))
        (run / "inputs.json").write_text(json.dumps(identity, ensure_ascii=False, indent=2))
        with (run / "validate.log").open("w") as log:
            proc = subprocess.Popen([cli, "-data", ws, "-timeout", timeout, "-ini-file", settings,
                                  "-nl", "ru_RU", "-v", "-vmargs", *vmargs.split(), "-file", commands],
                                 stdout=log, stderr=subprocess.STDOUT)
            while True:
                try:
                    rc = proc.wait(timeout=30)
                    break
                except subprocess.TimeoutExpired:
                    print(f"EDT работает {time.monotonic()-start:.0f} с, отчётов: {len(list(run.glob('*.tsv')))}")
        if rc:
            sys.exit(f"EDT exit={rc}, см. {run}/validate.log")
        report = run / "result.tsv"
        with report.open("wb") as target:
            for project in projects:
                part = run / f"{project}.tsv"
                checked_report(part, [project])
                target.write(part.read_bytes().rstrip(b"\r\n") + b"\n")
        counts = checked_report(report, projects)
        if sources(root, projects) != inputs or sources(run, projects) != inputs:
            sys.exit("Исходники изменились. Отчёт не помещён в кэш.")
        # Only the scratch workspace created by this invocation is disposable.
        # Keep the snapshot, reports, CLI log and Eclipse log for diagnosis.
        if os.getenv("EDT_KEEP_WS") != "1":
            try:
                metadata_log = ws / ".metadata" / ".log"
                if metadata_log.is_file():
                    shutil.copy2(metadata_log, run / "eclipse.log")
                shutil.rmtree(ws)
            except OSError as error:
                print(f"Не удалось полностью убрать временный workspace {ws} — {error}",
                      file=sys.stderr)
        record = dict(key=key, sha256=digest(report), sources=inputs)
        (run / "complete.json").write_text(json.dumps(record))
        print(f"EDT завершён, диагностик {counts}, {time.monotonic()-start:.2f} с")
        print(report)


if __name__ == "__main__":
    main(*sys.argv[1:])
