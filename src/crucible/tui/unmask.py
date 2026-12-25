"""The unmask, drawn: the name is made in the manner of the room, then its author, then the attack that shaped it.

Three beats, all pure functions of `age` (seconds since the show began): who won and who could it be; the
author; the critic whose attack forced a change, and the change.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import sin

from crucible.contracts import AgentId, AgentVisualState, ArenaMode

from .arena_canvas import BOLD, Canvas, contrast, mix
from .icons import draw_emblem
from .lettering import BIG, SMALL, Font, banner_width, draw_banner, name_plate
from .melt import draw_melt
from .state import TYPING, Change, Hit, ease
from .studio_end import LETTER, write_name
from .text import cells, fit, wrap
from .theme import NAMES, THEMES, Theme
from .tribunal_end import draw_verdict
from .warroom_end import METAL
from .widgets import centre

AUTHOR = 4.4  # when the author is named
FIX = 8.4  # when the attack that forced the fix is shown
CHANGE = 2.4  # seconds later, what it changed
GREY = 0x7C7C7C


@dataclass
class Story:
    name: str
    author: AgentId
    agents: list[AgentId]
    fix: tuple[Hit, Change | None] | None

    @property
    def length(self) -> float:
        """Seconds until the page opens by itself."""
        return FIX + 9 if self.fix else FIX


@dataclass
class Plate:
    """The champion's name in pixels: where every line of it stands."""

    font: Font
    scale: int
    lines: list[tuple[str, int, int]]  # text, column, pixel row
    top: int  # pixel rows
    bottom: int

    @classmethod
    def lay(cls, name: str, w: int, y: int, rows: int, left: int | None, sizes) -> Plate | None:
        found = name_plate(name, w - 6 - (left or 0), rows, sizes)
        if not found:
            return None
        font, scale, texts = found
        step = font.height * scale + 2
        lines = []
        for k, text in enumerate(texts):
            x = (w - banner_width(text, font, scale)) // 2 if left is None else left
            lines.append((text, x, y * 2 + k * step))
        return cls(font, scale, lines, y * 2, y * 2 + len(texts) * step - 2)

    @property
    def span(self) -> tuple[int, int]:
        """First and last column of the widest line."""
        ends = [(x, x + banner_width(text, self.font, self.scale)) for text, x, _ in self.lines]
        return min(a for a, _ in ends), max(b for _, b in ends)


def draw_unmask(c: Canvas, mode: ArenaMode, story: Story, age: float, now: float) -> None:
    t = THEMES[mode]
    c.clear(t.bg)
    roomy = c.w >= 130 and c.h >= 36
    if age < AUTHOR:
        _who(c, mode, t, story, age, now, roomy)
    elif age < FIX or not story.fix:
        _author(c, mode, t, story, age - AUTHOR, roomy)
    else:
        _fix(c, t, story, age - FIX, roomy, _left(c, mode))


def _left(c: Canvas, mode: ArenaMode) -> int | None:
    """Studio keeps its margin; every other room stands around its axis."""
    return None if mode is not ArenaMode.STUDIO else 30 if c.w >= 130 else 21


# --- beat one: the name --------------------------------------------------------------------------


def _who(c: Canvas, mode: ArenaMode, t: Theme, story: Story, age: float, now: float, roomy: bool) -> None:
    plate, y, row = _stand(c, mode, story, roomy)
    left = _left(c, mode)
    if plate is None:
        for k, line in enumerate(wrap(story.name, c.w - 8, 2)):
            centre(c, 0, c.w, y + k, line, mix(t.line, t.accent, ease(age / 1.5)), attr=BOLD)
    else:
        MAKE[mode](c, t, plate, age, now, story)
    seats = _seats(c, story, left, roomy)
    if age > 1.2:
        shown = ease((age - 1.2) / 0.5)
        for agent, x in seats.items():
            _emblem(c, x, row, agent, t, mix(t.bg, _neutral(t), shown))
        x = left if left is not None else (c.w - 13) // 2
        c.text(x, row + 6, "Who wrote it?", mix(t.bg, t.text, shown), attr=BOLD)


def _stand(c: Canvas, mode: ArenaMode, story: Story, roomy: bool) -> tuple[Plate | None, int, int]:
    """(the name's plate, its first row, the row of the emblems)"""
    y = (9 if roomy else 5) if mode is ArenaMode.STUDIO else (13 if roomy else 8)
    plate = Plate.lay(story.name, c.w, y, 16 if roomy else 9, _left(c, mode), ((BIG, 2), (BIG, 1), (SMALL, 1)))
    bottom = (plate.bottom + 1) // 2 if plate else y + 2
    return plate, y, min(bottom + (4 if roomy else 3), c.h - 8)


