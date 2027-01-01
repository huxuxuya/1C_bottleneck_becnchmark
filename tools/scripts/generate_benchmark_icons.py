#!/usr/bin/env python3
"""Render benchmark CommonPictures as transparent PNGs (librsvg CLI + Pillow)."""

from io import BytesIO
from pathlib import Path
import subprocess

from PIL import Image

PIC_DIR = Path(__file__).resolve().parents[2] / "edt/benchmark/src/CommonPictures"
INK = "#303D49"
TEAL = "#107970"
MINT = "#D9F1EB"
MUTED = "#798692"
PAPER = "#F3F7F8"
GREEN = "#226644"
RED = "#993434"
AMBER = "#A15A12"


def path(d, stroke=INK, fill="none", width=1.5):
    return f'<path d="{d}" stroke="{stroke}" fill="{fill}" stroke-width="{width}"/>'


def box(x, y, w, h, fill=PAPER, stroke=INK, radius=1.4, width=1.5):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>')


def disc(x, y, r, fill, stroke="none"):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{fill}" stroke="{stroke}"/>'


def solid(d, color=TEAL):
    return path(d, "none", color)


def bars():
    return (box(1.5, 9, 3, 5, "none", INK, .6) + box(6.5, 6, 3, 8, "none", INK, .6)
            + box(11, 2, 4, 12.75, TEAL, "none", 1))


CLIENT = (box(1.25, 2, 13.5, 9) + path("M8 11v3m-3 0h6")
          + path("M4 7.5h2l1.5-3 1.5 4 1.3-2H12", TEAL, width=1.25))
SERVER = "".join(box(1.5, y, 13, 5) + disc(4.5, y+2.5, 1, TEAL)
                 + path(f"M8 {y+2.5}h3.5", TEAL) for y in (2, 9))
DB = (path("M2.5 4v8a5.5 2.5 0 0 0 11 0V4", fill=PAPER)
      + path("M2.5 8a5.5 2.5 0 0 0 11 0", TEAL)
      + path("M2.5 4a5.5 2.5 0 1 0 11 0a5.5 2.5 0 1 0-11 0", fill=MINT))
STORAGE = box(1.5, 8, 13, 6) + disc(4.5, 11, 1, TEAL) + path("M8 11h3.5", TEAL)
COMPARE = path("M2 5h12l-3-3m3 3-3 3") + path("M14 11H2l3-3m-3 3 3 3", TEAL)
TRAY = path("M2 10v3q0 1 1 1h10q1 0 1-1v-3")
DOWN = path("M8 1.5v9M4.5 7 8 10.5 11.5 7", TEAL, width=1.8)
CHECK = "M4.8 8.2 7 10.4l4.3-4.8"

ICONS = {
    "СлойКлиент": CLIENT,
    "СлойСерверПриложений": SERVER,
    "СлойСУБД": DB,
    "СлойХранилище": STORAGE + path("M1.5 10 4 3q.2-.7 1-.7h6q.8 0 1 .7l2.5 7"),
    "СлойСетьДиск": STORAGE + path("M2 3.5h12M4 1.5l-2 2 2 2m8-4 2 2-2 2", TEAL),
    "СлойСеть": (path("M8 5v3H3v3m5-3h5v3") + box(6, 1, 4, 4, MINT, TEAL, 1)
                 + box(1, 11, 4, 4, radius=1) + box(11, 11, 4, 4, radius=1)),
    "СлойОперации": (path("M3 14.5v-13h6l4 4v9zM9 2v4h4", fill=PAPER)
                     + path("M5.5 9h5m-5 2.5H9", TEAL)),
    "СлойTPC": (path("M2 12a6.5 6.5 0 1 1 12 0M5 14h6")
                + path("M8 9.5 11 6", TEAL, width=2) + disc(8, 9.5, 1.4, TEAL)),
    "СлойНагрузка": bars(),
    "СтартИстория": path("M1.5 2.5v4h4M2 6a6.3 6.3 0 1 1 .6 5.5") + path("M8 4.5V8l3 1.5", TEAL),
    "ДействиеЗапустить": disc(8, 8, 7, INK) + solid("M6 4.3 12 8 6 11.7Z", "white"),
    "ДействиеОстановить": disc(8, 8, 7, RED) + box(5, 5, 6, 6, "white", "none", .8),
    "ДействиеУглубить": (disc(6.7, 6.7, 5, PAPER, INK) + path("M10.5 10.5l4 4", width=2)
                         + path("M4.5 6.7h4.4M6.7 4.5v4.4", TEAL)),
    "ДействиеСравнить": COMPARE,
    "ДействиеЭкспорт": TRAY + path("M8 11V1.5M4.5 5 8 1.5 11.5 5", TEAL, width=1.8),
    "ДействиеИмпорт": TRAY + DOWN,
    "ДействиеСправка": (disc(8, 8, 6.5, PAPER, INK)
                        + path("M5.8 6a2.25 2 0 1 1 3.6 1.6Q8 8.4 8 9", TEAL, width=1.8)
                        + disc(8, 11.7, 1, TEAL)),
    "СтатусНорма": disc(8, 8, 6.5, "#E5F2EB", GREEN) + path(CHECK, GREEN, width=2),
    "СтатусВнимание": (path("M7 2.5q1-1.8 2 0l6 10q.7 1.5-1 1.5H2q-1.7 0-1-1.5Z", AMBER, "#FFF3DD")
                       + path("M8 6v3", AMBER) + disc(8, 11.5, .9, AMBER)),
    "СтатусУзкоеМесто": (disc(8, 8, 6.5, "#F9EAEA", RED)
                         + path("M8 4.5V9", RED, width=2) + disc(8, 11.6, 1, RED)),
    "СтатусОшибка": disc(8, 8, 7, RED) + path("M5.5 5.5l5 5m0-5-5 5", "white", width=2),
    "СтатусВнеПрофиля": disc(8, 8, 6, PAPER, MUTED) + path("M4 12l8-8", MUTED),
    "СтатусНеПроверено": disc(8, 8, 6, "none", MUTED),
    "РольA": path("M2.5 14.5v-13M3 2h11l-3 4 3 4H3", fill=INK),
    "РольB": solid("M3 1 15 8 3 15Z"),
    "ИсточникНаш": box(1.25, 2, 13.5, 9) + path("M8 11v3m-3 0h6") + path("M6 6.5h4", TEAL),
    "ИсточникЗагружен": (path("M4 10a3 3 0 1 1 0-6 4.4 4.4 0 0 1 8.4 1A2.5 2.5 0 0 1 12 10", fill=PAPER)
                          + path("M8 7v7m-3-3 3 3 3-3", TEAL, width=1.8)),
    "ИсточникВОблаке": (box(1, 3, 12, 8) + path("M7 11v3m-3 0h6") + disc(12, 4, 4, TEAL)
                        + path("M10 4l1.4 1.4L14 2.8", "white")),
    "ОСWindows": "".join(box(x, y, 6, 6, TEAL if x == y == 1 else INK, "none", .6)
                         for x in (1, 9) for y in (1, 9)),
    "ОСLinux": (box(1, 2, 14, 12, INK, "none", 2) + path("M4 5.5 6.5 8 4 10.5", "white")
                + path("M8.5 10.5H12", "#74DFCC")),
    "ОСMac": (solid("M8 5C3 2 0 7 3 12Q5 16 7 14.5Q8 14 9 14.5Q12 16 14 11.5Q10 9 13.5 5.5Q12 3 8 5", INK)
              + solid("M8 4Q8 1 11.5 .5Q11 4 8 4")),
}

