"""War room, second act: the pour. The winning idea is melted down again and runs through channels in the floor, which are
the plan, into moulds, which are its parts. An attack is a blow on the casting; a real failure cracks it."""

from __future__ import annotations

from functools import lru_cache
from math import exp, sin

from crucible.contracts import AgentVisualState, ArenaMode, NodeStatus

from .arena_canvas import BOLD, Canvas, mix
from .build_state import FLOW, Part
from .factory_canvas import (
    CRIMSON,
    Floor,
    ago,
    beam,
    builder_ink,
    caption,
    draw_break,
    draw_crew,
    draw_rules,
    draw_ticker,
    embers,
    light,
    noise,
    seed,
    sparks,
    status_ink,
    strikes,
    title_row,
)
from .icons import draw_emblem
from .melt import HOT, draw_melt
from .state import ease
from .text import cells, fit
from .theme import THEMES
from .widgets import right

T = THEMES[ArenaMode.WARROOM]
S = NodeStatus
STEEL, STEEL_LIGHT = 0x4A5568, 0xC3CDDD
TROUGH = 0x1C2330


def draw(c: Canvas, f: Floor) -> None:
    c.clear(T.bg)
    roomy = c.w >= 130 and c.h >= 36
    m = 3 if roomy else 1
    top, foot = 9 if roomy else 5, c.h - (9 if roomy else 6)
    boxes = _places(c, m, top, foot - top, f, roomy)
    light(c, _glow(c, m, top, foot - top, f, boxes, roomy), 0, c.h)
    title_row(c, m, 1 if roomy else 0, f, T)
    ports = draw_crew(c, m, 3 if roomy else 1, f, T, roomy)
    _channels(c, m, top, foot - top, f, boxes, roomy)
    for part in f.s.parts.values():
        _mould(c, *boxes[part.id], part, f)
    for part in f.s.parts.values():
        _attack(c, *boxes[part.id], part, f, ports)
    for part in f.s.parts.values():
        x, y, w, _ = boxes[part.id]
        if part.level(f.now) > 0.05 and (part.joined(f.now) or 0) < 4:
            embers(c, x + w / 2, y * 2 + 2, w * 0.45, f.now, seed(part), HOT, 5)
    pot = 20 if roomy else 9
    embers(c, m + pot / 2, (top + foot) - 8, pot * 0.4, f.now, 3, HOT, 12 if roomy else 5, 22)
    half = (c.w - 2 * m) * 3 // 5
    draw_break(c, m, foot + 1, half - 3, 3 if roomy else 3, f, T)
    draw_ticker(c, m + half, foot + 1, c.w - 2 * m - half, 5 if roomy else 3, f, T)
    draw_rules(c, m, c.h - 2 if roomy else c.h - 1, half - 3, f, T)


def moving(f: Floor) -> bool:
    return not f.s.finished or f.now < f.s.busy_until


# --- where things stand -----------------------------------------------------------------------------


