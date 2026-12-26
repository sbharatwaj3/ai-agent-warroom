"""Colosseum, second act: the siege. Every part is a tower, laid brick by brick by blocks that fall from the sky. Its rival
stands behind a catapult. A real failure takes the top off; a tower that has joined flies its builder's flag."""

from __future__ import annotations

from math import exp, sin

from crucible.contracts import ASSEMBLY, FOUNDATION, ArenaMode, NodeStatus

from .arena_canvas import BOLD, Canvas, mix
from .build_state import Part
from .factory_canvas import (
    CRIMSON,
    Floor,
    ago,
    builder_ink,
    caption,
    draw_crew,
    draw_rules,
    draw_ticker,
    noise,
    seed,
    sparks,
    status_ink,
    strikes,
)
from .lettering import SMALL, banner_width, draw_banner
from .state import ease
from .text import fit, wrap
from .theme import GLYPHS, NAMES, THEMES
from .widgets import centre, right

T = THEMES[ArenaMode.COLOSSEUM]
S = NodeStatus
BW, BH = 4, 2  # a brick, in pixels
PINK = 0xFF2E88
GROUND = 0x2C1760


def draw(c: Canvas, f: Floor) -> None:
    c.clear(T.bg)
    roomy = c.w >= 130 and c.h >= 36
    m = 2
    ground = c.h - (9 if roomy else 8)  # first row under the towers
    _sky(c, ground, f)
    _score(c, m, f, roomy)
    places = _places(c, m, 5 if roomy else 3, ground, f)
    _wall(c, m, ground, f)
    for part, x, w, top in places:
        _tower(c, x, w, top, ground, part, f)
    for part, x, w, _ in places:
        side = 4 if c.w >= 130 else 2
        space = w + 2 * side
        centre(c, x - side, space, ground + 1, fit(part.title, space), T.accent if f.chosen == part.id else T.text, None, BOLD)
        centre(c, x - side, space, ground + 2, fit(caption(f, part), space), status_ink(part, f.now, T))
    engines = _engines(c, m, ground, f, places)
    for part, x, w, top in places:
        _siege(c, x, w, top, ground, part, f, engines)
    _call(c, m, ground + 3, f, roomy)
    draw_crew(c, m, c.h - 3, f, T, False)
    if roomy:
        draw_ticker(c, c.w * 2 // 3, 2, c.w - m - c.w * 2 // 3, 2, f, T)


def moving(f: Floor) -> bool:
    return not f.s.finished or f.now < f.s.busy_until


def _score(c: Canvas, m: int, f: Floor, roomy: bool) -> None:
    """The project's name the way an arcade cabinet would write it, and how many towers stand."""
    name = f.s.name.replace("-", " ")
    wide = banner_width(name, SMALL)
    if roomy and wide and wide < c.w // 2:
        draw_banner(c, m + 1, 2, name, lambda x, y: mix(T.accent, PINK, y / 5), SMALL)
    else:
        c.text(m, 0, fit(name, 40), T.accent, attr=BOLD)
    joined, total = f.s.counts(f.now)
    x = right(c, c.w - m, 0, f.clock, T.text, attr=BOLD)
    pips = "".join("■" if i < joined else "□" for i in range(total))
    x = right(c, x - 2, 0, pips, T.accent)
    flags = "  ".join(w for w in ("demo" if f.s.mock else "", f.replay) if w)
    right(c, x - 2, 0, flags, PINK)
    draw_rules(c, m, 4 if roomy else 1, c.w // 2, f, T)


def _sky(c: Canvas, ground: int, f: Floor) -> None:
    """Dusk, a slow sun and stars; the sky reddens for a moment when something breaks."""
    high, now = ground * 2, f.now
    found = f.s.newest_break(now)
    alarm = exp(-(now - found[1].judged) * 1.3) if found and found[0].broken(now) else 0.0
    for row in range(ground):
        k = (row / ground) ** 2.2
        ink = mix(mix(0x0B0620, 0x4A1A6B, k), CRIMSON, 0.45 * alarm * k)
        i = row * c.w
        c.fg[i : i + c.w] = c.bg[i : i + c.w] = [ink] * c.w
    for i in range(70):
        x, y = int(noise(i, 1) * c.w), int(noise(i, 2) * ground * 0.6)
        if y > 4 or x > c.w // 2:
            c.text(x, y, "·" if i % 5 else "+", mix(0x4A1A6B, 0xF7F2E8, 0.3 + 0.5 * abs(sin(now * 0.6 + i * 2))))
    joined, total = f.s.counts(now)
    cx, cy, r = c.w * 0.5, high * (0.80 - 0.26 * joined / max(1, total)), high * 0.27
    for y in range(int(cy - r), min(high, int(cy + r) + 1)):
        band = y - (cy - r)
        if band / (2 * r) > 0.45 and int(band + now * 1.5) % 6 < 1 + int(3 * (band / (2 * r) - 0.45)):
            continue  # the slits of an old sun
        half = (max(0.0, r * r - (y - cy) ** 2)) ** 0.5
        ink = mix(T.accent, PINK, band / (2 * r))
        for x in range(int(cx - half), int(cx + half) + 1):
            c.spark(x, y, ink, 0.34)
    for x in range(c.w):  # hills
        hill = high - 5 - 5 * abs(sin(x * 0.043 + 1)) - 3 * abs(sin(x * 0.11))
        for y in range(int(hill), high):
            c.spark(x, y, 0x1D0E45)


def _places(c: Canvas, m: int, top: int, ground: int, f: Floor) -> list[tuple[Part, int, int, int]]:
    """(part, x, width, top row): the keep in the middle, the others around it, no two of the same height."""
    parts, keep = f.s.between(), f.s.parts.get(ASSEMBLY)
    half = (len(parts) + 1) // 2
    row = [*parts[:half], *([keep] if keep else []), *parts[half:]]
    if not row:
        return []
    side = 14 if c.w >= 130 else 7  # room for the engines at both ends
    gap = 9 if c.w >= 130 else 5
    shares = [1.5 if p is keep else 1.0 for p in row]
    unit = min(16.0, (c.w - 2 * (m + side) - gap * (len(row) - 1)) / sum(shares))
    widths = [max(2, round(unit * s / BW)) * BW + 1 for s in shares]
    x = (c.w - sum(widths) - gap * (len(row) - 1)) // 2
    out = []
    for part, w in zip(row, widths, strict=True):
        drop = 0 if part is keep else 2 + int(noise(seed(part), 3) * min(4, (ground - top) // 4))
        out.append((part, x, w, top + drop))
        x += w + gap
    return out


def _wall(c: Canvas, m: int, ground: int, f: Floor) -> None:
    """The base: the ground everything stands on, laid from the left."""
    base, now = f.s.parts.get(FOUNDATION), f.now
    level = base.level(now) if base else 1.0
    joined = base.joined(now) if base else 9.0
    main = builder_ink(base, T)[0] if base else T.accent
    for x in range(c.w):
        laid = x / c.w < level
        for y in range(2):
            joint = (x + y * 3) % 6 == 0
            ink = mix(GROUND, main, 0.55 if joined is None else 0.55 - 0.35 * ease(joined / 2)) if laid else 0x1D0E45
            c.px(x, ground * 2 + y, mix(ink, 0x0B0620, 0.45) if joint else ink)
    if base and (joined is None or joined < 6):
        centre(c, 0, c.w, ground, f" {base.title}: {caption(f, base)} ", T.text, GROUND, BOLD)


def _brick(c: Canvas, x: int, y: float, ink: int, last: bool, odd: bool) -> None:
    for i in range(BW + last):
        joint = i == (2 if odd else 0) or (last and i == BW)
        for j in range(BH):
            c.px(x + i, int(y) + j, mix(ink, 0x000000, 0.42) if joint else mix(ink, 0xFFFFFF, 0.16) if j == 0 else ink)


def _tower(c: Canvas, x: int, w: int, top: int, ground: int, part: Part, f: Floor) -> None:
    now, key, across = f.now, seed(part), w // BW
    main, light = builder_ink(part, T)
    floor_px, high = ground * 2, (ground - top) * 2 - 4
    courses = max(2, high // BH)
    total = courses * across
    level, joined, broken = part.level(now), part.joined(now), part.broken(now)
    standing = level * total
    for j in range(high):  # the scaffold shows how tall it will be
        if j % 4 == 0:
            c.spark(x, floor_px - 1 - j, 0x5A3D9A, 0.8)
            c.spark(x + w - 1, floor_px - 1 - j, 0x5A3D9A, 0.8)
    lost = 0.0
    if broken:
        lost = courses * 0.45 * ease((now - broken.judged) / 0.15) * (1 - 0.9 * part.repaired(now))
    for n in range(min(total, int(standing) + 3)):
        course, slot = divmod(n, across)
        bx, by = x + slot * BW, floor_px - BH * (course + 1)
        ragged = courses - lost + (noise(key, slot, 7) - 0.3) * 3
        if broken and course >= ragged:
            continue
        late = n - standing
        ink = mix(main, light, noise(key, n) * 0.8)
        ink = mix(ink, 0x1D0E45, 0.12 + 0.20 * noise(key, n, 2) + 0.25 * (part.status(now) in (S.BOUNCED, S.ESCALATED)))
        if late >= 0 and joined is None and level < 0.99:  # still in the air
            fall = (now * 1.9 + n * 0.37) % 1
            by = top * 2 - 6 + (by - top * 2 + 6) * fall * fall
            if part.status(now) not in (S.CONTRACT, S.BUILDING, S.BOUNCED, S.DUELING):
                continue
        if joined is not None and joined < 1.6:
            wave = abs(course / courses - joined / 1.4)
            ink = mix(ink, 0xFFFFFF, max(0.0, 1 - wave * 5))
        _brick(c, bx, by, ink, slot == across - 1, bool(course % 2))
    if joined is not None:
        _crown(c, x, w, top * 2 + 4, part, f, joined)
    elif lost and now - broken.judged < 2.4:
        _rubble(c, x, w, floor_px - BH * int(courses - lost), floor_px, now - broken.judged, key, main, light)
    if part.id == ASSEMBLY and level > 0.3:  # the gate of the keep
        for i in range(-3, 4):
            for j in range(8 - abs(i)):
                c.px(x + w // 2 + i, floor_px - 1 - j, T.accent if joined else 0x0B0620, 0.8)


def _crown(c: Canvas, x: int, w: int, top: int, part: Part, f: Floor, age: float) -> None:
    """Battlements, and the flag going up."""
    main, light = builder_ink(part, T)
    for i in range(w):
        if i % 4 < 2:
            c.px(x + i, top - 1, mix(main, 0xFFFFFF, 0.2))
            c.px(x + i, top - 2, mix(main, 0xFFFFFF, 0.2))
    pole, up = x + w // 2, ease(age / 1.2)
    for j in range(8):
        c.px(pole, top - 2 - j, 0xF7F2E8)
    for i in range(7):
        sway = sin(f.now * 5 - i * 0.9) * (i / 6) * 0.9
        for j in range(4):
            y = round(top - 6 - 3 * up + j + sway + 3 * (1 - up))
            c.px(pole + 1 + i, y, light if (i + j) % 5 else 0xFFFFFF)


def _rubble(c: Canvas, x: int, w: int, y: float, ground: int, age: float, key: int, main: int, light: int) -> None:
    for i in range(30):
        dx = (noise(key, i, 31) - 0.4) * 30 * min(age, 1.5)
        py = y - 16 * noise(key, i, 32) * age + 17 * age * age
        py = min(py, ground - 1)
        ink = mix(main, light, noise(key, i, 33))
        for k in range(2):
            c.spark(round(x + w / 2 + dx) + k, round(py), ink, max(0.0, 1 - max(0.0, age - 1.4)))


# --- the attack -------------------------------------------------------------------------------------


def _engines(c: Canvas, m: int, ground: int, f: Floor, places: list) -> dict:
    """One catapult for each attacker, at the nearer end of the field."""
    out, taken = {}, {True: 0, False: 0}
    for part, x, w, _ in places:
        blow = part.under_attack(f.now)
        if not blow or not blow.agent or blow.agent in out:
            continue
        left = x + w / 2 < c.w / 2
        if taken[left] and not taken[not left]:
            left = not left
        step = taken[left] * 11
        taken[left] += 1
        bx = m + 1 + step if left else c.w - m - 10 - step
        flight, landed = strikes(blow, f.now)
        swing = min(1.0, flight * 3) if flight else max(0.0, 1 - landed * 1.6) if landed < 50 else 0.0
        ink, lit = T.agents[blow.agent]
        py = ground * 2 - 1
        for i in range(9):
            c.px(bx + i, py - 1, mix(ink, 0x000000, 0.35))
        for i in (1, 2, 6, 7):
            c.px(bx + i, py, 0xF7F2E8)
        face = 1 if left else -1
        px, base = bx + 4, py - 2
        for k in range(8):  # the arm, thrown forward by a shot
            tilt = -0.8 + 1.6 * swing
            c.px(round(px + face * tilt * k * 0.8), round(base - k * (1 - 0.35 * abs(tilt))), lit)
        if c.w >= 130:  # elsewhere a tower stands there
            c.text(bx + 4, (ground * 2 - 14) // 2, GLYPHS[blow.agent], ink, attr=BOLD)
        out[blow.agent] = (px + face * 5, base - 6)
    return out


def _siege(c: Canvas, x: int, w: int, top: int, ground: int, part: Part, f: Floor, engines: dict) -> None:
    now, blow = f.now, part.under_attack(f.now) or part.broken(f.now)
    if not blow or not blow.agent:
        return
    key, n = seed(part), int((now - blow.at) / 1.35)
    judged = ago(blow, now)
    if judged is not None:
        if blow.broke and judged < 1.1:
            for i in range(3):
                sparks(c, x + w * (0.2 + 0.3 * i), top * 2 + 10, judged - i * 0.07, key + i, T.accent, 20, 15)
        return
    flight, landed = strikes(blow, now)

    def target(k: int) -> tuple[float, float]:
        return x + w * (0.2 + 0.6 * noise(key, k, 41)), top * 2 + 6 + (ground - top) * 0.9 * noise(key, k, 42)

    if flight and blow.agent in engines:
        ax, ay = engines[blow.agent]
        hx, hy = target(n)
        for k in range(14):
            s = flight - k * 0.02
            if s <= 0:
                break
            bx, by = ax + (hx - ax) * s, ay + (hy - ay) * s - 4 * s * (1 - s) * min(26, abs(hx - ax) * 0.4)
            ink = 0xFFFFFF if k == 0 else mix(T.accent, CRIMSON, k / 14)
            for dx in range(2 if k < 3 else 1):
                for dy in range(2 if k < 3 else 1):
                    c.px(round(bx) + dx, round(by) + dy, ink, 1 - k / 15)
    hx, hy = target(n if (now - blow.at) % 1.35 >= 0.6 else n - 1)
    sparks(c, hx, hy, landed, key + n, T.accent, 12, 8)


def _call(c: Canvas, m: int, y: int, f: Floor, roomy: bool) -> None:
    """The announcer."""
    now = f.now
    if not (found := f.s.newest_break(now)):
        if busy := next((p for p in f.s.parts.values() if p.status(now) in (S.BUILDING, S.CONTRACT, S.GAUNTLET, S.DUELING)), None):
            c.text(m, y + 1, fit(f"{busy.title}: {busy.blurb}", c.w - 2 * m), T.dim)
        return
    part, blow = found
    mended = part.mended(blow, now)
    word = " REBUILT " if mended else " BREACH "
    hot = exp(-(now - blow.judged) * 3)
    x = c.text(m, y + 1, word, 0x140A2E, T.accent if mended else mix(PINK, 0xFFFFFF, hot), BOLD) + 1
    if blow.agent:
        x = c.text(x, y + 1, f"{NAMES[blow.agent]} hit {part.title}: ", T.agents[blow.agent][0], attr=BOLD)
    lines = wrap(blow.what, c.w - m - x, 1)
    c.text(x, y + 1, lines[0] if lines else "", T.text)


__all__ = ["draw", "moving"]
