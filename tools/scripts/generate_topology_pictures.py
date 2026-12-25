#!/usr/bin/env python3
"""Generate crisp 4x-supersampled labeled monochrome/graphite topology PNGs
for 1C:Enterprise 8.5 Taxi CommonPictures (240x64 RGBA, transparent background).

Matches docs/forms/visual-system.md (v15) palette strictly:
  - Chassis fill (confirmed): #F4F4F5
  - Chassis border (confirmed): #D4D4D8 (soft modern hairline)
  - Primary glyphs: #27272A (file mode: #52525B)
  - Role micro-labels: #52525B
  - Internal shared-role divider: #E4E4E7
  - Link hairlines & endpoint dots: #A1A1AA
  - Confirmed node status dot: #226644 (pine green from visual-system.md)
  - Unconfirmed / dashed outline & glyphs: #A1A1AA
"""

import math
import uuid
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[2]
PICTURES_DIR = ROOT / "edt/benchmark/src/CommonPictures"
NAMESPACE = uuid.UUID("9f3d2a7e-4b11-5c88-a2f4-1c8500000001")

SCALE = 4
LOGICAL_W, LOGICAL_H = 240, 64
W, H = LOGICAL_W * SCALE, LOGICAL_H * SCALE

INK = (39, 39, 42, 255)          # #27272A
INK_SOFT = (82, 82, 91, 255)     # #52525B
BORDER = (212, 212, 216, 255)    # #D4D4D8
MUTED = (161, 161, 170, 255)     # #A1A1AA
DIVIDER = (228, 228, 231, 255)   # #E4E4E7
FILL = (244, 244, 245, 255)      # #F4F4F5
STATUS_OK = (34, 102, 68, 255)   # #226644
TRANSPARENT = (0, 0, 0, 0)


def px(v: float) -> float:
    return v * SCALE


def load_label_font(size_logical: float) -> ImageFont.FreeTypeFont:
    size = int(px(size_logical))
    candidates = [
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/Windows/Fonts/segoeui.ttf",
        "/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
        p = Path(path)
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size, index=1 if path.endswith(".ttc") else 0)
            except Exception:
                try:
                    return ImageFont.truetype(str(p), size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


def draw_dashed_rounded_rect(draw: ImageDraw.ImageDraw, box, radius: float, color, width: int):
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

    dashed_line(x0 + r, y0, x1 - r, y0)
    dashed_line(x0 + r, y1, x1 - r, y1)
    dashed_line(x0, y0 + r, x0, y1 - r)
    dashed_line(x1, y0 + r, x1, y1 - r)
    draw.arc([x0, y0, x0 + 2 * r, y0 + 2 * r], 180, 270, fill=color, width=width)
    draw.arc([x1 - 2 * r, y0, x1, y0 + 2 * r], 270, 360, fill=color, width=width)
    draw.arc([x1 - 2 * r, y1 - 2 * r, x1, y1], 0, 90, fill=color, width=width)
    draw.arc([x0, y1 - 2 * r, x0 + 2 * r, y1], 90, 180, fill=color, width=width)


def draw_client_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, color):
    sw = int(px(1.5))
    draw.rounded_rectangle(
        [cx - px(8), cy - px(6.5), cx + px(8), cy + px(3.8)],
        radius=px(2),
        outline=color,
        width=sw,
    )
    draw.line([(cx, cy + px(3.8)), (cx, cy + px(7.0))], fill=color, width=sw)
    draw.line([(cx - px(4.8), cy + px(7.0)), (cx + px(4.8), cy + px(7.0))], fill=color, width=sw)


def draw_server_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, color):
    sw = int(px(1.4))
    for dy in (-px(4.2), px(4.2)):
        draw.rounded_rectangle(
            [cx - px(8), cy + dy - px(3.3), cx + px(8), cy + dy + px(3.3)],
            radius=px(1.5),
            outline=color,
            width=sw,
        )
        r = px(1.05)
        draw.ellipse([cx - px(5.2) - r, cy + dy - r, cx - px(5.2) + r, cy + dy + r], fill=color)
        draw.line([(cx + px(0.5), cy + dy), (cx + px(5.2), cy + dy)], fill=color, width=int(px(1.1)))


def draw_db_glyph(draw: ImageDraw.ImageDraw, cx: float, cy: float, color):
    sw = int(px(1.4))
    rx = px(7.0)
    ry = px(2.8)
    top_y = cy - px(5.0)
    mid_y = cy
    bot_y = cy + px(5.0)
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
    color = MUTED
    sw = int(px(1.25))
    if dashed:
        dash, gap = px(3.0), px(2.5)
        pos = x0 + px(2.2)
        while pos < x1 - px(2.2):
            end = min(pos + dash, x1 - px(2.2))
            draw.line([(pos, y), (end, y)], fill=color, width=sw)
            pos += dash + gap
    else:
        draw.line([(x0, y), (x1, y)], fill=color, width=sw)
    r = px(1.9)
    for ex in (x0, x1):
        draw.ellipse([ex - r, y - r, ex + r, y + r], fill=color)


def draw_centered_label(draw: ImageDraw.ImageDraw, cx: float, cy: float, text: str, font, color):
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    draw.text((cx - tw / 2.0, cy - th / 2.0 - bbox[1]), text, font=font, fill=color)


