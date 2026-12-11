"""Mission 2: two layout schemes for the first screen, rendered as annotated mockups.

Scheme A (banner-first): verdict banner across the top, then cards, then hint.
Scheme B (action-first): the primary action and the measured result share one
row; the 'what next' action sits inside the result card.

Both schemes are drawn at the two acceptance resolutions so the comparison at
1280x720 is grounded in real pixel budgets, not words.
"""

from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "build" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)

FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def font(size):
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


GREEN = (46, 125, 50)
RED = (198, 40, 40)
AMBER = (245, 166, 35)
GREY = (120, 120, 120)
BG = (245, 245, 245)
CARD = (255, 255, 255)
INK = (30, 30, 30)


def draw_box(draw, x, y, w, h, fill, outline=None, radius=8):
    draw.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=fill,
                           outline=outline or (200, 200, 200), width=2)


def scheme_a(w, h):
    """Banner-first: status fills the top; action buttons below; cards in middle."""
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    f_title = font(22)
    f_body = font(16)
    f_small = font(13)

    # Header: buttons row (current implementation keeps ~9 buttons).
    d.rectangle([0, 0, w, 56], fill=(235, 235, 235))
    d.text((16, 18), "[Полная диагностика + индекс]  [Стоп]  [Экспорт JSON]  [Импорт JSON]  [Детали]",
           fill=INK, font=f_small)

    # Verdict banner: status + big index, occupies full width.
    draw_box(d, 16, 70, w - 32, 120, (255, 245, 208), AMBER)
    d.text((32, 86), "Средний индекс прямых проб: ×1.4 к бюджету", fill=INK, font=f_title)
    d.text((32, 118), "(геометрическое среднее семи проб; 100 = в бюджете, выше — быстрее)",
           fill=INK, font=f_small)
    d.text((32, 140), "[██████████] ×1.4 к бюджету · Прогон от 11.12.2026 14:32 · записей результата: 23",
           fill=INK, font=f_small)

    # Link cards row.
    cw = (w - 32 - 3 * 12) // 4
    for i, (name, color, text) in enumerate([
        ("Клиент", GREEN, "Прямых измерений: 3 из 5 проверок (покрытие 60%) — в бюджете"),
        ("Канал", AMBER, "Прямых измерений: 2 из 6 проверок (покрытие 33%) — внимание (мин. индекс 84% к бюджету)"),
        ("Сервер 1С", GREEN, "Прямых измерений: 4 из 6 проверок (покрытие 67%) — в бюджете"),
        ("СУБД", RED, "Прямых измерений: 2 из 7 проверок (покрытие 29%) — критично (мин. индекс 41% к бюджету)"),
    ]):
        x = 16 + i * (cw + 12)
        draw_box(d, x, 206, cw, 96, CARD)
        d.text((x + 12, 216), name, fill=INK, font=f_body)
        d.text((x + 12, 240), text[:40], fill=INK, font=f_small)
        d.text((x + 12, 258), text[40:80] if len(text) > 40 else "", fill=INK, font=f_small)
        d.rectangle([x, 206, x + 6, 302], fill=color)

    # Hint.
    d.text((16, 318), "Сигнал: Одиночная фиксация транзакции — индекс 41% к бюджету → сравните одиночную и групповую фиксацию",
           fill=INK, font=f_small)
    return img


def scheme_b(w, h):
    """Action-first: the single main action and the measured result live together;
    'what next' is an inline button inside the offending result card."""
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    f_title = font(22)
    f_body = font(16)
    f_small = font(13)

    d.rectangle([0, 0, w, 56], fill=(235, 235, 235))
    d.text((16, 18), "[Полная диагностика + индекс]  [Стоп]  [Экспорт JSON]  [Импорт JSON]  [Детали]",
           fill=INK, font=f_small)

    # Main result card occupies the whole top zone: operation, value, budget, action.
    draw_box(d, 16, 70, w - 32, 150, CARD, GREEN)
    d.rectangle([16, 70, 22, 220], fill=RED)
    d.text((36, 84), "Что измерили: БSL-адаптивная скорость · участок «Сервер 1С ↔ СУБД»", fill=INK, font=f_body)
    d.text((36, 108), "×1.4 к бюджету — геометрическое среднее семи проб; 100 = в бюджете", fill=INK, font=f_body)
    d.text((36, 134), "Где вышли за бюджет: Одиночная фиксация транзакции — 41% к бюджету (мин. из 61)", fill=INK, font=f_body)
    draw_box(d, 36, 164, 260, 36, RED)
    d.text((52, 172), "Открыть проверку и фильтр →", fill=(255, 255, 255), font=f_body)
    d.text((320, 176), "Сравнить с прошлым прогоном · Прогон от 11.12.2026 14:32", fill=INK, font=f_small)

    # Coverage chips + hint + on-demand passport.
    chips = ["Клиент: 3 из 5", "Канал: 2 из 6", "Сервер 1С: 4 из 6", "СУБД: 2 из 7"]
    x = 16
    for chip in chips:
        cw2 = d.textlength(chip, font=f_small) + 24
        draw_box(d, x, 236, cw2, 30, CARD)
        d.text((x + 12, 242), chip, fill=INK, font=f_small)
        x += cw2 + 10
    d.text((16, 282), "Сигнал: Одиночная фиксация транзакции — индекс 41% к бюджету → сравните одиночную и групповую фиксацию",
           fill=INK, font=f_small)
    return img


for w, h, tag in [(1280, 720, "1280x720"), (1440, 900, "1440x900")]:
    for name, fn in [("scheme-a", scheme_a), ("scheme-b", scheme_b)]:
        img = fn(w, h)
        path = OUT / f"mission2-{name}-{tag}.png"
        img.save(path)
        print(path)