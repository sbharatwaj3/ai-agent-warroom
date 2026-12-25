"""The court's last word: the winner's name slammed across the whole room, larger than any ruling before it."""

from __future__ import annotations

from math import sin

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, Canvas, mix
from .lettering import BIG, SMALL, banner_width, draw_banner, name_plate
from .state import ease
from .text import wrap
from .theme import THEMES
from .widgets import centre

GOLD = THEMES[ArenaMode.TRIBUNAL].accent
HOLD, OPEN = 3.4, 0.5  # seconds the verdict covers the court, and takes to open


def lay_band(c: Canvas, band: Canvas, top: int, opened: int) -> None:
    """Lay a full-width band over the court; `opened` cells either side of the axis are already clear."""
    for row in range(band.h):
        if 0 <= top + row < c.h:
            for lo, hi in ((0, c.w // 2 - opened), (c.w // 2 + opened, c.w)) if opened else ((0, c.w),):
                c.paste(band, row, lo, hi, lo, top + row)


def draw_verdict(c: Canvas, name: str, age: float, ground: int = GOLD, head: str = "the court finds for") -> None:
    """`name` in black on a band of `ground` that fills most of the room."""
    if age >= HOLD + OPEN:
        return
    rows = min(c.h - 4, 28)  # stops short of the docket, which stays whole
    slam = max(0.0, 1 - age / 0.2)
    shake = round(4 * sin(age * 65) * max(0.0, 1 - age / 0.5))
    band = Canvas(c.w, min(c.h, rows + 2 * int(slam * 6)))
    band.clear(mix(ground, 0xFFFFFF, slam * 0.7))
    plate = name_plate(name, c.w - 6, rows - 5, ((BIG, 3), (BIG, 2), (BIG, 1), (SMALL, 1)))
    if plate:
        font, scale, lines = plate
        step = (font.height + 2) * scale
        top = band.h - (len(lines) * step - 2 * scale) // 2 + 1
        for k, line in enumerate(lines):
            x = (c.w - banner_width(line, font, scale)) // 2 + shake
            draw_banner(band, x, top + k * step, line, 0x000000, font, scale)
        head_row = top // 2 - 2
    else:
        lines = wrap(name, c.w - 8, 3)
        for k, line in enumerate(lines):
            centre(band, 0, c.w, (band.h - len(lines)) // 2 + k, line, 0x000000, attr=BOLD)
        head_row = (band.h - len(lines)) // 2 - 2
    if head_row >= 0:
        centre(band, 0, c.w, head_row, head, 0x000000, attr=BOLD)
    lay_band(c, band, (c.h - band.h) // 2, int(ease((age - HOLD) / OPEN) * c.w / 2))
