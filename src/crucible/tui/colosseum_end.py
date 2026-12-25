"""The colosseum's victory lap: the winner's plate fills the cabinet and the finalists shrink beneath it."""

from __future__ import annotations

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, STRIKE, Canvas, faded
from .lettering import BIG, SMALL, banner_width, draw_banner, name_plate
from .state import ease
from .text import cells, fit, wrap
from .theme import THEMES, View
from .widgets import (
    centre,
    draw_directives,
    draw_draft,
    draw_places,
    draw_votes,
    flags,
    right,
    why,
)

T = THEMES[ArenaMode.COLOSSEUM]
SUN, PINK, BONE = T.accent, 0xFF2E88, T.text
PIT = 0x0B0520
MARGIN = 2  # leaves a width that six even lanes fill at both 100 and 160 columns
PARTY = 2.6  # seconds of confetti


def lanes(v: View) -> int:
    """One per idea: six for a full table, four for a duel."""
    return max(4, min(6, 2 * len(v.s.agents)))


def draw_pit(c: Canvas, y: int, rows: int, left: int, lane: int, v: View) -> None:
    """The fallen lie where they fell, with the reason."""
    c.fill(0, y, c.w, rows, PIT)
    for x in range(c.w):  # a ragged edge
        if (x * 7 + x // 3) % 5 < 3:
            c.px(x, y * 2, T.bg)
    for concept in v.s.graveyard():
        if not concept.fallen(v.now):
            continue
        seat = "αβγδεζ".index(concept.slot)
        after = ("αβγδεζ".index(k.slot) for k in v.s.graveyard() if k.fallen(v.now))
        x, w = left + seat * lane + 1, (min((i for i in after if i > seat), default=lanes(v)) - seat) * lane - 2
        c.text(x, y + 1, fit(f"{concept.slot} {concept.codename}", w), T.dim, attr=STRIKE)
        for k, line in enumerate(wrap(concept.reason, w, rows - 2)):
            c.text(x, y + 2 + k, line, faded(T.dim, PIT, 0.35))


def draw_glory(c: Canvas, v: View, age: float) -> None:
    """`age` counts from the moment the winner's line reaches the top of the tree."""
    roomy = c.w >= 130 and c.h >= 36
    m = MARGIN
    champion = v.s.concepts[v.s.champion]
    y = _header(c, m, v, roomy)
    bottom = _plate(c, y, champion.codename, age, roomy)
    if age < PARTY:
        _confetti(c, age, bottom * 2 + 4)
        _plate(c, y, champion.codename, age, roomy)  # the paper falls behind it
    row = _finalists(c, m, bottom, v, roomy)
    pit = c.h - (6 if roomy else 4)
    lane = (c.w - 2 * m + 1) // lanes(v)
    draw_pit(c, pit, 4 if roomy else 3, (c.w + 1 - lanes(v) * lane) // 2, lane, v)
    side = 50 if roomy else 34
    foot = pit - 1
    last = row
    for k, line in enumerate(wrap(why(v), side, max(1, foot - row - (4 if roomy else 5)))):
        c.text(m, row + k, line, BONE)
        last = row + k + 1
    draw_votes(c, m, last + 1, side, v, T)
    x = m + side + (6 if roomy else 3)
    w = c.w - m - x
    if v.s.writing:
        draw_draft(c, x, row, w, foot - row, v, T, SUN)
    else:
        lines = wrap(champion.one_liner, w, 4)
        for k, line in enumerate(lines):
            c.text(x, row + k, line, BONE, attr=BOLD)
        for k, line in enumerate(wrap(champion.amendment, w, max(0, foot - row - len(lines) - 1))):
            c.text(x, row + len(lines) + 1 + k, line, SUN)
    draw_directives(c, m, c.h - 1, c.w - 2 * m, v, T)


def _header(c: Canvas, m: int, v: View, roomy: bool) -> int:
    """One quiet line: the letters belong to the winner now."""
    y = 1 if roomy else 0
    x = c.text(m, y, f"Round {v.s.round_index}  {v.s.round_title}", SUN, attr=BOLD) + 3
    x = c.text(x, y, flags(v), PINK, attr=BOLD) + 3
    end = right(c, c.w - m, y, v.clock, BONE, attr=BOLD)
    c.text(x, y, fit(v.s.topic, end - x - 2), T.dim)
    return y + 2


def _plate(c: Canvas, y: int, name: str, age: float, roomy: bool) -> int:
    """The name on a sun-yellow plate that grows out of the top seat. Returns the row under it."""
    plate = name_plate(name, c.w - (24 if roomy else 14), 12 if roomy else 5, ((BIG, 2), (BIG, 1), (SMALL, 1)))
    if plate:
        font, scale, lines = plate
        step = (font.height + 1) * scale
        width = max(banner_width(line, font, scale) for line in lines) + 8 * scale
        height = len(lines) * step - scale + 2 * scale + 2
    else:
        lines = wrap(name, c.w - 20, 2)
        width, height = max(map(cells, lines)) + 8, len(lines) * 2 + 4
    grown = ease(age / 0.5)
    w, h = max(8, round(width * grown)), max(2, round(height * grown))
    x, top = (c.w - w) // 2, y * 2 + (height - h) // 2
    for j in range(h):
        for i in range(w):
            c.px(x + i, top + j, 0xFFFFFF if age < 0.6 and (i + j) % 7 == int(age * 40) % 7 else SUN)
    if grown >= 1:
        for k, line in enumerate(lines):
            if plate:
                at = (c.w - banner_width(line, font, scale)) // 2
                draw_banner(c, at, y * 2 + 1 + scale + k * step, line, T.bg, font, scale)
            else:
                centre(c, 0, c.w, y + 1 + k, line, T.bg, SUN, BOLD)
    return y + (height + 1) // 2


def _finalists(c: Canvas, m: int, y: int, v: View, roomy: bool) -> int:
    """The final three on two rows, the winner's line still lit. Returns the first free row."""
    three = [k for k in v.s.visible(v.now) if k.alive][:3]
    w = (c.w - 2 * m) // max(1, len(three))
    trunk = y * 2 + (3 if roomy else 1)
    centres = [m + j * w + w // 2 for j in range(len(three))]
    for x in range(centres[0] - 1, centres[-1] + 1):
        c.px(x, trunk, T.line)
        c.px(x, trunk + 1, T.line)
    for concept, x in zip(three, centres, strict=True):
        won = concept.slot == v.s.champion
        color = SUN if won else T.line
        if won:
            for px in range(min(x, c.w // 2) - 1, max(x, c.w // 2)):
                c.px(px, trunk, SUN)
                c.px(px, trunk + 1, SUN)
            for py in range(y * 2, trunk):
                c.px(c.w // 2 - 1, py, SUN)
                c.px(c.w // 2, py, SUN)
        for dx in (-1, 0):
            for py in range(trunk + 2, trunk + (5 if roomy else 3)):
                c.px(x + dx, py, color)
        row = (trunk + (6 if roomy else 3)) // 2
        name = fit(f"{concept.slot} {concept.codename}", w - 8)
        score = f"  {round(concept.level(v.now))}"
        left = x - cells(name + score) // 2
        end = c.text(left, row, name, SUN if won else T.dim, attr=BOLD if won else 0)
        c.text(end, row, score, BONE if won else T.dim)
        draw_places(c, x - 11, row + 1, concept.slot, v, T)
    return (trunk + (6 if roomy else 3)) // 2 + 3


def _confetti(c: Canvas, age: float, floor: int) -> None:
    """Bright paper from the rafters: it falls, lands and is gone; it never fades to mud or covers a word."""
    for i in range(90):
        start = (i * 37 % 100) / 100 * 1.1
        fallen = max(0.0, age - start)
        y = int(-2 + 26 * fallen + 5 * fallen * fallen)
        x = (i * 61) % c.w + round(2 * ((i * 7 % 5) - 2) * fallen)
        if fallen and y < floor:
            c.spark(x, y, (PINK, BONE, 0x6FE3FF)[i % 3] if i % 4 else PINK)
