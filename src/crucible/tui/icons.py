"""The three emblems, drawn as half-block pixels. Each moves in its own way so they read apart at a glance:
the sunburst radiates, the star shimmers, the hex-knot turns.
"""

from __future__ import annotations

from math import atan2, hypot, pi, sin

from crucible.contracts import AgentId, AgentVisualState

from .arena_canvas import Canvas, mix
from .theme import Theme

_ART = {
    AgentId.CLAUDE: (
        "....#.... .#..#..#. ..#.#.#.. ...###... #########  ...###... ..#.#.#.. .#..#..#. ....#....",
        "#.#.# .###. ##### .###. #.#.#",
    ),
    AgentId.GEMINI: (
        "....#.... ....#.... ...###... ..#####.. ######### ..#####.. ...###... ....#.... ....#....",
        "..#.. .###. ##### .###. ..#..",
    ),
    AgentId.GPT: (
        "....#.... ..##.##.. ##..#..## #..#.#..# #.#...#.# #..#.#..# ##..#..## ..##.##.. ....#....",
        ".###. #...# #.#.# #...# .###.",
    ),
}


def _pixels(art: str) -> list[tuple[int, int, float, float]]:
    rows = art.split()
    mid = len(rows) // 2
    return [
        (x, y, hypot(x - mid, y - mid) / mid, atan2(y - mid, x - mid) / (2 * pi))
        for y, row in enumerate(rows)
        for x, bit in enumerate(row)
        if bit == "#"
    ]


_PIXELS = {agent: tuple(_pixels(a) for a in arts) for agent, arts in _ART.items()}


def _glow(agent: AgentId, radius: float, turn: float, now: float) -> float:
    """How lit a pixel is while its agent works, 0..1."""
    if agent is AgentId.CLAUDE:
        wave = (now * 1.1 - radius * 0.55) % 1.0
        return max(0.0, 1 - wave * 2.2)
    if agent is AgentId.GEMINI:
        away = abs((turn - now * 0.55 + 0.5) % 1.0 - 0.5)
        return max(0.0, 1 - away * 5) if radius > 0.2 else 0.6
    if radius < 0.6:
        return 0.25
    away = (now * 0.45 - turn) % 1.0
    return max(0.0, 1 - away * 3)


def draw_emblem(
    c: Canvas, x: int, y: int, agent: AgentId, state: AgentVisualState, theme: Theme, now: float, big: bool = True
) -> None:
    """At cell (x, y): 9x5 cells when big, 5x3 otherwise."""
    main, light = theme.agents[agent]
    dark_ground = theme.bg < 0x808080
    peak = mix(light, 0xFFFFFF, 0.65) if dark_ground else mix(main, 0x000000, 0.45)
    if state is AgentVisualState.ERROR:
        main = light = theme.dim
    moving = state not in (AgentVisualState.IDLE, AgentVisualState.DONE, AgentVisualState.ERROR)
    breath = 0.62 + 0.12 * sin(now * 1.6) if state is AgentVisualState.IDLE else 0.7
    for px, py, radius, turn in _PIXELS[agent][0 if big else 1]:
        if moving:
            glow = _glow(agent, radius, turn, now)
            color = mix(mix(theme.bg, main, 0.75), light, glow * 1.5) if glow < 0.6 else mix(light, peak, glow * 2.5 - 1.5)
        else:
            color = mix(theme.bg, main, breath)
        c.px(x + px, y * 2 + py, color)