def _places(c: Canvas, m: int, y: int, h: int, f: Floor, roomy: bool) -> dict[str, tuple[int, int, int, int]]:
    columns = f.s.columns()
    pot = 20 if roomy else 9
    gap = 9 if roomy else 5
    n = max(1, len(columns))
    w = min(34, (c.w - 2 * m - pot - gap * n) // n)
    out = {}
    for i, column in enumerate(columns):
        most = (11 if roomy else 7) if len(column) == 1 else (8 if roomy else 5)
        each = min(most, max(3, (h - (len(column) - 1) * roomy) // len(column)))
        space = min(3, (h - each * len(column)) // (len(column) + 1)) if len(column) > 1 else 0
        whole = each * len(column) + space * (len(column) - 1)
        top = y + (h - whole) // 2
        for k, part in enumerate(column):
            out[part.id] = (m + pot + gap + i * (w + gap), top + k * (each + space), w, each)
    return out


def _glow(c: Canvas, m: int, y: int, h: int, f: Floor, boxes: dict, roomy: bool) -> list:
    """What throws light on the floor: the pot, and every casting that is still hot."""
    now, pot = f.now, 20 if roomy else 9
    flicker = 0.9 + 0.1 * sin(now * 7) * sin(now * 2.3)
    out = [(m + pot / 2, y + h / 2, pot * 1.5, 0xB5672E, 0.30 * flicker)]
    for part in f.s.parts.values():
        x, top, w, high = boxes[part.id]
        joined, level = part.joined(now), part.level(now)
        heat = level * (1 if joined is None else exp(-joined / 2.5))
        color = builder_ink(part, T)[0]
        if part.broken(now):
            color, heat = CRIMSON, 0.8 + 0.2 * sin(now * 6)
        out.append((x + w / 2, top + high / 2 + 0.5, w * 0.95, color, 0.34 * heat * flicker))
    return out


# --- the metal --------------------------------------------------------------------------------------


@lru_cache(maxsize=256)
def _heat(ground: int, main: int, light: int, cooled: int) -> tuple[int, ...]:
    """From the bottom of a pool to its surface; `cooled` 0..10 turns it to steel with a trace of its builder."""
    k = cooled / 10
    hot = [mix(ground, main, 0.55), main, mix(main, light, 0.5), light, mix(light, HOT, 0.6), HOT]
    cold = [mix(STEEL, main, 0.18), mix(STEEL, main, 0.26), mix(STEEL, STEEL_LIGHT, 0.25), mix(STEEL, STEEL_LIGHT, 0.4),
            mix(STEEL, STEEL_LIGHT, 0.65), STEEL_LIGHT]  # fmt: skip
    return tuple(mix(a, b, k) for a, b in zip(hot, cold, strict=True))


def _wave(x: float, w: int, now: float, key: int, calm: float, hits: list[tuple[float, float]]) -> float:
    """How far the surface stands above its level, in pixels."""
    up = (0.5 * sin(x * 0.45 + now * 2.1 + key) + 0.35 * sin(x * 0.19 - now * 1.3)) * calm
    for where, age in hits:
        if 0 <= age < 2.2:
            away = abs(x - where)
            up += 2.6 * exp(-age * 2.1) * exp(-(((away - age * 16) / 4.5) ** 2)) - 2.2 * exp(-age * 5) * exp(-((away / 3) ** 2))
    return up


def _mould(c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor) -> None:
    now, status = f.now, part.status(f.now)
    chosen = f.chosen == part.id
    c.text(x, y, fit(part.title, w - 2), T.accent if chosen else T.text if status is not S.PENDING else T.dim, attr=BOLD)
    if part.is_duel and status is S.PENDING:
        right(c, x + w, y, "duel", T.accent)
    elif part.files and status is not S.PENDING and cells(part.title) + 9 < w:
        right(c, x + w, y, f"{part.files} files" if part.files != 1 else "1 file", T.dim)
    basin, deep = y + 1, h - 2
    if deep > 0:
        _basin(c, x, basin, w, deep, part, f)
    c.text(x, y + h - 1, fit(caption(f, part), w), status_ink(part, now, T))


def _basin(c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor) -> None:
    now, top, high = f.now, y * 2, h * 2
    key, level = seed(part), part.level(now)
    main, light = builder_ink(part, T)
    joined = part.joined(now)
    cooled = 0 if joined is None else round(10 * ease((joined - 0.4) / 2.6))
    ramp = _heat(T.bg, main, light, cooled)
    c.fill(x, y, w, h, TROUGH)
    crack = _crack(part, now)
    blow = part.under_attack(now)
    hits = []
    if blow and blow.at <= now:
        flight, landed = strikes(blow, now)
        hits = [(w * (0.3 + 0.4 * noise(key, int((now - blow.at) / 1.35))), landed)]
    depth = level * (high - 0.6)
    for i in range(w):
        surface = high - depth - _wave(i, w, now, key, 0 if joined is not None and joined > 2.5 else 1, hits) if level > 0.02 else high
        slip = 0
        if crack:
            seam, wide = crack
            line = w * 0.5 + (w * 0.16) * sin(key)  # where the crack runs, straight down but ragged
            slip = 1 if i > line and wide > 0.3 else 0
        for j in range(high):
            under = j - surface - slip
            if under < 0:
                continue
            if crack:
                ragged = line + (noise(key, j) - 0.5) * 6 + (j - high / 2) * 0.8
                away = abs(i - ragged)
                if away < 1.3 * wide:
                    c.px(x + i, top + j, mix(CRIMSON, 0xFFFFFF, seam))
                    continue
                crust = mix(mix(ramp[0], 0x120A0E, 0.72 * wide), ramp[1], 0.12 + 0.12 * sin(i * 1.7 + j * 2.9 + key))
                c.px(x + i, top + j, mix(crust, CRIMSON, max(0.0, 1 - away / 6) * 0.85 * wide))
                continue
            glow = sin(i * 0.31 + now * 0.9 + key) * sin(j * 0.8 - now * 0.7 + i * 0.1)
            step = 5 if under < 1 else 4 if under < 1.8 else 2 + (glow > 0.35) - (glow < -0.3)
            ink = ramp[step]
            if cooled > 5 and under >= 1.8:  # brushed steel: light above, dark below, with a grain
                ink = mix(mix(ramp[3], ramp[0], j / high), ramp[2], 0.35 * noise(key, i // 3, j))
            c.px(x + i, top + j, ink)
    if joined is not None and 0.6 < joined < 2.4:  # one glint runs over it as it sets
        at = (joined - 0.6) / 1.8 * (w + 8)
        for j in range(high):
            for d in range(3):
                c.spark(x + int(at - j - d), top + j, 0xFFFFFF, 0.55 - d * 0.15) if 0 <= at - j - d < w else None
    if joined is not None and joined > 2.4:
        if part.builder and h >= 3:  # its maker's mark
            c.fill(x + (w - 9) // 2, y + (h - 3) // 2, 9, 3, mix(STEEL, T.bg, 0.55))
            draw_emblem(c, x + (w - 5) // 2, y + (h - 3) // 2, part.builder, AgentVisualState.DONE, T, now, big=False)
        # rivets
        for i in (1, w - 2):
            c.px(x + i, top + 1, STEEL_LIGHT)
            c.px(x + i, top + high - 2, mix(STEEL, T.bg, 0.4))
    edge = CRIMSON if crack else T.accent if f.chosen == part.id else mix(T.line, main, 0.5 if level > 0.02 else 0)
    for i in range(w):  # the lip of the mould
        c.px(x + i, top + high - 1, mix(edge, T.bg, 0.25))
    for j in range(high):
        c.px(x, top + j, edge)
        c.px(x + w - 1, top + j, edge)


def _crack(part: Part, now: float) -> tuple[float, float] | None:
    """(how white the seam is, how wide it stands open 0..1)."""
    blow = part.broken(now)
    if blow is None:
        return None
    age = now - blow.judged
    healed = 0.0
    if part.status(now) is S.BOUNCED:  # the builder is already welding it
        healed = 0.7 * part.repaired(now)
    return (0.45 + 0.35 * sin(now * 5 + 1) * exp(-age * 0.2)), ease(age / 0.5) * (1 - healed)


def _attack(c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor, ports: dict) -> None:
    now, blow = f.now, part.under_attack(f.now) or part.broken(f.now)
    if not blow or not blow.agent:
        return
    key = seed(part)
    strike = int((now - blow.at) / 1.35)
    hx, hy = x + w * (0.3 + 0.4 * noise(key, strike)), (y + 1) * 2
    judged = ago(blow, now)
    if judged is None:
        flight, landed = strikes(blow, now)
        if blow.agent in ports:
            px, py = ports[blow.agent]
            beam(c, (px, py * 2), (hx, hy), flight, T.agents[blow.agent][0])
        px = x + w * (0.3 + 0.4 * noise(key, strike if now - blow.at - strike * 1.35 >= 0.6 else strike - 1))
        sparks(c, px, hy, landed, key + strike, HOT)
    elif blow.broke and judged < 1.1:
        for n in range(3):
            sparks(c, x + w * (0.3 + 0.2 * n), hy + 2, judged - n * 0.08, key + n, CRIMSON, 22, 14)


# --- the channels -----------------------------------------------------------------------------------


def _channels(c: Canvas, m: int, y: int, h: int, f: Floor, boxes: dict, roomy: bool) -> None:
    """The crucible, and the runs from it. A channel fills when the part it comes from has joined."""
    now = f.now
    pot = 20 if roomy else 9
    high = min(h, 12 if roomy else 7)
    top = y + (h - high) // 2
    started = f.s.work_at if f.s.work_at is not None else now
    left = 1 - 0.55 * (f.s.counts(now)[0] / max(1, len(f.s.parts)))
    burners = [(T.agents[a], 0.9 if f.s.doing(a, now) else 0.12) for a in f.s.agents]
    draw_melt(c, m, top, pot, high, now, T.bg, burners, metal=0.35 * (1 - left), flare=0.4 * exp(-max(0.0, now - started)))
    runs = []
    for part in f.s.parts.values():
        sources = [d for d in part.depends_on if d in boxes]
        if not sources:
            runs.append((m + pot - 2, top + high // 2, part, now - started))
        for d in _needed(f, part, sources):
            bx, by, bw, bh = boxes[d]
            joined = f.s.parts[d].joined(now)
            runs.append((bx + bw, by + bh // 2, part, -1.0 if joined is None else joined - 0.8))
    entries: dict[str, int] = {}
    for sx, sy, part, age in sorted(runs, key=lambda r: r[3]):  # flowing metal over empty troughs
        tx, ty, tw, th = boxes[part.id]
        k = entries.get(part.id, 0)
        entries[part.id] = k + 1
        end = (ty + 1) * 2 + max(1, (th - 2)) + (k % 2)
        _run(c, sx, sy * 2 + 1, tx, end, age, now, seed(part) % 3)


def _needed(f: Floor, part: Part, sources: list[str]) -> list[str]:
    """Without the ones that another source already stands on: the picture stays a tree where it can."""

    def under(node: str, seen: set[str]) -> set[str]:
        for d in f.s.parts[node].depends_on:
            if d in f.s.parts and d not in seen:
                seen.add(d)
                under(d, seen)
        return seen

    covered = set().union(*(under(d, set()) for d in sources)) if sources else set()
    return [d for d in sources if d not in covered]


def _run(c: Canvas, x0: int, y0: int, x1: int, y1: int, age: float, now: float, lane: int) -> None:
    bend = x1 - 3 - lane
    path = [(x, y0) for x in range(x0, bend)]
    step = 1 if y1 >= y0 else -1
    path += [(bend, y) for y in range(y0, y1, step)]
    path += [(x, y1) for x in range(bend, x1)]
    front = len(path) * ease(age / FLOW) if age > 0 else 0
    for i, (x, y) in enumerate(path):
        if i < front:
            surge = 0.5 + 0.5 * sin(i * 0.55 - now * 7)
            tip = max(0.0, 1 - (front - i) / 5) if front < len(path) else 0.0
            cool = min(0.72, max(0.0, age - 5) / 9)
            ink = mix(mix(mix(0xD9823B, HOT, surge * 0.8), 0xFFFFFF, tip), 0x6B4A33, cool)
        else:
            ink = 0x242C3B
        c.spark(x, y, ink)
        c.spark(x, y + 1, mix(ink, T.bg, 0.3))
        c.spark(x, y - 1, mix(ink, T.bg, 0.55))
        if i < front and i % 3 == 0 and age < 5:
            for d in (-3, 3):
                c.spark(x, y + d, 0xB5672E, 0.10)



