"""The three emblems, copied cell for cell from the start screens of the real CLIs: Claude Code's mascot,
Antigravity's arch and Codex's prompt. Each moves in its own way, so they read apart at a glance: the mascot
looks around, light runs along the arch, the cursor blinks.
"""

from __future__ import annotations

from math import sin

from crucible.contracts import AgentId, AgentVisualState

from .arena_canvas import Canvas, legible, mix
from .theme import C, G, Theme

WIDTH = {True: 12, False: 7}  # cells, by `big`; five rows and three rows high
QUADRANTS = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"  # index = upper left 1, upper right 2, lower left 4, lower right 8

# Claude Code draws in quarter cells, so these stay characters.
_MASCOT = {
    True: ((" ▐▛███▜▌ ", "▝▜█████▛▘", "  ▘▘ ▝▝  "), (" ▐▛███▛█ ", "▝▜██████▀", " ▝▝   ▝▝ ")),
    False: ((" █▜█▛█ ", "▀█████▀", " ▝▝ ▘▘ "), (" █▛██▜ ", "▀█████▀", " ▘▘ ▝▝ ")),
}
# Antigravity: one colour per half cell, as captured. "-" is empty.
_ARCH_BIG = """
- - - - - ff8700 ff5f5f - - - - -
- - - - d7af5f ff8700 ff875f ff5f5f - - - -
- - - afd75f afaf5f d7875f ff875f ff5f5f ff5f5f - - -
- - - 87d75f 87af5f d7875f ff875f d75f5f d75f5f - - -
- - 87af5f 5faf5f 5faf87 5f87af 8787af 875fd7 875faf af5f87 - -
- - 87d75f 5faf87 5f87d7 - - 5f87d7 5f5fd7 875faf - -
- - 5fd787 5fafaf - - - - 5f87d7 5f87d7 - -
- 5fd787 5fafd7 5fafd7 - - - - 5f87ff 5f87ff 5f87d7 -
- 5fd7af 5fafff - - - - - - 5f87ff 5f87ff -
5fafff 5fafff - - - - - - - - 5f87ff 5f87ff
"""
_ARCH_SMALL = """
- - ff8700 - -
- d7af5f ff875f ff5f5f -
- 87d75f - d75f5f -
5fd787 5fafd7 - 875faf 5f87d7
5fafff - - - 5f87ff
"""
# Codex signs with a prompt and a cursor. "#" is the prompt, "_" the cursor.
_PROMPT = {
    True: ("............", "##..........", ".##.........", "..##........", "...##.......", "..##........", ".##.........", "##...______.", "............"),
    False: ("#....", ".#...", "..#..", ".#...", "#.___"),
}


def _arch(art: str) -> list[tuple[int, int, int]]:
    rows = [line.split() for line in art.strip().splitlines()]
    return [(x, y, int(cell, 16)) for y, row in enumerate(rows) for x, cell in enumerate(row) if cell != "-"]


_ARCH = {True: _arch(_ARCH_BIG), False: _arch(_ARCH_SMALL)}


def _own(color: int, agent: AgentId, theme: Theme) -> int:
    """The logo's colour in the first seat; a second or third seat wears its own, so that clones differ."""
    if agent.seat > 1:
        return theme.agents[agent][0]
    return legible(color, theme.bg, 2.2)


def draw_emblem(
    c: Canvas, x: int, y: int, agent: AgentId, state: AgentVisualState, theme: Theme, now: float, big: bool = True
) -> None:
    """At cell (x, y): 12x5 cells when big, 7x3 otherwise."""
    main, light = theme.agents[agent]
    moving = state not in (AgentVisualState.IDLE, AgentVisualState.DONE, AgentVisualState.ERROR)
    breath = 0.62 + 0.12 * sin(now * 1.6) if state is AgentVisualState.IDLE else 1.0 if moving else 0.8

    def shade(color: int, lift: float = 0.0) -> int:
        if state is AgentVisualState.ERROR:
            return mix(theme.bg, theme.dim, 0.7)
        return mix(mix(theme.bg, color, breath), light, lift)

    if agent.family is C:
        looks_away = moving and now * 0.9 % 3 > 1.9
        for row, cells in enumerate(_MASCOT[big][looks_away]):
            _glyphs(c, x + (1 if big else 0), y + row + (1 if big else 0), cells, shade(main))
    elif agent.family is G:
        width = WIDTH[big]
        x += 0 if big else 1  # the small ones are five wide, the mascot needs seven
        for px, py, color in _ARCH[big]:
            away = abs(px / width - (now * 0.6 % 1.6 - 0.3))
            lift = max(0.0, 1 - away * 5) * 0.75 if moving else 0.0
            c.px(x + px, y * 2 + py, shade(_own(color, agent, theme), lift))
    else:
        on = not moving or now * 1.4 % 1 < 0.6
        x += 0 if big else 1
        for py, line in enumerate(_PROMPT[big]):
            for px, bit in enumerate(line):
                if bit == "#" or bit == "_" and on:
                    c.px(x + px, y * 2 + py, shade(main, 0.6 if bit == "_" and moving else 0.0))


def _glyphs(c: Canvas, x: int, y: int, cells: str, color: int) -> None:
    for i, char in enumerate(cells):
        if char != " ":
            c.text(x + i, y, char, color)


def stamp(c: Canvas, x: int, y: int, agent: AgentId, theme: Theme, veil: int, k: float, scale: int = 1) -> None:
    """The big emblem standing still, at any whole scale; `k` 0..1 takes it from the flat colour `veil`
    to its own colours."""
    main = theme.agents[agent][0]
    if agent.family is C:
        color = mix(veil, main, k)
        for row, cells in enumerate(_MASCOT[True][0]):
            if scale == 1:
                _glyphs(c, x + 1, y + 1 + row, cells, color)
                continue
            for i, char in enumerate(cells):
                bits = QUADRANTS.index(char)
                for quarter in range(4):
                    if bits >> quarter & 1:
                        left, top = i * 2 + quarter % 2, row * 2 + quarter // 2
                        for dx in range(scale // 2):
                            for dy in range(scale):
                                c.px(x + scale + left * (scale // 2) + dx, (y + scale) * 2 + top * scale + dy, color)
        return
    if agent.family is G:
        pixels = [(px, py, _own(color, agent, theme)) for px, py, color in _ARCH[True]]
    else:
        pixels = [(px, py, main) for py, line in enumerate(_PROMPT[True]) for px, bit in enumerate(line) if bit != "."]
    for px, py, color in pixels:
        for i in range(scale * scale):
            c.px(x + px * scale + i % scale, y * 2 + py * scale + i // scale, mix(veil, color, k))
