"""The war room after the vote: the champion is cast in white-hot metal, then its blueprint is drawn out of it."""

from __future__ import annotations

from math import sin

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, Canvas, mix
from .lettering import BIG, SMALL, banner_width, draw_banner, name_plate
from .melt import draw_melt
from .state import ease
from .text import cells, fit, wrap
from .theme import THEMES, View
from .widgets import draw_draft, draw_votes, why

T = THEMES[ArenaMode.WARROOM]
ON_SHOW = 7.0  # seconds the champion stands among the cards before the page takes over
WHITE_HOT, METAL, STAMPED = 0xFFFFFF, 0xF3E9DA, 0x1B1712


def casting(v: View) -> float:
    """0 while the table is set .. 1 once the pool has moved aside and the blueprint has the room."""
    if not v.s.writing or not v.s.crowned_by(v.now):
        return 0.0
    return ease((v.now - max(v.s.crowned.at + ON_SHOW, v.s.round_at)) / 0.9)


def draw_ingot(c: Canvas, pool: tuple[int, int, int, int], name: str) -> None:
    """The champion's name stamped into a bar of metal in the middle of the pool, clear of both edges."""
    x, y, w, h = pool
    room = w - (8 if w > 50 else 4)
    plate = name_plate(name, room - 4, max(3, h // 2), ((BIG, 1), (SMALL, 1)))
    if not plate:
        lines = wrap(name, room - 4, 2)
        if not lines:
            return
        width, left = max(map(cells, lines)) + 4, 0
        left, top = x + (w - width) // 2, y + (h - len(lines)) // 2
        _bar(c, left, top * 2 - 2, width, len(lines) * 2 + 4)
        for k, line in enumerate(lines):
            c.text(left + (width - cells(line)) // 2, top + k, line, STAMPED, METAL, BOLD)
        return
    font, _, lines = plate
    step = font.height + 2
    width = max(banner_width(line, font) for line in lines) + (6 if w > 50 else 4)
    left, top = x + (w - width) // 2, y * 2 + h - (len(lines) * step) // 2
    _bar(c, left, top - 3, width, len(lines) * step + 4)
    for k, line in enumerate(lines):
        draw_banner(c, x + (w - banner_width(line, font)) // 2, top + k * step, line, STAMPED, font)


def _bar(c: Canvas, x: int, y: int, w: int, h: int) -> None:
    """In pixels: lit along the top, dull along the foot."""
    for j in range(h):
        shade = WHITE_HOT if j == 0 else 0x9C948A if j == h - 1 else METAL
        for i in range(w):
            c.px(x + i, y + j, shade)


def draw_casting(c: Canvas, m: int, y: int, v: View, roomy: bool, start: tuple[int, int, int, int]) -> None:
    """Pool and verdict on the left, and the blueprint growing on the right for as long as it takes."""
    moved = casting(v)
    side = 54 if roomy else 34
    foot = c.h - 3
    end = (m, y, side, 17 if roomy else 9)
    pool = tuple(round(a + (b - a) * moved) for a, b in zip(start, end, strict=True))
    burners = [(T.agents[a], 0.9) for a in v.s.agents]
    draw_melt(c, *pool, v.now, T.bg, burners, metal=1.0)
    name = v.s.concepts[v.s.champion].codename
    draw_ingot(c, pool, name)
    if moved < 1:
        return
    row = y + end[3] + 1
    c.text(m, row, fit(f"{v.s.champion} {name} wins", side), T.accent, attr=BOLD)
    votes = 4 if roomy else 5
    for line in wrap(why(v), side, max(1, foot - row - votes)):
        row += 1
        c.text(m, row, line, T.text)
    draw_votes(c, m, row + 2, side, v, T)
    x = m + side + (6 if roomy else 3)
    for py in range(y * 2, foot * 2):  # the metal's own edge divides the page from the pool
        glow = 0.35 + 0.3 * sin(py * 0.3 - v.now * 2.2)
        c.px(x - (3 if roomy else 2), py, mix(T.bg, METAL, glow))
    draw_draft(c, x, y, c.w - m - x, foot - y, v, T, T.accent)
