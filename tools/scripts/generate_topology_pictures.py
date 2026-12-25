#!/usr/bin/env python3
"""Generate crisp 4x-supersampled monochrome/graphite topology schematic PNGs
for 1C:Enterprise 8.5 Taxi CommonPictures (168x56 RGBA, transparent background).

Matches docs/forms/visual-system.md (v15) palette strictly:
  - Active border / primary glyph: #27272A
  - Secondary glyph / link hairline: #71717A
  - Internal shared-role divider: #E4E4E7
  - Confirmed host fill: #F4F4F5
  - Unconfirmed / dashed outline: #A1A1AA
"""

import math
import uuid
from pathlib import Path
from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[2]
PICTURES_DIR = ROOT / "edt/benchmark/src/CommonPictures"
NAMESPACE = uuid.UUID("9f3d2a7e-4b11-5c88-a2f4-1c8500000001")

SCALE = 4
W, H = 168 * SCALE, 56 * SCALE

INK = (39, 39, 42, 255)          # #27272A
INK_SOFT = (82, 82, 91, 255)     # #52525B
MUTED = (113, 113, 122, 255)     # #71717A
DASHED = (161, 161, 170, 255)    # #A1A1AA
DIVIDER = (228, 228, 231, 255)   # #E4E4E7
FILL = (244, 244, 245, 255)      # #F4F4F5
TRANSPARENT = (0, 0, 0, 0)


def px(v: float) -> float:
    return v * SCALE


def draw_dashed_rounded_rect(draw: ImageDraw.ImageDraw, box, radius: float, color, width: int):
    """Draw a clean dashed rounded rectangle."""
    x0, y0, x1, y1 = box
    r = radius
    dash = px(4.5)
    gap = px(3.0)

    def dashed_line(ax, ay, bx, by):
        dist = math.hypot(bx - ax, by - ay)
        if dist == 0:
            return
        dx, dy = (bx - ax) / dist, (by - ay) / dist
        pos = 0.0
        while pos < dist:
            end = min(pos + dash, dist)
            draw.line([(ax + dx * pos, ay + dy * pos), (ax + dx * end, ay + dy * end)], fill=color, width=width)
            pos += dash + gap

    # Straight edges
    dashed_line(x0 + r, y0, x1 - r, y0)
    dashed_line(x0 + r, y1, x1 - r, y1)
    dashed_line(x0, y0 + r, x0, y1 - r)
    dashed_line(x1, y0 + r, x1, y1 - r)
    # Corner arcs (solid subtle caps look sharpest)
    draw.arc([x0, y0, x0 + 2 * r, y0 + 2 * r], 180, 270, fill=color, width=width)
    draw.arc([x1 - 2 * r, y0, x1, y0 + 2 * r], 270, 360, fill=color, width=width)
    draw.arc([x1 - 2 * r, y1 - 2 * r, x1, y1], 0, 90, fill=color, width=width)
    draw.arc([x0, y1 - 2 * r, x0 + 2 * r, y1], 90, 180, fill=color, width=width)


def draw_client_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, color):
    """Minimal monitor outline + stand bar (~18x18 px logical)."""
    sw = int(px(1.5))
    draw.rounded_rectangle(
        [cx - px(8), cy - px(7), cx + px(8), cy + px(4)],
        radius=px(2),
        outline=color,
        width=sw,
    )
    draw.line([(cx, cy + px(4)), (cx, cy + px(7.5))], fill=color, width=sw)
    draw.line([(cx - px(5), cy + px(7.5)), (cx + px(5), cy + px(7.5))], fill=color, width=sw)


def draw_server_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, color):
    """Two stacked horizontal rack blades + tiny status dots (~18x18 px logical)."""
    sw = int(px(1.4))
    for dy in (-px(4.5), px(4.5)):
        draw.rounded_rectangle(
            [cx - px(8), cy + dy - px(3.5), cx + px(8), cy + dy + px(3.5)],
            radius=px(1.6),
            outline=color,
            width=sw,
        )
        # Status dot on left blade
        r = px(1.1)
        draw.ellipse([cx - px(5.2) - r, cy + dy - r, cx - px(5.2) + r, cy + dy + r], fill=color)
        # Vent lines on right
        draw.line([(cx + px(0.5), cy + dy), (cx + px(5.2), cy + dy)], fill=color, width=int(px(1.1)))


def draw_db_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, color):
    """Clean 3-arc database cylinder (~16x18 px logical)."""
    sw = int(px(1.4))
    rx = px(7.5)
    ry = px(3.0)
    top_y = cy - px(5.5)
    mid_y = cy
    bot_y = cy + px(5.5)
    draw.ellipse([cx - rx, top_y - ry, cx + rx, top_y + ry], outline=color, width=sw)
    draw.line([(cx - rx, top_y), (cx - rx, bot_y)], fill=color, width=sw)
    draw.line([(cx + rx, top_y), (cx + rx, bot_y)], fill=color, width=sw)
    draw.arc([cx - rx, mid_y - ry, cx + rx, mid_y + ry], 0, 180, fill=color, width=sw)
    draw.arc([cx - rx, bot_y - ry, cx + rx, bot_y + ry], 0, 180, fill=color, width=sw)


GLYPHS = {
    "C": draw_client_glyph,
    "S": draw_server_glyph,
    "D": draw_db_glyph,
}


