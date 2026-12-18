#!/usr/bin/env python3
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EXT_NAME = "YAxUnit"
MODULE_PATH = Path("CommonModules/ЮТОкружениеСлужебныйКлиентСервер/Ext/Module.bsl")
OLD_BRANCH = (
    '\tИначе\n'
    '\t\tВызватьИсключение "Неподдерживаемый тип платформы";\n'
)
NEW_BRANCH = (
    '\tИначе\n'
    '\t\tОперационнаяСистема = Linux;\n'
    '\t\tАрхитектура = "aarch64";\n'
)
ARM_BRANCH = (
    '\tИначеЕсли ТипКлиентскойПлатформы = ТипПлатформы.Linux_aarch64 Тогда\n'
    '\t\tОперационнаяСистема = Linux;\n'
    '\t\tАрхитектура = "aarch64";\n'
)


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def find_ibcmd() -> str | None:
    env = os.environ.get("IBCMD_BIN", "")
    if env and Path(env).is_file() and os.access(env, os.X_OK):
        return env
    found = shutil.which("ibcmd")
    if found:
        return found
    candidates = sorted(Path("/opt/1cv8").glob("*/ibcmd"), reverse=True)
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def run(cmd: list[str]) -> None:
    result = subprocess.run(cmd, text=True, capture_output=True)
    if result.returncode != 0:
        sys.stderr.write(" ".join(cmd) + "\n")
        sys.stderr.write(result.stdout)
        sys.stderr.write(result.stderr)
        raise SystemExit(result.returncode)


def list_extensions(ibcmd: str, db: list[str]) -> list[str]:
    result = subprocess.run(
        [ibcmd, "infobase", "config", "extension", "list", *db],
        text=True, capture_output=True,
    )
    if result.returncode != 0:
        return []
    names = []
    for line in result.stdout.splitlines():
        if line.startswith("name") and ":" in line:
            names.append(line.split(":", 1)[1].strip().strip('"'))
    return names


def patch(cfe: Path, ibcmd: str) -> None:
    work = Path(tempfile.mkdtemp(prefix="yaxunit-patch-", dir=ROOT / "build"))
    try:
        ib = work / "ib"
        data = ib / "server-data"
        xml = work / "xml"
        data.mkdir(parents=True)
        db = [f"--db-path={ib}", f"--data={data}"]

        run([ibcmd, "infobase", "create", *db])
        run([
            ibcmd, "infobase", "config", "extension", "create", *db,
            "--name=YAxUnit", "--name-prefix=ЮТ", "--purpose=customization",
        ])
        run([ibcmd, "infobase", "config", "load", *db, f"--extension={EXT_NAME}", str(cfe)])
        names = list_extensions(ibcmd, db)
        if not names:
            raise SystemExit("Расширение YAxUnit не найдено после загрузки .cfe")
        ext = names[0]
        run([ibcmd, "infobase", "config", "export", *db, f"--extension={ext}", str(xml)])

        module = xml / MODULE_PATH
        source = module.read_text(encoding="utf-8-sig")
        if "aarch64" in source and "Неподдерживаемый тип платформы" not in source:
            print(f"YAxUnit уже поддерживает ARM64: {cfe}")
            return
        if OLD_BRANCH not in source:
            raise SystemExit("Не найден ожидаемый блок Платформа() в YAxUnit")
        source = source.replace(ARM_BRANCH, "", 1).replace(OLD_BRANCH, NEW_BRANCH, 1)
        module.write_text(source, encoding="utf-8")

        run([ibcmd, "infobase", "config", "import", *db, f"--extension={ext}", str(xml)])
        names = list_extensions(ibcmd, db)
        if not names:
            raise SystemExit("Расширение YAxUnit не найдено после импорта XML")
        ext = names[0]
        run([
            ibcmd, "infobase", "config", "extension", "update", *db,
            f"--name={ext}", "--safe-mode=no", "--unsafe-action-protection=no",
        ])
        run([ibcmd, "infobase", "config", "apply", *db, f"--extension={ext}", "--force"])
        patched = work / "YAxUnit.cfe"
        run([ibcmd, "infobase", "config", "save", *db, f"--extension={ext}", str(patched)])
        shutil.copyfile(patched, cfe)
        print(f"YAxUnit пропатчен для Linux ARM64: {cfe}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> None:
    cfe = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build/cache/deps/YAxUnit.cfe"
    if not cfe.is_file():
        raise SystemExit(f"Файл не найден: {cfe}")

    sidecar = cfe.with_name(cfe.name + ".arm64-patched")
    digest = md5(cfe)
    if sidecar.is_file() and sidecar.read_text().strip() == digest:
        print(f"YAxUnit уже пропатчен: {cfe}")
        return

    ibcmd = find_ibcmd()
    if not ibcmd:
        print("ibcmd не найден, патч YAxUnit для ARM64 пропущен", file=sys.stderr)
        return

    patch(cfe, ibcmd)
    sidecar.write_text(md5(cfe) + "\n")


if __name__ == "__main__":
    main()
