"""Tribunal, second act: a cathedral at night. Every part is a window. Building sets its glass pane by pane; an attack is
a stone out of the dark; a real failure is a hole with glass falling out of it. A part that has joined is lit from
behind and throws its colours on the floor."""

from __future__ import annotations

from functools import lru_cache
from math import cos, exp, hypot, pi, sin, sqrt

from crucible.contracts import ASSEMBLY, FOUNDATION, ArenaMode, NodeStatus

from .arena_canvas import BOLD, Canvas, mix
from .build_state import Part
from .factory_canvas import (
    CRIMSON,
    Floor,
    ago,
    beam,
    builder_ink,
    caption,
    draw_crew,
    draw_rules,
    draw_ticker,
    noise,
    seed,
    status_ink,
    strikes,
)
from .state import ease
from .text import cells, fit, wrap
from .theme import GLYPHS, NAMES, THEMES
from .widgets import centre, right

T = THEMES[ArenaMode.TRIBUNAL]
S = NodeStatus
STONE, NIGHT = 0x2B261B, 0x0A0A0F
BONE = 0xEDE6D6
GLASS = 40  # shades a pane can have


def draw(c: Canvas, f: Floor) -> None:
    c.clear(T.bg)
    roomy = c.w >= 130 and c.h >= 36
    m = 3 if roomy else 1
    _title(c, m, 0 if not roomy else 1, f)
    foot = c.h - (8 if roomy else 6)
    top = 3 if roomy else 1
    floor_rows = 5 if roomy else 2
    plinth = foot - floor_rows
    places = _places(c, m, top, plinth - 2 - top, f)
    _vault(c, top, plinth, places)
    _floor(c, m, plinth, floor_rows, f, places)
    for part, x, y, w, h in places:
        _window(c, x, y, w, h, part, f)
        side = 3 if c.w >= 130 else 1
        space = w + 2 * side
        centre(c, x - side, space, plinth - 2, fit(part.title, space), T.accent if f.chosen == part.id else T.text, attr=BOLD)
        centre(c, x - side, space, plinth - 1, fit(caption(f, part), space), status_ink(part, f.now, T))
    _verdict(c, m, foot, f, roomy)
    ports = draw_crew(c, m, c.h - 4, f, T, False)
    ports = {a: (x, c.h - 4) for a, (x, _) in ports.items()}
    for part, x, y, w, h in places:
        _attack(c, x, y, w, h, part, f, ports)
    draw_rules(c, m, c.h - 1, c.w - 2 * m, f, T)


def moving(f: Floor) -> bool:
    return not f.s.finished or f.now < f.s.busy_until


def _title(c: Canvas, m: int, y: int, f: Floor) -> None:
    joined, total = f.s.counts(f.now)
    left = f"{joined} of {total} joined" if total else ""
    c.text(m, y, "  ".join(w for w in ("demo" if f.s.mock else "", f.replay, left) if w), T.dim)
    right(c, c.w - m, y, f.clock, T.text)
    centre(c, 0, c.w, y, fit(f.s.name.replace("-", " "), c.w - 60), T.accent, attr=BOLD)


# --- the building -----------------------------------------------------------------------------------


def _places(c: Canvas, m: int, y: int, h: int, f: Floor) -> list[tuple[Part, int, int, int, int]]:
    """The windows, the assembly in the middle and taller than the rest. The base is not a window: it is the ground."""
    parts = f.s.between()
    middle = f.s.parts.get(ASSEMBLY)
    half = (len(parts) + 1) // 2
    row = [*parts[:half], *([middle] if middle else []), *parts[half:]]
    if not row:
        return []
    shares = [1.5 if p is middle else 1.0 for p in row]
    gap = 7 if c.w >= 130 else 3
    unit = min(19.0, (c.w - 2 * m - gap * len(row)) / sum(shares))
    widths = [max(7, int(unit * s) | 1) for s in shares]
    x = (c.w - sum(widths) - gap * (len(row) - 1)) // 2
    out = []
    for part, w in zip(row, widths, strict=True):
        high = h if part is middle else max(4, h - (3 if h > 12 else 1))
        out.append((part, x, y + h - high, w, high))
        x += w + gap
    return out


