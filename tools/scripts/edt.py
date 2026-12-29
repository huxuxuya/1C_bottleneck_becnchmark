#!/usr/bin/env python3
"""Unified CLI for 1C:EDT operations (validate, export, dev cache, warm watch, task, freshness)."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ROOT_DEFAULT = Path(__file__).resolve().parents[2]
PROTECTED_DIRS = {"/", "edt", "edt/benchmark", "edt/BenchmarkTests"}


def workspace_root() -> Path:
    return Path(os.getenv("WORKSPACE") or ROOT_DEFAULT).resolve()


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources(root: Path, projects: list[str]) -> dict[str, str]:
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


def source_signature(src_dir: Path) -> str:
    h = hashlib.sha256()
    for path in sorted(p for p in src_dir.rglob("*") if p.is_file()):
        rel = path.relative_to(src_dir).as_posix().encode("utf-8")
        content = path.read_bytes()
        h.update(len(rel).to_bytes(8, "big"))
        h.update(rel)
        h.update(len(content).to_bytes(8, "big"))
        h.update(content)
    return h.hexdigest()


def find_edt_cli(require_1cedtcli: bool = False) -> Path:
    env_cli = os.getenv("EDT_CLI", "")
    if env_cli:
        cli = Path(shutil.which(env_cli) or env_cli).resolve()
    else:
        found = None
        for name in ("1cedtcli", "ring"):
            w = shutil.which(name)
            if w:
                found = Path(w).resolve()
                break
        if not found:
            search_dirs = [
                Path("/Applications/1C"),
                Path.home() / "Library/Application Support/1C/1cedtstart/installations",
            ]
            for d in search_dirs:
                if d.is_dir():
                    hits = sorted(p for p in d.rglob("1cedtcli") if p.is_file())
                    if hits:
                        found = hits[-1].resolve()
                        break
        if not found:
            for d in (Path("/opt/1C"), Path("/Applications")):
                if d.is_dir():
                    for name in ("1cedtcli", "ring"):
                        hits = sorted(p for p in d.rglob(name) if p.is_file())
                        if hits:
                            found = hits[0].resolve()
                            break
                    if found:
                        break
        if not found:
            sys.exit("Ошибка: не найден 1cedtcli или ring. Установите 1C:EDT или задайте EDT_CLI.")
        cli = found
    if require_1cedtcli and cli.name != "1cedtcli":
        sys.exit(f"Ошибка: режим поддерживает только 1cedtcli (найден: {cli}).")
    return cli


def find_edt_server_java(cli: Path) -> str:
    env_java = os.getenv("EDT_JAVA_BIN", "")
    if env_java:
        if not (Path(env_java).is_file() and os.access(env_java, os.X_OK)):
            sys.exit(f"Ошибка: EDT_JAVA_BIN не является исполняемым файлом: {env_java}")
        return env_java
    roots = [cli.parents[4] if len(cli.parents) > 4 else None,
             Path("/Applications/1C/1CE/components"), Path("/opt/1C/1CE/components")]
    for root in roots:
        if root and root.is_dir():
            hits = sorted(
                p for p in root.glob("*/*/*/bin/java") if p.is_file() and os.access(p, os.X_OK)
                and "axiom-jdk-full" in str(p)
            ) or sorted(
                p for p in root.glob("*/*/bin/java") if p.is_file() and os.access(p, os.X_OK)
                and "axiom-jdk-full" in str(p)
            )
            if hits:
                return str(hits[-1])
    return ""


def prepare_ini(cli: Path, ws: Path, config_dir: Path, java: str, name: str = "edt.ini") -> Path | None:
    env_ini = os.getenv("EDT_INI_FILE", "")
    if env_ini:
        return Path(env_ini)
    src = cli.with_name("1cedt.ini")
    if not src.is_file():
        return None
    lines = src.read_text().splitlines()
    idx = lines.index("-vmargs") if "-vmargs" in lines else len(lines)
    extra = ["-configuration", str(config_dir)] + (["-vm", java] if java else [])
    lines[idx:idx] = extra
    dst = ws / name
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(lines) + "\n")
    return dst


def checked_report(path: Path, projects: list[str]) -> dict[str, int]:
    counts = dict.fromkeys(projects, 0)
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        fields = line.split("\t")
        if len(fields) < 8 or fields[3] not in counts:
            raise ValueError(f"Неизвестный формат TSV: {path}")
        counts[fields[3]] += 1
    if not all(counts.values()):
        raise ValueError(f"Неполный отчёт: {path}")
    return counts


def cached(run: Path, key: str, projects: list[str]) -> dict[str, int] | None:
    try:
        record = json.loads((run / "complete.json").read_text())
        report = run / "result.tsv"
        if (record["key"] == key and record["sha256"] == digest(report)
                and record["sources"] == sources(run, projects)):
            return checked_report(report, projects)
    except (OSError, KeyError, ValueError, TypeError, SystemExit):
        pass
    return None


def run_cli_cmd(cli: Path, ws: Path, config_dir: Path, java: str, vmargs: str,
                timeout: str, cmd_args: list[str], ini_name: str = "edt.ini") -> int:
    args = [str(cli), "-data", str(ws), "-timeout", str(timeout)]
    ini = prepare_ini(cli, ws, config_dir, java, ini_name)
    if ini:
        args += ["-ini-file", str(ini)]
    args += ["-nl", "ru_RU", "-vmargs", *vmargs.split(), "-command", *cmd_args]
    started = time.monotonic()
    rc = subprocess.run(args).returncode
    print(f"EDT {cmd_args[0]}: {time.monotonic() - started:.0f} s, exit={rc}", file=sys.stderr)
    return rc


# --- Subcommand: dev validate (main / both) ---
def cmd_dev(mode: str) -> None:
    start = time.monotonic()
    root = workspace_root()
    cli = find_edt_cli(require_1cedtcli=True)
    java = find_edt_server_java(cli)
    vmargs = os.getenv("EDT_VMARGS", "-Xmx4g")
    timeout = os.getenv("EDT_TIMEOUT", "900")
    ini = cli.with_name("1cedt.ini")
    if os.getenv("EDT_INI_FILE") or os.getenv("VALIDATE_OUTPUT") or os.getenv("EDT_WS"):
        sys.exit("Быстрый режим сам назначает ini, EDT_WS и отчёт. Для своих путей используйте полный режим.")
    if any(c in str(root) for c in '"\r\n\\'):
        sys.exit("Путь несовместим с командным файлом EDT")
    projects = ["benchmark"]
    if mode == "both":
        projects.append("BenchmarkTests")
        print("Разработка без подключения YAxUnit. Диагностика ЮТ* остаётся в TSV.")
    version = subprocess.check_output([str(cli), "-version"], text=True).strip()
    inputs = sources(root, projects)
    identity = {
        "projects": projects, "sources": inputs, "edt": version, "cli": str(cli),
        "vmargs": vmargs, "java": java, "platform": sys.platform,
        "files": {str(p): digest(p) for p in (cli, ini, Path(__file__)) if p.is_file()},
        "env": {k: os.getenv(k) for k in ("JAVA_HOME", "JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS")},
    }
    if java:
        identity["files"][java] = digest(Path(java))
        for vm in ("server", "client"):
            lib = Path(java).parent.parent / "lib" / vm / "libjvm.dylib"
            if lib.is_file():
                identity["files"][str(lib)] = digest(lib)
    plugins = cli.parent / "plugins"
    if plugins.is_dir():
        identity["plugins"] = sorted((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in plugins.iterdir())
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
                    print(f"Кэш EDT {version}, диагностик {counts}, {time.monotonic() - start:.2f} с")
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
        settings = prepare_ini(cli, run, config, java, "dev.ini")
        commands = run / "commands"
        paths = {p: run / "edt" / p for p in projects}
        commands.write_text(
            "".join(f'import --project "{path}"\n' for path in paths.values())
            + "".join(f'validate --file "{run}/{p}.tsv" --project-list "{path}"\n' for p, path in paths.items())
        )
        (run / "inputs.json").write_text(json.dumps(identity, ensure_ascii=False, indent=2))
        with (run / "validate.log").open("w") as log:
            proc = subprocess.Popen(
                [str(cli), "-data", str(ws), "-timeout", timeout, "-ini-file", str(settings),
                 "-nl", "ru_RU", "-v", "-vmargs", *vmargs.split(), "-file", str(commands)],
                stdout=log, stderr=subprocess.STDOUT,
            )
            while True:
                try:
                    rc = proc.wait(timeout=30)
                    break
                except subprocess.TimeoutExpired:
                    print(f"EDT работает {time.monotonic() - start:.0f} с, отчётов: {len(list(run.glob('*.tsv')))}")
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
        if os.getenv("EDT_KEEP_WS") != "1":
            try:
                mlog = ws / ".metadata" / ".log"
                if mlog.is_file():
                    shutil.copy2(mlog, run / "eclipse.log")
                shutil.rmtree(ws)
            except OSError as error:
                print(f"Не удалось убрать временный workspace {ws} — {error}", file=sys.stderr)
        (run / "complete.json").write_text(json.dumps(dict(key=key, sha256=digest(report), sources=inputs)))
        print(f"EDT завершён, диагностик {counts}, {time.monotonic() - start:.2f} с")
        print(report)


# --- Subcommand: full validate ---
def cmd_validate(extra: list[str]) -> None:
    if extra == ["--main"]:
        return cmd_dev("main")
    if extra == ["--both"]:
        return cmd_dev("both")
    if extra == ["--watch"]:
        return cmd_warm("watch")
    if extra:
        sys.exit("Usage: edt.py validate [--main|--both|--watch]")

    root = workspace_root()
    stamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    ws = Path(os.getenv("EDT_WS") or (root / f"build/edt-validate-ws-{stamp}")).resolve()
    protected = {Path("/"), root, root / "edt", root / "edt/benchmark", root / "edt/BenchmarkTests"}
    if ws in protected:
        sys.exit(f"Ошибка: EDT_WS указывает на защищённый каталог: {ws}")
    out = Path(os.getenv("VALIDATE_OUTPUT") or (root / f"build/edt-validate-{stamp}.tsv")).resolve()
    if out.exists():
        sys.exit(f"Ошибка: файл отчёта уже существует: {out}")

    cli = find_edt_cli(require_1cedtcli=True)
    java = find_edt_server_java(cli)
    vmargs = os.getenv("EDT_VMARGS", "-Xmx4g")
    timeout = os.getenv("EDT_TIMEOUT", "900")
    yaxunit_cfe = Path(os.getenv("YAXUNIT_CFE") or (root / "build/cache/deps/YAxUnit.cfe"))

    ws.parent.mkdir(parents=True, exist_ok=True)
    try:
        ws.mkdir()
    except FileExistsError:
        sys.exit(f"Для EDT_WS нужен новый каталог: {ws}")
    config_dir = ws / ".configuration"
    config_dir.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)

    for label, proj in (("основной конфигурации (edt/benchmark)", "benchmark"),
                        ("расширения тестов (edt/BenchmarkTests)", "BenchmarkTests")):
        print(f"=== [EDT validate] Импорт {label} ===")
        rc = run_cli_cmd(cli, ws, config_dir, java, vmargs, timeout,
                         ["import", "--project", str(root / "edt" / proj)], "1cedt-validate.ini")
        if rc:
            sys.exit(rc)

    if yaxunit_cfe.is_file():
        lib_file = ws / "YAxUnit.edtlib"
        print("=== Попытка подключения YAxUnit как EDT-библиотеки ===")
        rc1 = run_cli_cmd(cli, ws, config_dir, java, vmargs, timeout,
                          ["library-create-from-cf", str(yaxunit_cfe), str(lib_file)], "1cedt-validate.ini")
        if rc1 == 0 and lib_file.is_file() and lib_file.stat().st_size > 0:
            rc2 = run_cli_cmd(cli, ws, config_dir, java, vmargs, timeout,
                              ["library-register", "-u", "true", str(lib_file)], "1cedt-validate.ini")
            if rc2 == 0:
                print(f"YAxUnit подключён как EDT-библиотека: {lib_file}")
            else:
                print("Предупреждение: library-register не удался; validate продолжится без YAxUnit.", file=sys.stderr)
        else:
            print("Предупреждение: library-create-from-cf не удался; validate продолжится без YAxUnit.", file=sys.stderr)
    else:
        print(f"Предупреждение: {yaxunit_cfe} не найден; validate продолжится без YAxUnit.", file=sys.stderr)

    print(f"=== [EDT validate] Проверка проектов → {out} ===")
    parts = []
    for proj in ("benchmark", "BenchmarkTests"):
        part = Path(f"{out}.{proj}.part")
        part.unlink(missing_ok=True)
        rc = run_cli_cmd(cli, ws, config_dir, java, vmargs, timeout,
                         ["validate", "--file", str(part), "--project-list", str(root / "edt" / proj)],
                         "1cedt-validate.ini")
        if rc or not part.is_file() or part.stat().st_size == 0:
            sys.exit(f"Ошибка: EDT validate не создал отчёт {part}")
        parts.append(part)
    with out.open("wb") as dst:
        for part in parts:
            dst.write(part.read_bytes())
            part.unlink(missing_ok=True)
    line_count = sum(1 for _ in out.open("rb"))
    print(f"Готово: отчёт validate записан в {out} ({line_count} строк)")


# --- Subcommand: export XML ---
def validate_xml_export(label: str, target_dir: Path) -> None:
    cfg = target_dir / "Configuration.xml"
    if not cfg.is_file() or cfg.stat().st_size == 0:
        sys.exit(f"Ошибка: EDT не создал непустой {cfg} для {label}.")
    txt = cfg.read_text(encoding="utf-8", errors="ignore")
    if not (re.search(r"<MetaDataObject[\s>]", txt) and re.search(r"<Configuration[\s>]", txt)):
        sys.exit(f"Ошибка: некорректный Configuration.xml для {label}: {cfg}")


def cmd_export(extra: list[str]) -> None:
    started = time.monotonic()
    ui_only = extra == ["--ui-cf"]
    if extra and not ui_only:
        sys.exit("Usage: edt.py export [--ui-cf]")

    source_root = workspace_root()
    cli = find_edt_cli(require_1cedtcli=False)
    java = find_edt_server_java(cli) if cli.name == "1cedtcli" else ""
    vmargs = os.getenv("EDT_VMARGS", "-Xmx4g")
    timeout = os.getenv("EDT_TIMEOUT", "150")

    if ui_only:
        (source_root / "build").mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="ui-cf.", dir=source_root / "build"))
        print(f"UI_RUN={root}")
        ws = root / "ws-x"
        config_dir = ws / ".configuration"
        xml_out = root / "xml"
        for proj in ("benchmark", "BenchmarkTests"):
            shutil.copytree(source_root / "edt" / proj, root / "edt" / proj)
            if sources(source_root, [proj]) != sources(root, [proj]):
                sys.exit(f"Ошибка: снимок {proj} разошёлся с исходником при копировании")
    else:
        root = source_root
        ws = Path(os.getenv("EDT_WS") or (root / "build/edt/edt-workspace"))
        config_dir = Path(os.getenv("EDT_CONFIG_DIR") or (ws / ".configuration"))
        xml_out = Path(os.getenv("XML_OUT") or (root / "build/exports/xml"))

    ws.mkdir(parents=True, exist_ok=True)
    config_dir.mkdir(parents=True, exist_ok=True)
    xml_out.mkdir(parents=True, exist_ok=True)
    (xml_out / ".edt-export-complete").unlink(missing_ok=True)

    cf_sig = source_signature(root / "edt/benchmark/src")
    cfe_sig = source_signature(root / "edt/BenchmarkTests/src")

    def export_one(proj_dir: Path, target_dir: Path, label: str) -> None:
        if target_dir.exists():
            shutil.rmtree(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        if cli.name == "1cedtcli":
            rc = run_cli_cmd(cli, ws, config_dir, java, vmargs, timeout,
                             ["export", "--project", str(proj_dir), "--configuration-files", str(target_dir)],
                             "1cedt-export.ini")
        else:
            rc = subprocess.run([
                str(cli), "edt", "workspace", "export",
                "--workspace-location", str(ws), "--project", str(proj_dir),
                "--configuration-files", str(target_dir),
            ]).returncode
        if rc:
            sys.exit(rc)
        validate_xml_export(label, target_dir)

    print("=== [EDT -> XML] Экспорт основной конфигурации (edt/benchmark) ===")
    export_one(root / "edt/benchmark", xml_out / "cf", "основной конфигурации")

    if ui_only:
        if source_signature(root / "edt/benchmark/src") != cf_sig:
            sys.exit("Ошибка: снимок benchmark/src изменился во время экспорта")
        (xml_out / ".ui-cf-complete").write_text(cf_sig + "\n")
        print(f"Только UI, {time.monotonic() - started:.0f} с. Готово {xml_out / 'cf'}. Расширение не экспортировалось.")
        return

    print("=== [EDT -> XML] Экспорт расширения тестов (edt/BenchmarkTests) ===")
    export_one(root / "edt/BenchmarkTests", xml_out / "cfe/BenchmarkTests", "расширения BenchmarkTests")

    if (source_signature(root / "edt/benchmark/src") != cf_sig
            or source_signature(root / "edt/BenchmarkTests/src") != cfe_sig):
        sys.exit("Ошибка: EDT-исходники изменились во время экспорта; отметка свежести не создана.")
    (xml_out / ".edt-export-complete").touch()
    print(f"Готово: XML-файлы выгружены в {xml_out}")


# --- Subcommand: warm EDT session (watch / check / stop) ---
class WarmEDT:
    def __init__(self, root: Path, run: Path, cli: Path, java: str, vmargs: str, timeout: str):
        self.root, self.run, self.timeout = root, run, int(timeout)
        self.project = run / "edt/benchmark"
        self.inputs = sources(root, ["benchmark"])
        shutil.copytree(root / "edt/benchmark", self.project)
        if sources(run, ["benchmark"]) != self.inputs:
            raise RuntimeError("Проект изменился при копировании")
        ws = run / "ws"
        prefs = ws / ".metadata/.plugins/org.eclipse.core.runtime/.settings"
        prefs.mkdir(parents=True)
        (prefs / "org.eclipse.core.resources.prefs").write_text("eclipse.preferences.version=1\nrefresh.enabled=true\n")
        config = ws / ".configuration"
        config.mkdir()
        ini = prepare_ini(cli, run, config, java, "warm.ini")
        self.log, self.report, self.sequence = run / "cli.log", None, 0
        with self.log.open("wb") as output:
            self.proc = subprocess.Popen(
                [str(cli), "-data", str(ws), "-timeout", timeout, "-ini-file", str(ini),
                 "-nl", "ru_RU", "-vmargs", *vmargs.split()],
                stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT, start_new_session=True,
            )

    def send(self, command: str) -> None:
        self.proc.stdin.write((command + "\n").encode())
        self.proc.stdin.flush()

    def prompt(self, offset: int, deadline: float) -> None:
        while self.proc.poll() is None and time.monotonic() < deadline:
            with self.log.open("rb") as f:
                f.seek(offset)
                if b"1C:EDT>" in f.read():
                    return
            time.sleep(0.2)
        raise RuntimeError(f"Нет приглашения CLI, см. {self.log}")

    def validate(self, deadline: float) -> Path:
        self.sequence += 1
        path = self.run / f"sample-{self.sequence}.tsv"
        offset = self.log.stat().st_size
        self.send(f'validate --file "{path}" --project-list "{self.project}"')
        self.prompt(offset, deadline)
        checked_report(path, ["benchmark"])
        return path

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.send("exit --yes")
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

    def until(self, markers, present: bool, seconds: int = 55):
        deadline, previous = time.monotonic() + seconds, None
        while time.monotonic() < deadline:
            time.sleep(1)
            part = self.validate(deadline)
            data = part.read_bytes()
            hits = [tag.encode() in data for tag in markers]
            if present and all(hits):
                part.unlink()
                return None
            if not present and not any(hits) and previous == data:
                return part
            previous = data
            part.unlink()
        raise RuntimeError("Не удалось подтвердить обновление модулей. Используй make edt-main")

    def check(self) -> Path:
        target = sources(self.root, ["benchmark"])
        if self.report is None:
            self.report = self.validate(time.monotonic() + self.timeout)
        if self.inputs.keys() != target.keys():
            raise RuntimeError("Изменился состав проекта. Перезапусти EDT или используй make edt-main")
        changed = [p for p in target if target[p] != self.inputs[p]]
        if any(not p.endswith(".bsl") for p in changed):
            raise RuntimeError("Изменились метаданные. Нужен новый импорт через make edt-main")
        if changed:
            data = {p: (self.root / p).read_bytes() for p in changed}
            markers = {p: "WarmEDT" + secrets.token_hex(10) for p in changed}
            for p, tag in markers.items():
                probe = f"\nПроцедура Проверить{tag}()\n    ПроверкаEDT = {tag};\nКонецПроцедуры\n"
                (self.run / p).write_bytes(data[p] + probe.encode())
            self.until(markers.values(), True)
            for p in changed:
                (self.run / p).write_bytes(data[p])
            self.report = self.until(markers.values(), False)
        if sources(self.run, ["benchmark"]) != target or sources(self.root, ["benchmark"]) != target:
            raise RuntimeError("Исходники изменились во время проверки. Результат отклонён")
        self.inputs = target
        return self.report


def _publish(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)


def _active_warm(base: Path) -> Path:
    with (base / "server.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return base / json.loads((base / "current.json").read_text())["run"]
    raise RuntimeError("Нет активного EDT. Запусти make edt-watch в отдельном терминале")


def cmd_warm(mode: str) -> None:
    root = workspace_root()
    base = root / "build/edt-warm"
    base.mkdir(parents=True, exist_ok=True)
    try:
        if mode == "watch":
            cli = find_edt_cli(require_1cedtcli=True)
            java = find_edt_server_java(cli)
            vmargs = os.getenv("EDT_VMARGS", "-Xmx4g")
            timeout = os.getenv("EDT_TIMEOUT", "900")
            if any(c in str(root) for c in '"\r\n\\'):
                raise RuntimeError("Путь проекта не должен содержать кавычек и обратных слешей")
            with (base / "server.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                run = Path(tempfile.mkdtemp(dir=base, prefix="run-"))
                print(f"EDT watch — {run}. Остановка через make edt-warm-stop или Ctrl+C.")
                start = time.monotonic()
                session = WarmEDT(root, run, cli, java, vmargs, timeout)
                done = False
                try:
                    _publish(base / "current.json", {"run": run.name})
                    session.prompt(0, start + 120)
                    session.report = session.validate(time.monotonic() + session.timeout)
                    if sources(run, ["benchmark"]) != session.inputs:
                        raise RuntimeError("Снимок изменён во время импорта")
                    print(f"Первый отчёт за {time.monotonic() - start:.1f} с — {session.report}")
                    idle = time.monotonic()
                    while time.monotonic() - idle < 900:
                        if session.proc.poll() is not None:
                            raise RuntimeError(f"Процесс EDT завершился, см. {session.log}")
                        if (run / "stop").exists():
                            break
                        req = run / "request.json"
                        if not req.exists():
                            time.sleep(0.25)
                            continue
                        token = json.loads(req.read_text())["token"]
                        req.unlink()
                        t0 = time.monotonic()
                        try:
                            path = session.check()
                            _publish(run / "answer.json", dict(token=token, report=path.name,
                                     sha256=digest(path), inputs=session.inputs))
                            print(f"{time.monotonic() - t0:.1f} с — {path}")
                        except BaseException as err:
                            _publish(run / "answer.json", dict(token=token, error=str(err)))
                            raise
                        idle = time.monotonic()
                    done = True
                finally:
                    session.close()
                    if done and os.getenv("EDT_KEEP_WS") != "1":
                        log = run / "ws/.metadata/.log"
                        if log.exists():
                            shutil.copy2(log, run / "eclipse.log")
                        shutil.rmtree(run / "ws", ignore_errors=True)
        else:
            with (base / "client.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                run = _active_warm(base)
                if mode == "stop":
                    (run / "stop").touch()
                    print("Запрошена остановка после текущей операции")
                    return
                started = time.monotonic()
                token = secrets.token_hex(16)
                inputs = sources(root, ["benchmark"])
                print(f"Предварительная проверка EDT — {run}")
                _publish(run / "request.json", dict(token=token))
                answer = run / "answer.json"
                while time.monotonic() - started < 420:
                    if answer.exists():
                        data = json.loads(answer.read_text())
                        if data["token"] == token:
                            if "error" in data:
                                raise RuntimeError(data["error"])
                            report = run / data["report"]
                            if (inputs != data["inputs"] or sources(root, ["benchmark"]) != inputs
                                    or digest(report) != data["sha256"]):
                                raise RuntimeError("Изменились файлы или отчёт, запроси проверку заново")
                            counts = checked_report(report, ["benchmark"])
                            print(f'Диагностик {counts["benchmark"]}, {time.monotonic() - started:.1f} с')
                            print(report)
                            return
                    if _active_warm(base) != run:
                        raise RuntimeError("Сессия EDT сменилась. Повтори проверку")
                    time.sleep(0.25)
                raise RuntimeError("Истекло время ожидания. Проверь журнал EDT")
    except BlockingIOError:
        sys.exit("EDT уже занят. Не запускай второй экземпляр")
    except (OSError, RuntimeError, ValueError) as err:
        sys.exit(f"EDT watch — {err}")


# --- Subcommand: background task (start / status) ---
def _phase(run: Path) -> str:
    if (run / "benchmark.tsv").exists():
        return "выгрузка отчёта и завершение EDT"
    log = run / "ws/.metadata/.log"
    if not log.exists():
        return "запуск JVM и EDT"
    stage = "импорт проекта"
    for line in log.read_text(errors="replace").splitlines():
        if line.startswith("!MESSAGE Starting phase "):
            stage = "загрузка проекта " + line.split()[3]
        elif line.startswith("!MESSAGE Project context is started"):
            stage = "проект загружен, ожидание отчёта"
        elif line.startswith("!MESSAGE Project context is being stopped"):
            stage = "закрытие проекта"
    return stage


def cmd_task(mode: str) -> None:
    root = workspace_root()
    base = root / "build/edt-dev"
    if mode == "start":
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=base, prefix="main-", suffix=".log", delete=False) as log:
            proc = subprocess.Popen(
                [sys.executable, "-Bu", str(Path(__file__)), "main"], cwd=root,
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )
            try:
                rc = proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                print(f"EDT отправлен в фон, PID {proc.pid}. Журнал {log.name}")
                print("Проверить этап — make edt-status. Итоговый код и отчёт — make edt-main после завершения.")
                return
        print(Path(log.name).read_text(errors="replace"), end="")
        sys.exit(rc)

    files = sorted(base.glob("*/run-*/inputs.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    current = sources(root, ["benchmark"])
    for path in files:
        try:
            info = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if info.get("projects") != ["benchmark"]:
            continue
        run = path.parent
        original = info["sources"]
        changes = sorted(k for k in current.keys() | original.keys() if current.get(k) != original.get(k))
        if changes:
            print(f"Последний снимок отличается от диска, файлов {len(changes)}")
            print(*changes[:5], sep="\n")
        marker = run / "complete.json"
        if marker.exists():
            counts = cached(run, run.parent.name, ["benchmark"])
            if not counts:
                sys.exit("Отчёт не прошёл проверку целостности")
            print(f"Последний EDT занял {marker.stat().st_mtime - path.stat().st_mtime:.1f} с, диагностик {counts['benchmark']}")
            print(run / "result.tsv")
            if changes:
                sys.exit("Отчёт устарел")
            print("Исходники совпадают. Проверка ключа среды и кэша — make edt-main.")
            return
        with (run.parent / "lock").open() as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                print(f"EDT выполняется {time.time() - path.stat().st_mtime:.0f} с. Последний этап — {_phase(run)}")
                print(run / "validate.log")
                return
        sys.exit(f"EDT не оставил подтверждённого отчёта. См. {run}/validate.log")
    sys.exit("Снимков edt-main пока нет")


# --- Subcommand: check-freshness ---
def cmd_check_freshness() -> None:
    root = workspace_root()
    xml_dir = Path(os.getenv("XML_DIR") or (root / "build/exports/xml"))
    stamp = xml_dir / ".edt-export-complete"
    if not ((xml_dir / "cf/Configuration.xml").is_file()
            and (xml_dir / "cfe/BenchmarkTests/Configuration.xml").is_file()
            and stamp.is_file()):
        sys.exit("Ошибка: нет отметки завершённого экспорта cf/cfe; выполните make export-xml.")
    stamp_mtime = stamp.stat().st_mtime
    stale = []
    for label, subdir in (("cf", root / "edt/benchmark/src"), ("cfe/BenchmarkTests", root / "edt/BenchmarkTests/src")):
        for p in subdir.rglob("*"):
            if p.is_file() and p.stat().st_mtime > stamp_mtime:
                stale.append((label, p))
                break
    if stale:
        print("Ошибка: экспорт XML устарел относительно EDT.", file=sys.stderr)
        for label, p in stale:
            print(f"Обновите {label}: {p}", file=sys.stderr)
        sys.exit("Выполните make export-xml (или make export-xml-docker) перед прогоном.")


def main(argv: list[str]) -> None:
    if not argv or argv[0] in ("-h", "--help"):
        print("Usage: edt.py <main|both|validate|export|watch|warm|stop|start|status|check-freshness> [args]")
        return
    cmd, rest = argv[0], argv[1:]
    if cmd in ("main", "both"):
        cmd_dev(cmd)
    elif cmd == "validate":
        cmd_validate(rest)
    elif cmd == "export":
        cmd_export(rest)
    elif cmd in ("watch", "warm", "stop"):
        cmd_warm("check" if cmd == "warm" else cmd)
    elif cmd in ("start", "status"):
        cmd_task(cmd)
    elif cmd == "check-freshness":
        cmd_check_freshness()
    else:
        sys.exit(f"Unknown edt.py command: {cmd}")


if __name__ == "__main__":
    main(sys.argv[1:])