def draw_link(draw: ImageDraw.ImageDraw, x0: float, x1: float, y: float, dashed: bool = False):
    color = DASHED if dashed else MUTED
    sw = int(px(1.4))
    if dashed:
        dash, gap = px(3.0), px(2.5)
        pos = x0 + px(2)
        while pos < x1 - px(2):
            end = min(pos + dash, x1 - px(2))
            draw.line([(pos, y), (end, y)], fill=color, width=sw)
            pos += dash + gap
    else:
        draw.line([(x0, y), (x1, y)], fill=color, width=sw)
    r = px(2.0)
    for ex in (x0, x1):
        draw.ellipse([ex - r, y - r, ex + r, y + r], fill=color)


def render_schematic(nodes, border_color=INK, file_mode=False):
    """nodes: list of (roles_list, confirmed_bool)."""
    img = Image.new("RGBA", (W, H), TRANSPARENT)
    draw = ImageDraw.Draw(img)

    margin_x = px(6)
    top_y = px(7)
    bot_y = H - px(7)
    mid_y = (top_y + bot_y) / 2.0
    gap = px(14) if len(nodes) == 2 else px(10)
    slot_w = px(36)

    # Calculate exact width per node proportional to role count
    role_counts = [len(roles) for roles, _ in nodes]
    total_w = sum(rc * slot_w + (rc - 1) * px(4) + px(14) for rc in role_counts) + gap * (len(nodes) - 1)
    cur_x = (W - total_w) / 2.0
    if cur_x < margin_x:
        # Compress evenly if 3 boxes
        scale_fit = (W - 2 * margin_x - gap * (len(nodes) - 1)) / sum(
            rc * slot_w + (rc - 1) * px(4) + px(14) for rc in role_counts
        )
        cur_x = margin_x
    else:
        scale_fit = 1.0

    rects = []
    for idx, (roles, confirmed) in enumerate(nodes):
        raw_w = len(roles) * slot_w + (len(roles) - 1) * px(4) + px(14)
        bw = raw_w * scale_fit
        x0, x1 = cur_x, cur_x + bw
        rects.append((x0, x1, confirmed))

        if confirmed:
            bc = INK_SOFT if file_mode else border_color
            draw.rounded_rectangle(
                [x0, top_y, x1, bot_y],
                radius=px(8),
                fill=FILL,
                outline=bc,
                width=int(px(1.5)),
            )
            gc = INK_SOFT if file_mode else INK
        else:
            draw_dashed_rounded_rect(draw, [x0, top_y, x1, bot_y], px(8), DASHED, int(px(1.5)))
            gc = DASHED

        # Place role glyphs inside chassis with subtle vertical dividers
        step = (x1 - x0) / len(roles)
        for r_idx, role in enumerate(roles):
            gcx = x0 + step * (r_idx + 0.5)
            GLYPHS[role](draw, gcx, mid_y, gc)
            if r_idx > 0:
                dx = x0 + step * r_idx
                draw.line([(dx, mid_y - px(10)), (dx, mid_y + px(10))], fill=DIVIDER, width=int(px(1.1)))

        cur_x = x1 + gap

    # Draw connecting links between separate boxes
    for idx in range(len(rects) - 1):
        _, x_left, conf_l = rects[idx]
        x_right, _, conf_r = rects[idx + 1]
        draw_link(draw, x_left, x_right, mid_y, dashed=not (conf_l and conf_r))

    return img.resize((168, 56), Image.Resampling.LANCZOS)


SCHEMATICS = [
    ("БенчмаркТопологияФайловая", "Топология: файловая ИБ (1 узел)", [(["C", "S", "D"], True)], True),
    ("БенчмаркТопологияОдинУзел", "Топология: все роли на одном узле", [(["C", "S", "D"], True)], False),
    ("БенчмаркТопологияКС_Б", "Топология: клиент и сервер вместе, СУБД отдельно", [(["C", "S"], True), (["D"], True)], False),
    ("БенчмаркТопологияК_СБ", "Топология: клиент отдельно, сервер и СУБД вместе", [(["C"], True), (["S", "D"], True)], False),
    ("БенчмаркТопологияКБ_С", "Топология: клиент и СУБД вместе, сервер отдельно", [(["C", "D"], True), (["S"], True)], False),
    ("БенчмаркТопологияТриУзла", "Топология: три раздельных узла", [(["C"], True), (["S"], True), (["D"], True)], False),
    ("БенчмаркТопологияКС_БНеизв", "Топология: клиент и сервер вместе, СУБД не подтверждена", [(["C", "S"], True), (["D"], False)], False),
    ("БенчмаркТопологияНеОпределена", "Топология: размещение не определено", [(["C"], False), (["S"], True), (["D"], False)], False),
]


def write_mdo(pic_dir: Path, name: str, synonym: str):
    pic_uuid = uuid.uuid5(NAMESPACE, name)
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<mdclass:CommonPicture xmlns:mdclass="http://g5.1c.ru/v8/dt/metadata/mdclass" uuid="{pic_uuid}">
  <name>{name}</name>
  <synonym>
    <key>ru</key>
    <value>{synonym}</value>
  </synonym>
</mdclass:CommonPicture>
"""
    (pic_dir / f"{name}.mdo").write_text(xml, encoding="utf-8")


def main():
    for name, synonym, nodes, file_mode in SCHEMATICS:
        pic_dir = PICTURES_DIR / name
        pic_dir.mkdir(parents=True, exist_ok=True)
        img = render_schematic(nodes, file_mode=file_mode)
        img.save(pic_dir / "Picture.png", format="PNG")
        write_mdo(pic_dir, name, synonym)
        print(f"Generated {name} ({img.size[0]}x{img.size[1]} RGBA)")


if __name__ == "__main__":
    main()