def _vault(c: Canvas, top: int, plinth: int, places: list) -> None:
    """Pillars between the windows, and the ribs that spring from them."""
    if not places:
        return
    edges = [places[0][1] - 4]
    for (_, x, _, w, _), after in zip(places, [*places[1:], None], strict=True):
        edges.append((x + w + (after[1] if after else x + w + 7)) // 2)
    spring = top * 2 + 8
    for i, x in enumerate(edges):
        for py in range(spring, (plinth - 2) * 2):
            c.spark(x, py, STONE, 0.9)
        for side in (-1, 1):
            j = i + side
            if not 0 <= j < len(edges):
                continue
            reach = abs(edges[j] - x) / 2
            for k in range(int(reach * 2)):
                s = k / (reach * 2)
                c.spark(round(x + side * s * reach), round(spring - 8 * sin(s * pi / 2)), STONE, 0.9 - 0.4 * s)


@lru_cache(maxsize=64)
def _glass(key: int, w: int, high: int, rose: bool) -> tuple[list[tuple[int, int, int, bool]], list[float], list[int], tuple]:
    """(pixels as (x, y, pane, is lead)), when each pane is set 0..1, its shade, and the outline."""
    half = (w - 1) / 2
    arch = 0.866 * w

    def roof(x: int) -> float:
        return arch - sqrt(max(0.0, w * w - (w / 2 + abs(x - half)) ** 2))

    sites: list[tuple[float, float]] = []
    apart = max(3.2, w * 0.23)  # two panes closer than this would be nothing but lead

    def place(x: float, y: float) -> None:
        if x < apart / 2:
            x = 0.0  # on the axis: one pane, not two halves
        if all(hypot(half + x - sx, y - sy) >= apart for sx, sy in sites) and (x == 0 or 2 * x >= apart):
            sites.append((half + x, y))
            if x:
                sites.append((half - x, y))

    cy, r = arch * 0.66 + 2, w * 0.40
    if rose:
        sites.append((half, cy))
        sites += [(half + r * 0.68 * cos(pi * i / 4 + pi / 8), cy + r * 0.68 * sin(pi * i / 4 + pi / 8)) for i in range(8)]
    for i in range(high * 3):
        y = 2 + (high - 2) * noise(key, i, 1)
        if not (rose and y < cy + r + 1):
            place(noise(key, i, 2) * half, y)
    if rose:
        for x, y in ((0.0, arch * 0.12), (half * 0.86, cy - r * 0.9), (half * 0.9, cy + r * 0.9)):
            place(x, y)
    pixels, outline = [], []
    for y in range(high):
        for x in range(w):
            top = roof(x)
            if y < top - 0.5:
                continue
            if x in (0, w - 1) or y < top + 0.9 or y == high - 1:
                outline.append((x, y))
                continue
            in_rose = rose and hypot(x - half, y - cy) < r
            pool = [(hypot(x - sx, y - sy), i) for i, (sx, sy) in enumerate(sites) if not rose or (i < 9) == in_rose]
            near = sorted(pool)[:2]
            rim = rose and abs(hypot(x - half, y - cy) - r) < 0.6
            pixels.append((x, y, near[0][1], rim or (len(near) > 1 and near[1][0] - near[0][0] < 0.95)))
    order = sorted(range(len(sites)), key=lambda i: -sites[i][1] + noise(key, i, 3) * 6)
    when = [0.0] * len(sites)
    for rank, i in enumerate(order):
        when[i] = (rank + 0.5) / len(sites)
    shades = [int(noise(key, int(abs(sx - half) * 10), int(sy * 10)) * GLASS) for sx, sy in sites]
    if rose:
        shades[:9] = [GLASS - 1, *(int(GLASS * (0.5 if i % 2 else 0.8)) for i in range(8))]
    return pixels, when, shades, tuple(outline)


@lru_cache(maxsize=64)
def _palette(main: int, light: int) -> tuple[int, ...]:
    """Shades of one colour, with a little gold and bone, like real glass from one workshop."""
    out = []
    for i in range(GLASS):
        k = i / GLASS
        if k < 0.42:
            out.append(mix(main, 0x050510, 0.55 - k * 0.8))
        elif k < 0.72:
            out.append(mix(main, light, (k - 0.42) / 0.3))
        elif k < 0.9:
            out.append(mix(light, BONE, 0.35 + (k - 0.72)))
        else:
            out.append(mix(T.accent, BONE, 0.25))
    return tuple(out)


def _hit(part: Part, w: int, high: int, strike: int) -> tuple[float, float]:
    key = seed(part)
    return w * (0.3 + 0.4 * noise(key, strike, 9)), high * (0.42 + 0.34 * noise(key, strike, 8))


def _window(c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor) -> None:
    now, high, top = f.now, h * 2, y * 2
    key = seed(part)
    pixels, when, shades, outline = _glass(key, w, high, part.id == ASSEMBLY)
    colors = _palette(*builder_ink(part, T))
    level, joined = part.level(now), part.joined(now)
    lit = 0.0 if joined is None else ease(joined / 1.8)
    blow, broken = part.under_attack(now), part.broken(now)
    hole = _hit(part, w, high, 99) if broken else None
    size = 0.0
    if broken:
        size = w * 0.36 * ease((now - broken.judged) / 0.25) * (1 - 0.85 * part.repaired(now))
    shock = None
    if blow and ago(blow, now) is None:
        _, landed = strikes(blow, now)
        strike = int((now - blow.at) / 1.35)
        shock = (*_hit(part, w, high, strike if (now - blow.at) % 1.35 >= 0.6 else strike - 1), landed)
    sweep = (now * 5 + key) % (high * 4)
    frame = CRIMSON if broken else T.accent if f.chosen == part.id or lit > 0 else 0x6B5B2A if level > 0.02 else 0x3D3520
    for px, py in outline:
        c.px(x + px, top + py, mix(frame, T.bg, 0.15 if lit else 0.35))
    for px, py, pane, lead in pixels:
        if hole:
            away = hypot(px - hole[0], (py - hole[1]) * 0.9)
            ragged = size * (0.75 + 0.5 * noise(key, pane, 11))
            if away < ragged:
                c.px(x + px, top + py, 0x000000)
                continue
            if away < ragged + 1.1:
                c.px(x + px, top + py, mix(CRIMSON, 0xFFFFFF, 0.25 + 0.2 * sin(now * 6)))
                continue
        if lead:
            c.px(x + px, top + py, mix(0x000000, frame, 0.30 if level > 0.02 else 0.55))
            continue
        since = (level - when[pane]) * 12
        if since < 0:
            c.px(x + px, top + py, NIGHT)
            continue
        color = colors[shades[pane]]
        glow = 0.40 + 0.06 * sin(now * 0.8 + pane) + 0.6 * lit
        if lit:
            glow += 0.10 * sin(now * 1.1 + pane * 1.7) + 0.22 * max(0.0, 1 - abs(px + py * 0.6 - sweep) / 4)
        ink = mix(NIGHT, color, min(1.0, glow))
        if glow > 1:
            ink = mix(ink, 0xFFFFFF, min(0.5, glow - 1))
        if joined is None and since < 1:  # a pane that has just been set still catches the light
            ink = mix(BONE, ink, ease(since))
        if shock and shock[2] < 0.8:
            ring = abs(hypot(px - shock[0], py - shock[1]) - shock[2] * 22)
            if ring < 2.5:
                ink = mix(ink, CRIMSON, (1 - ring / 2.5) * (1 - shock[2] / 0.8))
        c.px(x + px, top + py, ink)
    if broken and hole:
        _shards(c, x + hole[0], top + hole[1], now - broken.judged, key, colors, top + high - 1)


def _shards(c: Canvas, x: float, y: float, age: float, key: int, colors: tuple, ground: float) -> None:
    if not 0 <= age < 2.6:
        return
    for i in range(34):
        dx = (noise(key, i, 21) - 0.5) * 16 * min(age, 1.4)
        py = y + (noise(key, i, 22) - 0.6) * 9 * age + 13 * age * age
        landed = py >= ground
        color = mix(colors[int(noise(key, i, 23) * GLASS)], 0xFFFFFF, 0.5 * max(0.0, sin(age * 14 + i)))
        c.spark(round(x + dx), round(min(py, ground)), color, (1 - age / 2.6) if landed else 1.0)


def _attack(c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor, ports: dict) -> None:
    blow = part.under_attack(f.now)
    if not blow or not blow.agent or ago(blow, f.now) is not None or blow.agent not in ports:
        return
    flight, _ = strikes(blow, f.now)
    hx, hy = _hit(part, w, h * 2, int((f.now - blow.at) / 1.35))
    px, py = ports[blow.agent]
    beam(c, (px, py * 2), (x + hx, y * 2 + hy), flight, T.agents[blow.agent][0], 0.5)


# --- the ground -------------------------------------------------------------------------------------


def _floor(c: Canvas, m: int, y: int, rows: int, f: Floor, places: list) -> None:
    """Courses of stone, laid from the middle outward: the base. Below them the light from the windows."""
    now, base = f.now, f.s.parts.get(FOUNDATION)
    level, joined = (base.level(now), base.joined(now)) if base else (1.0, 9.0)
    main = builder_ink(base, T)[0] if base else T.accent
    middle = c.w / 2
    solid = 0.0 if joined is None else ease(joined / 1.5)
    for px in range(m, c.w - m):
        away = abs(px - middle) / (middle - m)
        for py in range(y * 2, y * 2 + 2):
            seam = (px + (py % 2) * 4) % 9 == 0
            laid = away < level
            ink = mix(mix(STONE, main, 0.45 * (1 - solid)), T.accent, 0.35 * solid) if laid else 0x14110C
            c.px(px, py, mix(ink, 0x000000, 0.5) if seam else ink)
    if base:
        words = f" {base.title}: {caption(f, base)} "
        if joined is None or joined < 6:
            centre(c, 0, c.w, y, words, T.text, T.raised, BOLD)
    first, last = (y + 1) * 2, (y + rows) * 2
    shine = []
    for part, x, _, w, _ in places:
        joined = part.joined(now)
        if joined is not None:
            main, light = builder_ink(part, T)
            shine.append((x + w / 2, w, main, light, ease((joined - 0.8) / 2), seed(part)))
    for py in range(first, last):
        depth = (py - first + 1) / max(1, last - first)
        for x, w, main, light, k, key in shine:
            shift, half = depth * 9, w / 2 * (0.8 + depth * 0.9)
            for px in range(int(x + shift - half), int(x + shift + half) + 1):
                away = abs(px - x - shift) / half
                if away >= 1:
                    continue
                pane = noise(key, int((px - x - shift) / half * 4 + 9), int(depth * 3))
                dapple = 0.55 + 0.45 * sin(now * 0.7 + pane * 9)
                c.spark(px, py, main if pane < 0.6 else light, k * (1 - away**4) * (0.95 - 0.6 * depth) * dapple)


def _verdict(c: Canvas, m: int, y: int, f: Floor, roomy: bool) -> None:
    """What broke last, in the middle, the way this court speaks."""
    now, w = f.now, min(100, c.w - 2 * m)
    if found := f.s.newest_break(now):
        part, blow = found
        age = now - blow.judged
        mended = part.status(now) in (S.MERGED, S.GAUNTLET)
        stamp = " REPAIRED " if mended else " BROKEN "
        who = f"{GLYPHS[blow.agent]} {NAMES[blow.agent]} on {part.title}" if blow.agent else part.title
        x = (c.w - cells(who) - cells(stamp) - 2) // 2
        x = c.text(x, y, who, T.agents[blow.agent][0] if blow.agent else T.text, attr=BOLD) + 2
        slam = exp(-age * 5)
        c.text(x, y, stamp, 0xFFFFFF if not mended else 0x000000, mix(T.stamp, 0xFFFFFF, slam) if not mended else T.accent, BOLD)
        for i, line in enumerate(wrap(blow.what, w, 2 if roomy else 1)):
            centre(c, 0, c.w, y + 1 + i, line, T.text)
        return
    draw_ticker(c, (c.w - w) // 2, y, w, 2 if roomy else 1, f, T)


__all__ = ["draw", "moving"]
