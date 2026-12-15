"""Run a syntax-only check with the local 1c-syntax parser. No downloads."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).with_name("BslSyntax.java")
# Modules packaged with the VS Code BSL Language Server 1.0.7 for macOS.
LIBS = {
    "antlr4-0.4.0.jar": "479a3ff2c060e53443684927c0881c39e4272852278a782d3aabd39782a56d0f",
    "bsl-parser-0.37.2.jar": "8333f0d589a4b9f6e865a3a534766a86be31fa452ff6572eab59611f47efaf7f",
    "utils-0.10.1.jar": "d3d95695d11d3d6461b0b11fa1e746a1b2376772a57da1e7199d1073f3ba8575",
}


def find_jar():
    if os.getenv("BSL_LS_JAR"):
        return Path(os.environ["BSL_LS_JAR"])
    storage = Path.home() / "Library/Application Support/Code/User/globalStorage/1c-syntax.language-1c-bsl"
    jars = sorted(storage.glob("bsl-language-server/v1.0.7/*.app/Contents/app/*-exec.jar"))
    if not jars:
        sys.exit("Укажите BSL_LS_JAR для BSL Language Server 1.0.7 или используйте make edt-main.")
    return jars[0]


def jdk():
    if os.getenv("BSL_JAVA_HOME"):
        return Path(os.environ["BSL_JAVA_HOME"]) / "bin"
    if sys.platform == "darwin":
        home = subprocess.check_output(["/usr/libexec/java_home", "-v", "21+"], text=True)
        return Path(home.strip()) / "bin"
    if not shutil.which("javac"):
        sys.exit("Укажите BSL_JAVA_HOME для JDK 21+")
    return Path(shutil.which("javac")).resolve().parent


def setup(java):
    key = hashlib.sha256(SOURCE.read_bytes() + str((LIBS, java)).encode()).hexdigest()
    base = ROOT / "build/bsl-syntax"
    base.mkdir(parents=True, exist_ok=True)
    target = base / key
    if not target.is_dir():
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            stage = Path(tmp)
            with zipfile.ZipFile(find_jar()) as jar:
                for name, expected in LIBS.items():
                    data = jar.read("BOOT-INF/lib/" + name)
                    if hashlib.sha256(data).hexdigest() != expected:
                        sys.exit(f"Проверьте версию BSL Language Server: отличается {name}")
                    (stage / name).write_bytes(data)
            subprocess.run([java / "javac", "-proc:none", "-encoding", "UTF-8", "-cp",
                            str(stage / "*"), "-d", stage, SOURCE], check=True)
            try:
                stage.rename(target)
            except OSError:
                if not target.is_dir():
                    raise
    for name, expected in LIBS.items():
        if hashlib.sha256((target / name).read_bytes()).hexdigest() != expected:
            sys.exit(f"Повреждён локальный кэш {target / name}")
    return os.pathsep.join(str(target / name) for name in (".", *LIBS))


def main(args):
    started = time.monotonic()
    files = [Path(p) for p in args] if args else sorted((ROOT / "edt").rglob("*.bsl"))
    if not files or any(not p.is_file() or p.suffix.lower() != ".bsl" for p in files):
        sys.exit("Нужны существующие файлы .bsl или запуск без аргументов для edt/")
    java = jdk()
    cp = setup(java)
    rc = subprocess.call([java / "java", "-Xmx1g", "-cp", cp, "BslSyntax", *files])
    print(f"Только синтаксис BSL, {time.monotonic()-started:.2f} с")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
