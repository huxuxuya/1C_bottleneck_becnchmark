#!/usr/bin/env python3
"""Generate cohesive 16x16 RGBA PNG CommonPictures for ЗапускБенчмарка in 1C:EDT."""

import math
from pathlib import Path
import uuid
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
PIC_DIR = ROOT / "edt" / "benchmark" / "src" / "CommonPictures"
SCALE = 8
SIZE = 16 * SCALE  # 128x128 supersampled -> 16x16 LANCZOS

# Cohesive v15 calm graphite + semantic accent palette (docs/ui.md)
GRAPHITE_DARK = (45, 47, 51, 255)    # #2D2F33
GRAPHITE = (82, 82, 91, 255)         # #52525B
GRAPHITE_SOFT = (233, 234, 237, 255) # #E9EAED
MUTED = (156, 163, 175, 255)         # #9CA3AF
MUTED_SOFT = (243, 244, 246, 255)    # #F3F4F6
SLATE = (51, 65, 85, 255)            # #334155
SLATE_SOFT = (226, 232, 240, 255)    # #E2E8F0
BLUE = (37, 99, 235, 255)            # #2563EB
BLUE_SOFT = (219, 234, 254, 255)     # #DBEAFE
GREEN = (34, 102, 68, 255)           # #226644
GREEN_SOFT = (229, 242, 235, 255)
AMBER = (180, 83, 9, 255)            # #B45309
AMBER_SOFT = (252, 241, 224, 255)
RED = (153, 52, 52, 255)             # #993434
RED_SOFT = (247, 230, 230, 255)
WHITE = (255, 255, 255, 255)

STROKE = 10


def new_canvas():
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def save_icon(img: Image.Image, out_path: Path):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    small = img.resize((16, 16), Image.Resampling.LANCZOS)
    small.save(out_path, format="PNG")


def draw_server(d: ImageDraw.ImageDraw):
    # Two stacked rounded server blades with widened dot-to-bar gap
    d.rounded_rectangle([14, 16, 114, 56], radius=12, fill=BLUE_SOFT, outline=BLUE, width=STROKE)
    d.rounded_rectangle([14, 72, 114, 112], radius=12, fill=SLATE_SOFT, outline=SLATE, width=STROKE)
    d.ellipse([28, 30, 40, 42], fill=BLUE)
    d.line([58, 36, 98, 36], fill=BLUE, width=STROKE)
    d.ellipse([28, 86, 40, 98], fill=SLATE)
    d.line([58, 92, 98, 92], fill=SLATE, width=STROKE)


def draw_db(d: ImageDraw.ImageDraw):
    # Clean database cylinder
    d.rectangle([20, 30, 108, 98], fill=BLUE_SOFT)
    d.line([20, 30, 20, 98], fill=BLUE, width=STROKE)
    d.line([108, 30, 108, 98], fill=BLUE, width=STROKE)
    d.arc([20, 82, 108, 114], start=0, end=180, fill=BLUE, width=STROKE)
    d.arc([20, 50, 108, 82], start=0, end=180, fill=BLUE, width=STROKE)
    d.ellipse([20, 14, 108, 46], fill=BLUE_SOFT, outline=BLUE, width=STROKE)


def draw_client(d: ImageDraw.ImageDraw):
    # Clean monitor with stand
    d.rounded_rectangle([14, 18, 114, 86], radius=12, fill=SLATE_SOFT, outline=SLATE, width=STROKE)
    d.line([64, 86, 64, 108], fill=SLATE, width=STROKE)
    d.line([40, 108, 88, 108], fill=SLATE, width=STROKE)
    d.line([34, 52, 94, 52], fill=BLUE, width=STROKE)


def draw_network_disk(d: ImageDraw.ImageDraw):
    # Drive + signal pulse
    d.rounded_rectangle([16, 64, 112, 110], radius=12, fill=SLATE_SOFT, outline=SLATE, width=STROKE)
    d.ellipse([32, 81, 44, 93], fill=BLUE)
    d.line([58, 87, 94, 87], fill=SLATE, width=STROKE)
    # Up/down network chevrons
    d.line([40, 48, 40, 18], fill=BLUE, width=STROKE)
    d.line([26, 32, 40, 18], fill=BLUE, width=STROKE)
    d.line([54, 32, 40, 18], fill=BLUE, width=STROKE)
    d.line([88, 18, 88, 48], fill=SLATE, width=STROKE)
    d.line([74, 34, 88, 48], fill=SLATE, width=STROKE)
    d.line([102, 34, 88, 48], fill=SLATE, width=STROKE)


def draw_storage(d: ImageDraw.ImageDraw):
    # Clean wide storage drive chassis with LED bar
    d.rounded_rectangle([12, 34, 116, 94], radius=14, fill=SLATE_SOFT, outline=SLATE, width=STROKE)
    d.ellipse([28, 57, 42, 71], fill=BLUE)
    d.line([58, 64, 98, 64], fill=BLUE, width=STROKE)