# Each group is one host. Lowercase roles have unknown placement.
TOPOLOGIES = {
    "К_СБ": ("K", "SD"),
    "КБ_С": ("KD", "S"),
    "КС_Б": ("KS", "D"),
    "КС_БНеизв": ("KS", "d"),
    "НеОпределена": ("k", "S", "d"),
    "ОдинУзел": ("KSD",),
    "ТриУзла": ("K", "S", "D"),
    "Файловая": ("KF",),
}
ROLES = {"K": (CLIENT, "КЛИЕНТ"), "S": (SERVER, "СЕРВЕР"), "D": (DB, "СУБД"), "F": (DB, "1СD")}


def symbol(icon, x, y, size):
    return f'<g transform="translate({x} {y}) scale({size/16})">{icon}</g>'


def topology(groups):
    step = (240 - 16 * len(groups)) / sum(map(len, groups))
    x = 8
    svg = path("M32 32H208", TEAL, width=2)
    for group in groups:
        w = step * len(group)
        unknown = group.islower()
        svg += '<g stroke-dasharray="4 3">' if unknown else '<g>'
        svg += box(x, 5, w, 54, "white" if unknown else PAPER, MUTED if unknown else "#B9CFCE", 8)
        svg += '</g>' + disc(x+w-7, 12, 2, MUTED if unknown else TEAL)
        for i, role in enumerate(group.upper()):
            icon, label = ROLES[role]
            cx = x + step * (i + .5)
            if i:
                svg += path(f"M{x+i*step} 15v34", "#D5E1E3", width=1)
            svg += f'<g opacity="{.55 if unknown else 1}">' + symbol(icon, cx-10, 14, 20)
            svg += (f'<text x="{cx}" y="48" text-anchor="middle" fill="{INK}" stroke="none" '
                    f'font-family="Arial, sans-serif" font-size="9" font-weight="bold">{label}</text></g>')
        x += w + 16
    return svg


def render(name, content, width=16, height=16):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round">{content}</svg>')
    png = subprocess.run(["rsvg-convert", "--zoom", "6"], input=svg.encode(),
                         stdout=subprocess.PIPE, check=True).stdout
    image = Image.open(BytesIO(png)).convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
    image.save(PIC_DIR / ("Бенчмарк" + name) / "Picture.png")


def main():
    for name, icon in ICONS.items():
        render(name, icon)
    render("ДекорЭталон", box(1, 1, 30, 30, PAPER, INK, 7) + symbol(bars(), 5, 5, 22), 32, 32)
    for name, icon in [("Клиент", CLIENT), ("Сервер", SERVER), ("База", DB)]:
        render("Стенд" + name, symbol(icon, 19, 7, 66), 104, 80)
    for name, groups in TOPOLOGIES.items():
        render("Топология" + name, topology(groups), 240, 64)


if __name__ == "__main__":
    main()