def render_schematic(nodes, file_mode=False):
    """nodes: list of ([(role_key, label_text), ...], confirmed_bool)."""
    img = Image.new("RGBA", (W, H), TRANSPARENT)
    draw = ImageDraw.Draw(img)
    font = load_label_font(7.6 if len(nodes) == 1 else 6.8)

    margin_x = px(4)
    top_y = px(5)
    bot_y = H - px(5)
    mid_y = (top_y + bot_y) / 2.0
    glyph_y = mid_y - px(7.5)
    label_y = bot_y - px(11.5)
    gap = px(16) if len(nodes) == 2 else px(12)
    slot_w = px(62) if len(nodes) == 1 else px(48)

    role_counts = [len(roles) for roles, _ in nodes]
    raw_total = sum(rc * slot_w + px(14) for rc in role_counts) + gap * (len(nodes) - 1)
    avail = W - 2 * margin_x
    scale_fit = min(1.0, (avail - gap * (len(nodes) - 1)) / sum(rc * slot_w + px(14) for rc in role_counts))
    total_w = sum((rc * slot_w + px(14)) * scale_fit for rc in role_counts) + gap * (len(nodes) - 1)
    cur_x = (W - total_w) / 2.0

    rects = []
    for roles, confirmed in nodes:
        bw = (len(roles) * slot_w + px(14)) * scale_fit
        x0, x1 = cur_x, cur_x + bw
        rects.append((x0, x1, confirmed))

        if confirmed:
            draw.rounded_rectangle(
                [x0, top_y, x1, bot_y],
                radius=px(8),
                fill=FILL,
                outline=BORDER,
                width=int(px(1.25)),
            )
            gc = INK_SOFT if file_mode else INK
            lc = INK_SOFT
            # Subtle pine-green status dot in top-right corner
            dr = px(2.0)
            dx_dot, dy_dot = x1 - px(7.5), top_y + px(7.5)
            draw.ellipse([dx_dot - dr, dy_dot - dr, dx_dot + dr, dy_dot + dr], fill=STATUS_OK)
        else:
            draw_dashed_rounded_rect(draw, [x0, top_y, x1, bot_y], px(8), MUTED, int(px(1.25)))
            gc = MUTED
            lc = MUTED
            # Hollow ring in top-right corner for unconfirmed host
            dr = px(2.1)
            dx_dot, dy_dot = x1 - px(7.5), top_y + px(7.5)
            draw.ellipse([dx_dot - dr, dy_dot - dr, dx_dot + dr, dy_dot + dr], outline=MUTED, width=int(px(1.1)))

        step = (x1 - x0) / len(roles)
        for r_idx, (role_key, role_label) in enumerate(roles):
            gcx = x0 + step * (r_idx + 0.5)
            GLYPHS[role_key](draw, gcx, glyph_y, gc)
            draw_centered_label(draw, gcx, label_y, role_label, font, lc)
            if r_idx > 0:
                dx = x0 + step * r_idx
                draw.line([(dx, top_y + px(10)), (dx, bot_y - px(10))], fill=DIVIDER, width=int(px(1.1)))

        cur_x = x1 + gap

    for idx in range(len(rects) - 1):
        _, x_left, conf_l = rects[idx]
        x_right, _, conf_r = rects[idx + 1]
        draw_link(draw, x_left, x_right, mid_y, dashed=not (conf_l and conf_r))

    return img.resize((LOGICAL_W, LOGICAL_H), Image.Resampling.LANCZOS)


SCHEMATICS = [
    ("БенчмаркТопологияФайловая", "Топология: файловая ИБ (1 узел)", [([("C", "КЛИЕНТ"), ("S", "СЕРВЕР"), ("D", "1CD")], True)], True),
    ("БенчмаркТопологияОдинУзел", "Топология: все роли на одном узле", [([("C", "КЛИЕНТ"), ("S", "СЕРВЕР"), ("D", "СУБД")], True)], False),
    ("БенчмаркТопологияКС_Б", "Топология: клиент и сервер вместе, СУБД отдельно", [([("C", "КЛ"), ("S", "СЕРВ")], True), ([("D", "СУБД")], True)], False),
    ("БенчмаркТопологияК_СБ", "Топология: клиент отдельно, сервер и СУБД вместе", [([("C", "КЛ")], True), ([("S", "СЕРВ"), ("D", "СУБД")], True)], False),
    ("БенчмаркТопологияКБ_С", "Топология: клиент и СУБД вместе, сервер отдельно", [([("C", "КЛ"), ("D", "СУБД")], True), ([("S", "СЕРВ")], True)], False),
    ("БенчмаркТопологияТриУзла", "Топология: три раздельных узла", [([("C", "КЛ")], True), ([("S", "СЕРВ")], True), ([("D", "СУБД")], True)], False),
    ("БенчмаркТопологияКС_БНеизв", "Топология: клиент и сервер вместе, СУБД не подтверждена", [([("C", "КЛ"), ("S", "СЕРВ")], True), ([("D", "СУБД")], False)], False),
    ("БенчмаркТопологияНеОпределена", "Топология: размещение не определено", [([("C", "КЛ")], False), ([("S", "СЕРВ")], True), ([("D", "СУБД")], False)], False),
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