def draw_network(d: ImageDraw.ImageDraw):
    # Crisp opposing traffic arrows
    d.line([20, 42, 102, 42], fill=BLUE, width=STROKE)
    d.line([78, 22, 102, 42, 78, 62], fill=BLUE, width=STROKE, joint="curve")
    d.line([108, 86, 26, 86], fill=SLATE, width=STROKE)
    d.line([50, 66, 26, 86, 50, 106], fill=SLATE, width=STROKE, joint="curve")


def draw_history(d: ImageDraw.ImageDraw):
    # Minimal slate/blue clock icon for History button
    d.ellipse([14, 14, 114, 114], fill=SLATE_SOFT, outline=SLATE, width=STROKE)
    d.line([64, 34, 64, 66, 88, 78], fill=BLUE, width=STROKE, joint="curve")


def draw_business_ops(d: ImageDraw.ImageDraw):
    # Clean document with folded corner + crisp ledger lines
    poly = [(22, 14), (80, 14), (106, 40), (106, 114), (22, 114)]
    d.polygon(poly, fill=GRAPHITE_SOFT)
    d.line(poly + [poly[0]], fill=GRAPHITE_DARK, width=STROKE, joint="curve")
    d.line([(78, 16), (78, 42), (104, 42)], fill=GRAPHITE_DARK, width=8, joint="curve")
    d.line([(38, 60), (88, 60)], fill=GRAPHITE_DARK, width=9)
    d.line([(38, 82), (88, 82)], fill=GRAPHITE, width=9)
    d.line([(38, 100), (68, 100)], fill=GRAPHITE, width=9)


def draw_tpc_gauge(d: ImageDraw.ImageDraw):
    # Crisp benchmark speedometer gauge for TPC-1C
    bbox = [14, 18, 114, 118]
    d.pieslice(bbox, start=150, end=30, fill=GRAPHITE_SOFT)
    d.arc(bbox, start=150, end=30, fill=GRAPHITE_DARK, width=STROKE + 1)
    cx, cy = 64, 70
    ang = math.radians(-42)
    nx = cx + int(34 * math.cos(ang))
    ny = cy + int(34 * math.sin(ang))
    d.line([(cx, cy), (nx, ny)], fill=GRAPHITE_DARK, width=STROKE)
    d.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], fill=GRAPHITE_DARK)
    d.line([(32, 108), (96, 108)], fill=GRAPHITE, width=8)


def draw_load_bars(d: ImageDraw.ImageDraw):
    # Three crisp ascending bars for load ladder 1 -> 2 -> 4
    d.rounded_rectangle([14, 70, 38, 112], radius=5, fill=GRAPHITE_SOFT, outline=GRAPHITE_DARK, width=8)
    d.rounded_rectangle([52, 46, 76, 112], radius=5, fill=GRAPHITE_SOFT, outline=GRAPHITE_DARK, width=8)
    d.rounded_rectangle([90, 20, 114, 112], radius=5, fill=GRAPHITE_DARK, outline=GRAPHITE_DARK, width=8)


def draw_status_ok(d: ImageDraw.ImageDraw):
    d.ellipse([12, 12, 116, 116], fill=GREEN_SOFT, outline=GREEN, width=STROKE)
    d.line([36, 65, 56, 85, 92, 43], fill=GREEN, width=STROKE + 2, joint="curve")


def draw_status_warn(d: ImageDraw.ImageDraw):
    d.ellipse([12, 12, 116, 116], fill=AMBER_SOFT, outline=AMBER, width=STROKE)
    d.line([64, 34, 64, 72], fill=AMBER, width=STROKE + 2)
    d.ellipse([56, 82, 72, 98], fill=AMBER)


def draw_status_bottleneck(d: ImageDraw.ImageDraw):
    d.ellipse([12, 12, 116, 116], fill=RED_SOFT, outline=RED, width=STROKE)
    d.line([64, 34, 64, 72], fill=RED, width=STROKE + 2)
    d.ellipse([56, 82, 72, 98], fill=RED)


def draw_status_out_of_profile(d: ImageDraw.ImageDraw):
    d.ellipse([16, 16, 112, 112], fill=MUTED_SOFT, outline=MUTED, width=STROKE)
    d.line([36, 92, 92, 36], fill=MUTED, width=STROKE)


def draw_status_unchecked(d: ImageDraw.ImageDraw):
    d.ellipse([16, 16, 112, 112], fill=(250, 250, 250, 255), outline=GRAPHITE, width=STROKE)


def draw_status_error(d: ImageDraw.ImageDraw):
    d.ellipse([12, 12, 116, 116], fill=RED, outline=RED, width=STROKE)
    d.line([42, 42, 86, 86], fill=WHITE, width=STROKE + 2)
    d.line([86, 42, 42, 86], fill=WHITE, width=STROKE + 2)


