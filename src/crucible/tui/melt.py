"""The melt: a field of molten colour with the three models as its burners.

Every pixel belongs to whichever burner pulls hardest on it, so colours stay clean instead of averaging
into mud, and the seam where two pulls are equal glows white-hot: that is where the models disagree.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from math import exp, sin

from .arena_canvas import Canvas, mix

STEPS = 28
HOT = 0xFFD9A0


@lru_cache(maxsize=64)
def _ramp(ground: int, main: int, light: int) -> tuple[int, ...]:
    out = []
    for i in range(STEPS):
        k = i / (STEPS - 1)
        if k < 0.5:
            out.append(mix(ground, main, (k / 0.5) ** 1.5 * 0.82))
        elif k < 0.82:
            out.append(mix(mix(ground, main, 0.82), light, (k - 0.5) / 0.32))
        else:
            out.append(mix(light, 0xFFF3DC, (k - 0.82) / 0.18 * 0.85))
    return tuple(out)


@lru_cache(maxsize=16)
def _shape(w: int, h: int) -> tuple[tuple[tuple[int, float, float], ...], ...]:
    """Per pixel row: (column, x in -1..1, falloff) for the pixels inside a soft-edged pool."""
    rows = []
    for j in range(h * 2):
        ny = (j + 0.5) / h - 1
        row = []
        for i in range(w):
            nx = (i + 0.5) * 2 / w - 1
            edge = 1 - (abs(nx) ** 2.6 + abs(ny) ** 2.6)
            if edge > 0:
                row.append((i, nx, min(1.0, edge * 2.4)))
        rows.append(tuple(row))
    return tuple(rows)


def draw_melt(
    c: Canvas,
    x: int,
    y: int,
    w: int,
    h: int,
    now: float,
    ground: int,
    burners: Sequence[tuple[tuple[int, int], float]],
    splashes: Sequence[tuple[float, float, float]] = (),
    metal: float = 0.0,
    flare: float = 0.0,
) -> None:
    """Fill the empty cells (x, y, w, h). `burners` are ((main, light), energy 0..1) from left to right; `splashes` are
    (x in -1..1, y in -1..1, seconds since impact); `metal` 0..1 turns the whole pool
    white-hot (white, so that it cannot be read as any one model's colour); `flare` 0..1 is a sudden heat."""
    n = len(burners)
    x, y, w, h = max(0, x), max(0, y), min(w, c.w - max(0, x)), min(h, c.h - max(0, y))
    if not n or w < 2 or h < 1:
        return
    ramps = [
        _ramp(ground, mix(main, 0xA59C90, metal), mix(light, 0xFFF4E2, metal)) for (main, light), _ in burners
    ]
    seam = _ramp(ground, 0xE0A45C, HOT)
    pull = [0.10 + 0.34 * min(1.25, energy) for _, energy in burners]
    seats = [
        (((i + 0.5) * 2 / n - 1) * 0.72 + 0.14 * sin(now * 0.5 + i * 2.1), 0.34 * sin(now * 0.37 + i * 2.6) - 0.05)
        for i in range(n)
    ]
    heat = 0.42 + 0.5 * min(1.0, sum(e for _, e in burners) / max(1, n) + 0.25) + 0.35 * flare
    rings = [(sx, sy, age * 1.5, exp(-age * 2.2) * 0.4) for sx, sy, age in splashes if 0 <= age < 1.6]
    aspect = h * 2 / w
    across = [sin(i * 0.115 - now * 0.8) for i in range(w)]
    fine = [sin(i * 0.27 + now * 1.3) for i in range(w)]
    top, chars = STEPS - 1, c.ch
    for j, row in enumerate(_shape(w, h)):
        ny = (j + 0.5) / h - 1
        sway = 0.16 * sin(ny * 3.4 + now * 0.9)
        lift, grain = sin(ny * 5.3 + now * 0.6), sin(ny * 11 - now * 1.1)
        start = (y + (j >> 1)) * c.w + x
        half = c.bg if j & 1 else c.fg
        for i, nx, falloff in row:
            wx, wy = nx + sway, ny + 0.15 * across[i]
            best = second = 0.0
            owner = 0
            for k in range(n):
                dx, dy = wx - seats[k][0], wy - seats[k][1]
                force = pull[k] / (dx * dx + dy * dy * 0.8 + 0.12)
                if force > best:
                    second, best, owner = best, force, k
                elif force > second:
                    second = force
            crust = across[i] * lift + 0.55 * fine[i] * grain
            level = heat * (0.34 + 0.30 * crust + 0.24 * (best if best < 1.7 else 1.7))
            if level > 0.88:
                level = 0.88
            for sx, sy, radius, power in rings:
                gap = abs(((nx - sx) ** 2 + ((ny - sy) * aspect) ** 2) ** 0.5 - radius)
                if gap < 0.13:
                    level += power * (1 - gap / 0.13)
            ramp = ramps[owner]
            contest = second / best
            if contest > 0.86 and metal < 0.5:
                level += (contest - 0.86) * 2.6
                if contest > 0.93:
                    ramp = seam
            step = int(level * falloff * top)
            if step > 1:
                chars[start + i], half[start + i] = "▀", ramp[step if step < top else top]
