"""Fast local form checks and exact source comparison with previous EDT runs."""
from pathlib import Path
import os
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]


def main():
    os.chdir(ROOT)
    start = time.monotonic()
    form = Path("edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Form.form")
    ET.parse(form)
    print(f"XML читается: {form}", flush=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import sync_baselines
    if sync_baselines.check_baselines() != 0:
        raise SystemExit(1)
    print(f"Статика пройдена за {time.monotonic()-start:.2f} с. Компиляция и клиент не запускались.", flush=True)
    reports = [p for pattern in ("*/result*.tsv", "*/*/result*.tsv")
               for p in Path("build").glob(pattern)
               if p.is_file() and p.stat().st_size and (p.parent / "edt").is_dir()]
    for report in sorted(reports, key=lambda p: p.stat().st_mtime, reverse=True):
        for project in ("benchmark", "BenchmarkTests"):
            src = Path("edt") / project
            snapshot = report.parent / src
            if not snapshot.is_dir():
                break
            result = subprocess.run(["diff", "-qr", src, snapshot], stdout=subprocess.DEVNULL)
            if result.returncode > 1:
                result.check_returncode()
            if result.returncode:
                break
        else:
            print(f"Оба проекта совпадают со снимком: {report.parent}/edt")
            print(f"Кандидат для проверки: {report}. Сверь завершение validate, среду и диагностику.")
            break
    else:
        print("Среди просмотренных отчётов совпадение не найдено.")
    print(f"Всего {time.monotonic()-start:.2f} с")


if __name__ == "__main__":
    main()