def draw_action_run(d: ImageDraw.ImageDraw):
    d.ellipse([10, 10, 118, 118], fill=BLUE)
    d.polygon([(48, 34), (94, 64), (48, 94)], fill=WHITE)


def draw_action_stop(d: ImageDraw.ImageDraw):
    d.ellipse([10, 10, 118, 118], fill=RED_SOFT, outline=RED, width=STROKE)
    d.rounded_rectangle([44, 44, 84, 84], radius=6, fill=RED)


def draw_action_deepen(d: ImageDraw.ImageDraw):
    # Magnifying glass focused on detail
    d.ellipse([18, 18, 86, 86], fill=BLUE_SOFT, outline=BLUE, width=STROKE)
    d.line([76, 76, 110, 110], fill=BLUE, width=STROKE + 2)


def draw_action_compare(d: ImageDraw.ImageDraw):
    # Two side-by-side metric bars
    d.rounded_rectangle([18, 54, 54, 108], radius=8, fill=SLATE_SOFT, outline=SLATE, width=STROKE)
    d.rounded_rectangle([74, 22, 110, 108], radius=8, fill=BLUE_SOFT, outline=BLUE, width=STROKE)


def draw_action_export(d: ImageDraw.ImageDraw):
    d.line([64, 82, 64, 18], fill=BLUE, width=STROKE)
    d.line([40, 42, 64, 18, 88, 42], fill=BLUE, width=STROKE, joint="curve")
    d.line([20, 74, 20, 108, 108, 108, 108, 74], fill=SLATE, width=STROKE, joint="curve")


def draw_action_import(d: ImageDraw.ImageDraw):
    d.line([64, 18, 64, 82], fill=BLUE, width=STROKE)
    d.line([40, 58, 64, 82, 88, 58], fill=BLUE, width=STROKE, joint="curve")
    d.line([20, 74, 20, 108, 108, 108, 108, 74], fill=SLATE, width=STROKE, joint="curve")


ICONS = [
    ("БенчмаркСлойСерверПриложений", "Слой: Сервер приложений", draw_server),
    ("БенчмаркСлойСУБД", "Слой: СУБД", draw_db),
    ("БенчмаркСлойКлиент", "Слой: Клиент", draw_client),
    ("БенчмаркСлойСетьДиск", "Слой: Сеть и диск", draw_network_disk),
    ("БенчмаркСлойХранилище", "Слой: Хранилище", draw_storage),
    ("БенчмаркСлойСеть", "Слой: Сеть", draw_network),
    ("БенчмаркСлойОперации", "Слой: Бизнес-операции", draw_business_ops),
    ("БенчмаркСлойTPC", "Слой: TPC-1C", draw_tpc_gauge),
    ("БенчмаркСлойНагрузка", "Слой: Нагрузочные испытания", draw_load_bars),
    ("БенчмаркСтартИстория", "Действие: История", draw_history),
    ("БенчмаркСтатусНорма", "Статус: Норма", draw_status_ok),
    ("БенчмаркСтатусВнимание", "Статус: Внимание", draw_status_warn),
    ("БенчмаркСтатусУзкоеМесто", "Статус: Узкое место", draw_status_bottleneck),
    ("БенчмаркСтатусВнеПрофиля", "Статус: Не входит в профиль", draw_status_out_of_profile),
    ("БенчмаркСтатусНеПроверено", "Статус: Не проверено", draw_status_unchecked),
    ("БенчмаркСтатусОшибка", "Статус: Ошибка", draw_status_error),
    ("БенчмаркДействиеЗапустить", "Действие: Запустить", draw_action_run),
    ("БенчмаркДействиеОстановить", "Действие: Остановить", draw_action_stop),
    ("БенчмаркДействиеУглубить", "Действие: Углубить", draw_action_deepen),
    ("БенчмаркДействиеСравнить", "Действие: Сравнить", draw_action_compare),
    ("БенчмаркДействиеЭкспорт", "Действие: Экспортировать", draw_action_export),
    ("БенчмаркДействиеИмпорт", "Действие: Загрузить JSON", draw_action_import),
]


def main():
    for name, synonym, fn in ICONS:
        folder = PIC_DIR / name
        folder.mkdir(parents=True, exist_ok=True)
        img, d = new_canvas()
        fn(d)
        save_icon(img, folder / "Picture.png")
        uid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"1c-benchmark-icon.{name}"))
        mdo = f'''<?xml version="1.0" encoding="UTF-8"?>
<mdclass:CommonPicture xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass" uuid="{uid}">
  <name>{name}</name>
  <synonym>
    <key>ru</key>
    <value>{synonym}</value>
  </synonym>
</mdclass:CommonPicture>
'''
        (folder / f"{name}.mdo").write_text(mdo, encoding="utf-8")
    print(f"Generated {len(ICONS)} CommonPictures (16x16 PNG) in {PIC_DIR}")


if __name__ == "__main__":
    main()