def _neutral(t: Theme) -> int:
    return GREY if contrast(GREY, t.bg) >= 3 else t.dim


def _seats(c: Canvas, story: Story, left: int | None, roomy: bool) -> dict[AgentId, int]:
    step = 22 if roomy else 18
    width = step * (len(story.agents) - 1) + 9
    first = left if left is not None else (c.w - width) // 2
    return {agent: first + i * step for i, agent in enumerate(story.agents)}


def _emblem(c: Canvas, x: int, y: int, agent: AgentId, t: Theme, color: int, scale: int = 1) -> None:
    """An emblem in one flat colour, at any whole scale."""
    tile = Canvas(9, 5)
    tile.clear(0)
    draw_emblem(tile, 0, 0, agent, AgentVisualState.DONE, t, 0.0)
    for py in range(10):
        for px in range(9):
            k = (py >> 1) * 9 + px
            if tile.ch[k] == "▀" and (tile.bg[k] if py & 1 else tile.fg[k]):
                for i in range(scale * scale):
                    c.px(x + px * scale + i % scale, y * 2 + py * scale + i // scale, color)


def _pour(c: Canvas, t: Theme, plate: Plate, age: float, now: float, story: Story) -> None:
    """War room: metal tips out of the melt, runs along the head of the mould both ways and fills each letter."""
    cx, (a, b) = c.w // 2, plate.span
    pool = Canvas(min(76, c.w - 10), 12)
    pool.clear(t.bg)
    draw_melt(pool, 0, 0, pool.w, pool.h, now, t.bg, [(t.agents[k], 1.0) for k in story.agents], metal=1.0, flare=0.4)
    for row in range(5):  # only its lower lip shows, over the top edge of the room
        c.paste(pool, 7 + row, 0, pool.w, (c.w - pool.w) // 2, row)
    runner = plate.top - 3
    fell = 10 + max(0.0, age - 0.3) * 60  # pixels
    done = 0.5 + (b - a) / 2 / SPREAD + 1.1
    if age < done:
        for y in range(9, int(min(fell, runner))):
            sway = round(0.7 * sin(y * 0.35 - age * 13))
            for dx, shade in ((-1, 0xC9BBA6), (0, 0xFFFFFF), (1, METAL)):
                c.px(cx + dx + sway, y, shade)
    reach = max(0.0, (age - 0.5) * SPREAD)
    gone = ease((age - done) / 0.6)  # the runner drains last
    for x in range(int(max(a - 1, cx - reach)), int(min(b + 1, cx + reach))):
        edge = min(1.0, abs(abs(x - cx) - reach) / 5)
        heat = mix(0xFFFFFF, METAL, edge)
        c.px(x, runner, mix(heat, t.bg, gone))
        c.px(x, runner + 1, mix(mix(heat, 0x8A7F72, 0.4), t.bg, gone))
    for n, (text, x, y) in enumerate(plate.lines):
        height = plate.font.height * plate.scale

        def shade(px: int, py: int, x: int = x, n: int = n, height: int = height) -> int:
            letter = px // (6 * plate.scale) * 6 * plate.scale + 3 * plate.scale  # fills as one mould
            since = age - 0.5 - abs(x + letter - cx) / SPREAD - n * 0.45
            level = ease(since / 0.9)
            depth = py - (height + 1.5) * (1 - level) + 0.6 * sin(px * 0.5 + age * 9) * (level < 1)
            if depth < 0:  # an empty mould, lit by what runs down its sides
                return mix(t.line, 0xFFFFFF, 0.55) if 0 < since < 0.7 and (px + int(age * 30)) % 5 == 0 else t.line
            return mix(mix(0xFFFFFF, METAL, depth / 5), METAL, ease((since - 0.9) / 0.8))

        draw_banner(c, x, y, text, shade, plate.font, plate.scale)
    for x in range(a, b):  # droplets between runner and letters while it runs
        if abs(x - cx) < reach and gone < 0.3 and (x * 7 + int(age * 24)) % 11 == 0:
            c.px(x, plate.top - 1, METAL)


SPREAD = 34.0  # columns per second the runner covers, each way


def _rise(c: Canvas, t: Theme, plate: Plate, age: float, now: float, story: Story) -> None:
    """Tribunal: the plinth opens from its axis and the name stands up out of it."""
    cx, (a, b) = c.w // 2, plate.span
    half = int(ease(age / 0.7) * ((b - a) // 2 + 6))
    floor = plate.bottom + 3
    for i in range(half):
        for x in (cx - 1 - i, cx + i):
            c.px(x, floor, t.accent)
            if i < half - 2:
                c.px(x, floor + 1, mix(t.accent, t.bg, 0.55))
    sunk = round((1 - ease((age - 0.6) / 1.4)) * (floor - plate.top))
    for text, x, y in plate.lines:

        def shade(_px: int, py: int, y: int = y) -> int | None:
            return t.accent if y + sunk + py < floor - 1 else None

        draw_banner(c, x, y + sunk, text, shade, plate.font, plate.scale)


def _light(c: Canvas, t: Theme, plate: Plate, age: float, now: float, story: Story) -> None:
    """Colosseum: the lit bracket line climbs into the name and the letters switch on outwards."""
    cx, (a, b) = c.w // 2, plate.span
    rail, floor = plate.bottom + 3, c.h * 2
    head, tail = (floor - (floor - rail) * ease((age - lag) / 0.8) for lag in (0, 0.5))
    for y in range(int(head), int(tail)):  # it runs up and is gone, like the attacks did
        for dx in (-1, 0):
            c.px(cx + dx, y, t.accent)
    reach = max(0.0, age - 0.8) * 60
    for x in range(int(max(a - 3, cx - reach)), int(min(b + 3, cx + reach))):
        c.px(x, rail, t.accent)
        c.px(x, rail + 1, t.accent)
    for text, x, y in plate.lines:

        def shade(px: int, _py: int, x: int = x) -> int:
            lit = age - 0.9 - abs(x + px - cx) / 60
            if lit < 0:
                return t.line
            return 0xFFFFFF if lit < 0.1 or 0.18 < lit < 0.24 else t.accent

        draw_banner(c, x, y, text, shade, plate.font, plate.scale)


def _ink(c: Canvas, t: Theme, plate: Plate, age: float, now: float, story: Story) -> None:
    """Studio: the name is written letter by letter, then underlined in red pencil."""
    left, start = int(age / LETTER), 0.0
    for text, x, y in plate.lines:
        if left > 0:
            draw_banner(c, x, y, text[:left], t.text, plate.font, plate.scale)
        left -= len(text)
        start += len(text) * LETTER
    a, b = plate.span
    drawn = ease((age - start - 0.2) / 0.7)
    for x in range(a, int(a + (b - a) * drawn)):
        y = plate.bottom + 2 + round(0.7 * sin(x * 0.13) + 0.4 * sin(x * 0.31))
        c.px(x, y, t.damage)
        c.px(x, y + 1, mix(t.damage, t.bg, 0.45))


MAKE = {
    ArenaMode.WARROOM: _pour,
    ArenaMode.TRIBUNAL: _rise,
    ArenaMode.COLOSSEUM: _light,
    ArenaMode.STUDIO: _ink,
}


# --- beat two: the author ------------------------------------------------------------------------


def _author(c: Canvas, mode: ArenaMode, t: Theme, story: Story, age: float, roomy: bool) -> None:
    color, name = t.agents[story.author][0], NAMES[story.author].upper()
    if mode is ArenaMode.TRIBUNAL:
        draw_verdict(c, name, min(age, 3.0), ground=color, head=f"{story.name} was written by")
        return
    if mode is ArenaMode.STUDIO:
        _signed(c, t, story, age, roomy)
        return
    _small_name(c, t, story, roomy, None)
    out = ease(age / 0.6)  # two go dark while one lights up
    grow = ease((age - 0.5) / 0.6)
    seats = _seats(c, story, None, roomy)
    y_from, y_to = _stand(c, mode, story, roomy)[2], (7 if roomy else 5)
    for agent, x in seats.items():
        if agent is not story.author and out < 1:
            _emblem(c, x, y_from, agent, t, mix(_neutral(t), t.bg, out))
    scale = 1 if grow < 0.5 else 2
    centre_x = seats[story.author] + 4.5 + (c.w / 2 - seats[story.author] - 4.5) * grow
    y = y_from + (y_to - y_from) * grow
    _emblem(c, round(centre_x - 4.5 * scale), round(y), story.author, t, mix(_neutral(t), color, out), scale)
    if age < 0.9:
        return
    size = 3 if roomy else 2
    width = banner_width(name, BIG, size)
    x, top = (c.w - width) // 2, y_to + 9 + (3 if roomy else 1)
    shown = ease((age - 0.9) / 0.5) * (width / 2 + 2)
    pop = max(0.0, 1 - (age - 1.4) / 0.5)

    def shade(px: int, _py: int) -> int | None:
        return mix(color, 0xFFFFFF, pop * 0.7) if abs(px - width / 2) <= shown else None

    draw_banner(c, x, top * 2, name, shade, BIG, size)
    if age > 1.3:
        below = top + (BIG.height * size + 1) // 2 + (2 if roomy else 1)
        if roomy:
            draw_banner(c, (c.w - banner_width("WROTE IT", SMALL)) // 2, below * 2, "WROTE IT", t.text, SMALL)
        else:
            centre(c, 0, c.w, below, "wrote it", t.text, attr=BOLD)


def _small_name(c: Canvas, t: Theme, story: Story, roomy: bool, left: int | None) -> int:
    """The champion's name, stepped back to make room. Returns the row under it."""
    y = 2 if roomy else 1
    width = banner_width(story.name, SMALL)
    if width and width <= c.w - 8 - (left or 0):
        draw_banner(c, left if left is not None else (c.w - width) // 2, y * 2, story.name, t.accent, SMALL)
        return y + 3
    line = fit(story.name, c.w - 8 - (left or 0))
    c.text(left if left is not None else (c.w - cells(line)) // 2, y, line, t.accent, attr=BOLD)
    return y + 1


def _signed(c: Canvas, t: Theme, story: Story, age: float, roomy: bool) -> None:
    """Studio: two names crossed out in red pencil, the third written large in its own ink."""
    left = _left(c, ArenaMode.STUDIO)
    row = _small_name(c, t, story, roomy, left) + (3 if roomy else 2)
    x = left
    for agent in story.agents:
        ours = agent is story.author
        name = NAMES[agent]
        c.text(x, row, name, t.agents[agent][0] if ours else t.dim, attr=BOLD if ours else 0)
        if not ours:
            for i in range(int(ease((age - 0.2) / 0.5) * (len(name) + 2))):
                c.text(x - 1 + i, row, name[i - 1] if 0 < i <= len(name) else "─", t.damage, attr=8)
        x += len(name) + 5
    top = row + (3 if roomy else 2)
    color = t.agents[story.author][0]
    plate = Plate.lay(NAMES[story.author], c.w, top, 11, left, ((BIG, 2), (BIG, 1)))
    if age > 0.8:
        letters = int((age - 0.8) / LETTER)
        text, px, py = plate.lines[0]
        draw_banner(c, px, py, text[:letters], color, plate.font, plate.scale)
        if letters > len(text):
            c.text(left, plate.bottom // 2 + 2, "wrote it", t.text, attr=BOLD)


# --- beat three: the fix -------------------------------------------------------------------------


def _fix(c: Canvas, t: Theme, story: Story, age: float, roomy: bool, left: int | None) -> None:
    hit, change = story.fix
    w = min(84, c.w - 8 - (left or 0))
    x = left if left is not None else (c.w - w) // 2
    row = _small_name(c, t, story, roomy, x) + (3 if roomy else 1)
    critic = NAMES[hit.agent] if hit.agent else "A rival"
    color = t.agents[hit.agent][0] if hit.agent else t.text
    if left is not None:
        write_name(c, x, row, w, 5, critic, age * 1.5, color)
    else:
        shown = ease(age / 0.4) * banner_width(critic, BIG)
        draw_banner(c, x, row * 2, critic, lambda px, _py: color if px < shown else None, BIG)
    row += 5
    c.text(x, row, "forced the fix, by attacking it as ", t.text)
    c.text(x + 35, row, f" {hit.tag.upper()} ", 0xFFFFFF, t.stamp, BOLD)
    row = _typed(c, x, row + 2, w, 5 if roomy else 4, hit.argument, t.text, age - 0.4) + 1
    if change is None or age < CHANGE:
        return
    c.text(x, row, "Its author disputed that:" if change.rejected else "So it changed:", t.accent, attr=BOLD)
    _typed(c, x, row + 1, w, max(1, c.h - row - 2), change.text, t.text, age - CHANGE)


def _typed(c: Canvas, x: int, y: int, w: int, rows: int, text: str, color: int, age: float) -> int:
    left = max(0, int(age * TYPING))
    lines = wrap(text, w, rows)
    for k, line in enumerate(lines):
        c.text(x, y + k, line[: max(0, left)], color)
        left -= len(line) + 1
    return y + len(lines)
