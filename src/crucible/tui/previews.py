"""Small live tiles that show what each mode feels like, and the wordmark. Used by the brief builder."""

from __future__ import annotations

from math import sin

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, STRIKE, UNDER, Canvas, mix
from .lettering import BIG, banner_width, draw_banner
from .melt import draw_melt
from .stage_tribunal import draw_scale
from .text import fit
from .theme import THEMES, C, G, P

CHARACTER = {  # what changes in the rules, from contracts.MODE_RULES
    ArenaMode.WARROOM: "The all-rounder. Originality and usefulness count the same.",
    ArenaMode.TRIBUNAL: "A court. Attacks are checked by a judge. Best for things that must really work.",
    ArenaMode.COLOSSEUM: "A fight. Hits are 40% harder. Best when you want something original.",
    ArenaMode.STUDIO: "A quiet page to read. Best for small, focused ideas.",
}


def _burners(mode: ArenaMode, energy: float = 1.0):
    return [(THEMES[mode].agents[a], energy) for a in (C, G, P)]


def _warroom(c: Canvas, now: float) -> None:
    t = THEMES[ArenaMode.WARROOM]
    w = c.w // 4
    draw_melt(c, w + 1, 0, c.w - 2 * w - 2, c.h, now, t.bg, _burners(ArenaMode.WARROOM))
    for i in range(3):
        y = i * c.h // 3
        for x in (1, c.w - w + 1):
            c.fill(x, y, w - 2, max(1, c.h // 3 - 1), t.raised)
            left = 0.5 + 0.4 * sin(i * 2.2 + x)
            for k in range(w - 2):
                c.px(x + k, y * 2, t.accent if k < left * (w - 2) else t.line)


def _tribunal(c: Canvas, now: float) -> None:
    draw_scale(c, 0, max(6, c.h - 1), sin(now * 0.9), [20], 60, now)


def _colosseum(c: Canvas, now: float) -> None:
    t = THEMES[ArenaMode.COLOSSEUM]
    floor, lane = c.h * 2 - 3, max(3, (c.w - 2) // 6)
    trunk = floor // 2
    for i in range(6):
        x = 1 + i * lane
        for y in range(trunk, floor - 1):
            c.px(x + lane // 2 - 1, y, t.line)
        level = 0.55 + 0.45 * sin(now * 1.3 + i * 1.9)
        for k in range(lane - 1):
            color = t.accent if k < level * (lane - 1) else t.line
            c.px(x + k, floor, color)
            c.px(x + k, floor + 1, color)
    for x in range(lane // 2, lane * 5 + lane // 2 + 1):
        c.px(x, trunk, t.accent if x > c.w // 2 and x < lane * 4 + lane // 2 else t.line)
    for y in range(3, trunk):
        c.px(c.w // 2, y, t.accent)
    for x in range(c.w // 2 - 3, c.w // 2 + 4):
        for y in (1, 2):
            c.px(x, y, 0xFF2E88)


def _studio(c: Canvas, now: float) -> None:
    t = THEMES[ArenaMode.STUDIO]
    y = max(0, (c.h - 4) // 2)
    c.text(2, y, "╱╱", t.damage, attr=BOLD)
    c.text(5, y, "Tidewrack", t.text, attr=BOLD)
    c.text(5, y + 1, fit("One queue, by noon", c.w - 6), t.text)
    typed = int(now * 7 % 40)
    c.text(5, y + 2, "‸ zero by noon"[:typed], t.damage, attr=UNDER)
    c.text(5, y + 3, fit("Standup Skipper", c.w - 6), t.damage, attr=STRIKE)


PREVIEWS = {
    ArenaMode.WARROOM: _warroom,
    ArenaMode.TRIBUNAL: _tribunal,
    ArenaMode.COLOSSEUM: _colosseum,
    ArenaMode.STUDIO: _studio,
}


def draw_preview(c: Canvas, x: int, y: int, w: int, h: int, mode: ArenaMode, now: float, veil: float) -> None:
    """One tile in its own mode's colours; `veil` 0..1 fades it into the page when it is not chosen."""
    tile = Canvas(w, h)
    tile.clear(THEMES[mode].bg)
    PREVIEWS[mode](tile, now)
    page = c.bg[y * c.w + x]
    if veil:
        tile.fg = [mix(k, page, veil) for k in tile.fg]
        tile.bg = [mix(k, page, veil) for k in tile.bg]
    for row in range(h):
        c.paste(tile, row, 0, w, x, y + row)


def draw_wordmark(c: Canvas, x: int, y: int, mode: ArenaMode, now: float) -> int:
    """The name of the program with the melt showing through its letters. Returns its width."""
    width = banner_width("CRUCIBLE", BIG)
    pool = Canvas(width + 12, 6)
    pool.clear(THEMES[mode].bg)
    draw_melt(pool, 0, 0, pool.w, pool.h, now, THEMES[mode].text, _burners(mode, 1.1))

    def through(px: int, py: int) -> int:
        i = ((py + 2) >> 1) * pool.w + px + 6
        return pool.bg[i] if (py + 2) & 1 else pool.fg[i]

    draw_banner(c, x, y * 2, "CRUCIBLE", through, BIG)
    return width
