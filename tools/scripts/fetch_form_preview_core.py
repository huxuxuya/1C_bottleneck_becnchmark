#!/usr/bin/env python3
"""Recreate the checked-in BslEdit preview-core subset at its pinned commit."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
LOCK_PATH = ROOT / "tools/form-preview/core-lock.json"
DEST = ROOT / "tools/form-preview/vendor/core"


def run(args: list[str], cwd: Path | None = None) -> str:
    result = subprocess.run(args, cwd=cwd, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"Команда завершилась с кодом {result.returncode}: {' '.join(args)}\n{result.stderr}")
    return result.stdout.strip()


def main() -> int:
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    repo_url = lock["repositoryUrl"] + ".git"
    revision = lock["commit"]
    package_path = lock["packagePath"]
    git = shutil.which("git")
    if not git:
        raise RuntimeError("Для получения pinned-ядра необходим git")

    with tempfile.TemporaryDirectory(prefix="bsledit-core-fetch-") as temp_name:
        temp = Path(temp_name)
        checkout = temp / "repo"
        stage = temp / "core"
        run([git, "clone", "--quiet", "--filter=blob:none", "--no-checkout", repo_url, str(checkout)])
        run([git, "fetch", "--quiet", "--depth", "1", "origin", revision], cwd=checkout)
        run([git, "checkout", "--quiet", "--detach", "FETCH_HEAD"], cwd=checkout)
        actual = run([git, "rev-parse", "HEAD"], cwd=checkout)
        if actual != revision:
            raise RuntimeError(f"Получен commit {actual}, ожидался {revision}")

        source = checkout / package_path
        for path, expected in lock["verifiedGitBlobShas"].items():
            source_path = checkout / "LICENSE" if path == "LICENSE" else source / path
            actual_sha = run([git, "hash-object", str(source_path)], cwd=checkout)
            if actual_sha != expected:
                raise RuntimeError(f"Хеш {path} не совпал: {actual_sha}, ожидался {expected}")
        tree_sha = run([git, "rev-parse", f"{revision}:{package_path}/browser/std-pictures"], cwd=checkout)
        if tree_sha != lock["stdPicturesTreeSha"]:
            raise RuntimeError(f"Каталог std-pictures отличается: {tree_sha}")

        stage.mkdir()
        shutil.copy2(checkout / "LICENSE", stage / "LICENSE")
        shutil.copy2(source / "package.json", stage / "package.json")
        shutil.copy2(source / "assets.manifest.json", stage / "assets.manifest.json")
        browser = stage / "browser"
        browser.mkdir()
        for relative in lock["verifiedGitBlobShas"]:
            if relative.startswith("browser/"):
                source_file = source / relative
                shutil.copy2(source_file, browser / Path(relative).name)
        shutil.copytree(source / "browser/std-pictures", browser / "std-pictures")

        backup = temp / "core-old"
        if DEST.exists():
            os.replace(DEST, backup)
        try:
            DEST.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage, DEST)
        except Exception:
            if backup.exists() and not DEST.exists():
                os.replace(backup, DEST)
            raise

    print(f"BslEdit {revision} восстановлен в {DEST.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"form-preview-core-fetch: {exc}", file=sys.stderr)
        raise SystemExit(1)
