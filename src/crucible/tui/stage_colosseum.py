"""Colosseum: an arcade cabinet. Fighters stand at the bottom, winners climb the tree, losers drop in the pit."""

from __future__ import annotations

from math import cos, sin

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, STRIKE, Canvas, mix
from .icons import draw_emblem
from .lettering import BIG, SMALL, banner_width, draw_banner
from .state import DRAIN, TRAVEL, Concept, Hit, ease
from .text import fit, tail, wrap
from .theme import GLYPHS, NAMES, THEMES, View
from .widgets import (
    centre,
    centred,
    doing,
    draw_chips,
    draw_directives,
    draw_moment,
    draw_places,
    flags,
    quote,
    right,
)

T = THEMES[ArenaMode.COLOSSEUM]
SUN, PINK, BONE = T.accent, 0xFF2E88, T.text
PIT = 0x0B0520
CLIMB = 0.9  # seconds a winner's line needs to light up


def moving(v: View) -> bool:
    working = any(a.working for a in v.s.agents.values())
    return working and not v.s.finished or v.now < v.s.busy_until


class Plan:
    """Where things stand for one screen size. Rows are cells unless the name says px."""

    def __init__(self, c: Canvas, late: float = 0.0):
        """`late` 0..1: once the final three are seated the view tilts up and the floor leaves the screen."""
        self.roomy = c.w >= 130 and c.h >= 36
        self.m = 3 if self.roomy else 1
        self.corner = 6 if self.roomy else 4  # agents
        self.pit = c.h - (6 if self.roomy else 4)
        self.moment = self.pit - (5 if self.roomy else 4)
        self.card_h = 9 if self.roomy else 7
        away = round(late * self.card_h)
        self.cards = self.moment - self.card_h - (1 if self.roomy else 0) + away
        self.crown = self.corner + (4 if self.roomy else 2)
        self.width = c.w - 2 * self.m + 1
        self.lane = self.width // 6
        self.semi_w = 2 * self.lane - (6 if self.roomy else 2)
        self.low = self.cards - 2  # the trunk above the fighters
        self.semi_h = (5 if self.roomy else 3) + round(late * 4)
        self.semis = self.low - self.semi_h - (1 if self.roomy else 0)
        self.high = self.semis - (2 if self.roomy else 1)  # the trunk above the finalists
        self.cx = c.w // 2

    def fighter(self, slot: str) -> int:
        """Centre column of a fighter."""
        return self.m + "αβγδεζ".index(slot) * self.width // 6 + self.lane // 2

    def semi(self, j: int) -> int:
        return self.cx + (j - 1) * self.width // 3


def draw(c: Canvas, v: View) -> None:
    c.clear(T.bg)
    p = Plan(c, _tilt(v))
    _marquee(c, p, v)
    fighters = v.s.visible(v.now)
    if not fighters:
        _training(c, p, v)
    else:
        _corners(c, p, v)
        _tree(c, p, v)
        if p.cards + p.card_h <= p.moment:
            for concept in fighters:
                _fighter(c, p, concept, v)
        _semis(c, p, v)
        for hit in v.s.flying(v.now, 1.4):
            _strike(c, p, hit, v)
        for concept in v.s.graveyard():
            _shatter(c, p, concept, v.now)
        draw_moment(c, p.m, p.moment, c.w - 2 * p.m, 4 if p.roomy else 3, v, T)
        _pit(c, p, v)
        _knockout(c, p, v)
    _fanfare(c, p, v)
    rules = 0 if p.roomy else 46  # the narrow cabinet lights its rules on the bottom rail
    draw_directives(c, p.m, c.h - 1, c.w - 2 * p.m - rules, v, T)
    if rules:
        centred(c, c.h - 1, T.bg, lambda s: draw_chips(s, 0, 0, rules, v, T), flush_right=c.w - p.m)


def _tilt(v: View) -> float:
    seated = _survivors(v)
    if not seated or any(_advanced(k, v) < 1 for k in seated) or any(not k.fallen(v.now) for k in v.s.graveyard()):
        return 0.0
    ready = max([v.s.round_at if v.s.round_index == 4 else 0.0, *(k.mutated.at for k in seated if k.mutated)])
    return ease((v.now - ready - CLIMB - 0.3) / 0.7)


def _marquee(c: Canvas, p: Plan, v: View) -> None:
    """Round and clock in cabinet letters, the topic under them."""
    s = v.s
    top = 1 if p.roomy else 0
    clock_w = banner_width(v.clock, SMALL)
    draw_banner(c, c.w - p.m - clock_w, top * 2, v.clock, BONE, SMALL)
    number = f"ROUND {s.round_index}" if s.round_index else "READY"
    title = s.round_title
    room = c.w - 2 * p.m - clock_w - 4
    lead = banner_width(number, SMALL)
    whole = lead + 6 + (banner_width(title, SMALL) or 999)
    if title and whole <= room:
        draw_banner(c, p.m, top * 2, number, PINK, SMALL)
        draw_banner(c, p.m + lead + 5, top * 2, title, SUN, SMALL)
    elif title and (banner_width(title, SMALL) or 999) <= room:
        draw_banner(c, p.m, top * 2, title, SUN, SMALL)
    else:
        draw_banner(c, p.m, top * 2, number, SUN, SMALL)
        c.text(p.m + lead + 3, top + 1, fit(title, room - lead - 3), SUN, attr=BOLD)
    y = top + 3
    x = c.text(p.m, y, flags(v), PINK, attr=BOLD) + (2 if flags(v) else 0)
    limit = c.w - p.m - x - (62 if p.roomy else 0)
    c.text(x, y, fit(s.topic, limit), T.text)
    if p.roomy:
        centred(c, y, T.bg, lambda s: draw_chips(s, 0, 0, 58, v, T), flush_right=c.w - p.m)


def _corners(c: Canvas, p: Plan, v: View) -> None:
    w = (c.w - 2 * p.m) // max(1, len(v.s.agents))
    for i, agent in enumerate(v.s.agents.values()):
        x = p.m + i * w
        tx = x + 7 if p.roomy else x
        if p.roomy:
            draw_emblem(c, x, p.corner, agent.id, agent.state, T, v.now, big=False)
        word, detail = doing(agent)
        room = x + w - tx - 2
        end = c.text(tx, p.corner, NAMES[agent.id] if p.roomy else f"{GLYPHS[agent.id]} {NAMES[agent.id]}", T.agents[agent.id][0], attr=BOLD)
        c.text(end + 1, p.corner, fit(word, room - (end - tx) - 1), T.text if agent.working else T.dim)
        lines = (quote(agent.look_up, room),) if agent.kind == "search" else tail(detail, room, 2 if p.roomy else 1)
        for k, line in enumerate(lines):
            c.text(tx, p.corner + 1 + k, line, T.dim)


def _training(c: Canvas, p: Plan, v: View) -> None:
    """Round one: the corners prepare, six unknown challengers wait in the dark."""
    w = (c.w - 2 * p.m) // max(1, len(v.s.agents))
    size = 9 if p.roomy else 5
    y = p.corner + 1
    for i, agent in enumerate(v.s.agents.values()):
        x = p.m + i * w
        draw_emblem(c, x, y, agent.id, agent.state, T, v.now, big=p.roomy)
        word, detail = doing(agent)
        tx, room = x + size + 2, w - size - 4
        end = c.text(tx, y, NAMES[agent.id], T.agents[agent.id][0], attr=BOLD)
        c.text(end + 1, y, word, T.text)
        rows = 9 if p.roomy else 6
        if agent.kind == "search":
            seen = [q for q in reversed(v.s.searches) if q.agent is agent.id][:rows]
            for k, search in enumerate(seen):
                c.text(tx, y + 1 + k, quote(search, room), mix(T.text, T.bg, min(0.6, k * 0.12)))
        else:
            for k, line in enumerate(tail(detail, room, rows)):
                c.text(tx, y + 1 + k, line, T.text)
    top = p.cards + (1 if p.roomy else 2)
    _run(c, [(p.fighter("α"), (top - 2) * 2), (p.fighter("ζ"), (top - 2) * 2)], T.line)
    height = c.h - top - 3
    for i, slot in enumerate("αβγδεζ"):
        x = p.fighter(slot)
        _run(c, [(x, (top - 2) * 2), (x, top * 2)], T.line)
        c.fill(x - p.lane // 2, top, p.lane - 1, height, T.raised)
        glow = 0.35 + 0.35 * max(0.0, sin(v.now * 2.2 - i * 0.9))
        draw_banner(c, x - 3, (top + height // 2) * 2 - 4, "?", mix(T.raised, PINK, glow), BIG)


def _run(c: Canvas, points: list[tuple[int, int]], color: int, share: float = 1.0) -> tuple[int, int]:
    """A heavy right-angled line through pixel points, drawn up to `share` of its length."""
    total = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(points, points[1:], strict=False))
    left = int(total * share)
    x, y = points[0]
    for (ax, ay), (bx, by) in zip(points, points[1:], strict=False):
        sx, sy = (bx > ax) - (bx < ax), (by > ay) - (by < ay)
        for _ in range(abs(bx - ax) + abs(by - ay) + 1):
            if left < 0:
                return x, y
            for dx in (0, 1):
                for dy in (0, 1):
                    c.px(x + dx - 1, y + dy, color)
            if (x, y) == (bx, by):
                break
            x, y, left = x + sx, y + sy, left - 1
    return x, y


def _survivors(v: View) -> list[Concept]:
    """Fighters whose place in the final three has been shown."""
    late = v.s.round_index >= 4
    alive = [k for k in v.s.visible(v.now) if k.alive]
    if len(alive) > 3 and not late:
        return []
    return alive


def _advanced(concept: Concept, v: View) -> float:
    """0..1 along the climb from the floor to the semi-final seat."""
    if concept.mutated:
        return ease((v.now - concept.mutated.at) / CLIMB)
    return ease((v.now - v.s.round_at) / CLIMB) if v.s.round_index >= 4 else 0.0


def _tree(c: Canvas, p: Plan, v: View) -> None:
    low, high = p.low * 2, p.high * 2
    foot, crown = p.cards * 2 - 2, (p.crown + (4 if p.roomy else 1)) * 2
    for slot in "αβγδεζ":
        _run(c, [(p.fighter(slot), foot), (p.fighter(slot), low)], T.line)
    _run(c, [(p.fighter("α"), low), (p.fighter("ζ"), low)], T.line)
    for j in range(3):
        _run(c, [(p.semi(j), low), (p.semi(j), high)], T.line)
    _run(c, [(p.semi(0), high), (p.semi(2), high)], T.line)
    _run(c, [(p.cx, high), (p.cx, crown)], T.line)
    for j, concept in enumerate(_survivors(v)[:3]):
        x, seat = p.fighter(concept.slot), p.semi(j)
        path = [(x, foot), (x, low), (seat, low), (seat, (p.semis + p.semi_h) * 2)]
        if (share := _advanced(concept, v)) > 0:
            _run(c, path, SUN, share)
        if concept.slot == v.s.champion and v.s.crowned_by(v.now):
            climb = ease((v.now - v.s.crowned.at) / CLIMB)
            _run(c, [(seat, p.semis * 2 - 1), (seat, high), (p.cx, high), (p.cx, crown)], SUN, climb)
    if v.s.crowned_by(v.now) and v.now > v.s.crowned.at + CLIMB:
        _winner(c, p, v)


def _winner(c: Canvas, p: Plan, v: View) -> None:
    name = v.s.concepts[v.s.champion].codename
    age = v.now - v.s.crowned.at - CLIMB
    if age < 1.8:
        for i in range(48):
            angle, speed = i * 2.399, 14 + (i * 13) % 30
            px = p.cx + cos(angle) * (24 + speed * age)
            py = p.crown * 2 + 3 + sin(angle) * speed * age * 0.6 + 9 * age * age
            if p.crown * 2 <= py < p.moment * 2:  # it never falls across the words
                c.spark(int(px), int(py), (SUN, PINK, BONE)[i % 3], 1 - age / 1.8)
    font = BIG if (banner_width(name, BIG) or 999) <= c.w - 8 else SMALL
    width = banner_width(name, font)
    if width and width <= c.w - 8 and p.roomy:
        x = p.cx - width // 2
        for i in range((width + 6) * (font.height + 2)):
            c.px(x - 3 + i % (width + 6), p.crown * 2 + i // (width + 6), SUN)
        draw_banner(c, x, p.crown * 2 + 1, name, T.bg, font)
    else:
        label = f"  {fit(name, c.w - 8)}  "
        centre(c, 0, c.w, p.crown, label, T.bg, SUN, BOLD)


def _health(c: Canvas, x: int, y_px: int, w: int, rows: int, concept: Concept, v: View) -> None:
    """Segmented bar: a hit flashes it white, then the lost part burns away."""
    hits = v.s.hits_on(concept.slot, v.now)
    flash = bool(hits) and v.now - hits[-1].lands < 0.14
    level, was = concept.level(v.now), concept.level(v.now - DRAIN)
    for i in range(w):
        if i % 4 == 3:
            continue
        at = (i + 0.5) / w * 100
        color = BONE if flash else (SUN if level >= 35 else PINK) if at <= level else T.damage if at <= was else T.line
        for k in range(rows):
            c.px(x + i, y_px + k, color)


def _fighter(c: Canvas, p: Plan, concept: Concept, v: View) -> None:
    x, w = p.fighter(concept.slot) - p.lane // 2, p.lane - 1
    now = v.now
    if concept.dying(now) > 0.25:
        return
    if _advanced(concept, v) >= 1 and concept in _survivors(v):
        return  # the seat above shows it now
    hits = v.s.hits_on(concept.slot, now)
    fresh = max(0.0, 1 - (now - hits[-1].lands) / 1.5) if hits else 0.0
    ground = mix(T.raised, T.stamp, fresh * 0.6)
    shake = round(2 * sin(now * 60) * max(0.0, fresh * 2 - 1.2))
    x += shake
    c.fill(x, p.cards, w, p.card_h, ground)
    _health(c, x + 1, p.cards * 2 + 1, w - 2, 3 if p.roomy else 2, concept, v)
    y = p.cards + 2
    c.text(x + 1, y, concept.slot, SUN, attr=BOLD)
    lines = wrap(concept.codename, w - 4, 2)
    for k, line in enumerate(lines):
        c.text(x + 3, y + k, line, BONE, attr=BOLD)
    y += len(lines)
    last = p.cards + p.card_h - 1
    level = concept.level(now)
    right(c, x + w - 1, last, str(round(level)), T.damage_text if level < 35 else BONE, attr=BOLD)
    if not p.roomy and hits:  # too narrow for both: the verdict matters more than the pitch
        for k, line in enumerate(wrap(hits[-1].tag.lower(), w - 4, last - y)):
            c.text(x + 3, y + k, line, mix(T.damage_text, BONE, fresh))
        return
    rows = last - y
    for k, line in enumerate(wrap(concept.one_liner, w - 4, max(0, rows))):
        c.text(x + 3, y + k, line, mix(T.dim, BONE, 0.25 + 0.5 * fresh))
    if hits:
        c.text(x + 3, last, fit(hits[-1].tag.lower(), w - 8), mix(T.damage_text, BONE, fresh))


def _semis(c: Canvas, p: Plan, v: View) -> None:
    for j, concept in enumerate(_survivors(v)[:3]):
        if _advanced(concept, v) < 1:
            continue
        x, w = p.semi(j) - p.semi_w // 2, p.semi_w
        champion = concept.slot == v.s.champion and v.s.crowned_by(v.now)
        beaten = v.s.crowned_by(v.now) and not champion
        c.fill(x, p.semis, w, p.semi_h, T.raised)
        _health(c, x + 1, p.semis * 2 + (1 if p.roomy else 0), w - 2, 2 if p.roomy else 1, concept, v)
        y = p.semis + (2 if p.roomy else 1)
        c.text(x + 1, y, concept.slot, SUN, attr=BOLD)
        c.text(x + 3, y, fit(concept.codename, w - 8), T.dim if beaten else BONE, attr=BOLD)
        right(c, x + w - 1, y, str(round(concept.level(v.now))), BONE, attr=BOLD)
        if v.s.votes:
            draw_places(c, x + 3, y + 1, concept.slot, v, T)
        elif concept.mutations:
            c.text(x + 3, y + 1, fit(concept.mutations[-1], w - 4), SUN)
        rows = p.semis + p.semi_h - y - 2
        lines = wrap(concept.one_liner, w - 4, min(rows, 4 if p.roomy else 3))
        for k, line in enumerate(lines):
            c.text(x + 3, y + 2 + k, line, T.dim if beaten else mix(T.dim, BONE, 0.5))
        if concept.mutations and v.s.votes and rows - len(lines) > 0:
            for k, line in enumerate(wrap("Now: " + concept.mutations[-1], w - 4, rows - len(lines))):
                c.text(x + 3, y + 2 + len(lines) + k, line, mix(SUN, T.raised, 0.4) if beaten else SUN)


def _strike(c: Canvas, p: Plan, hit: Hit, v: View) -> None:
    """The attack races down the bracket like a light cycle, lands, and the damage pops out of the card."""
    if hit.agent not in v.s.agents:
        return
    now, order = v.now, list(v.s.agents).index(hit.agent)
    main, light = T.agents[hit.agent]
    start = p.m + order * ((c.w - 2 * p.m) // len(v.s.agents)) + 3
    end = p.fighter(hit.slot)
    path = [(start, (p.corner + 3) * 2), (start, p.low * 2), (end, p.low * 2), (end, p.cards * 2 - 1)]
    age = now - hit.lands
    if age < 0:
        x, y = _run(c, path, main, (now - hit.at) / TRAVEL)
        for dx in range(-2, 2):
            for dy in range(-1, 3):
                c.px(x + dx, y + dy, 0xFFFFFF if dy in (0, 1) and dx in (-1, 0) else light)
        return
    if age < 0.35:
        _run(c, path, mix(main, T.bg, age / 0.35))
    if age < 1.3:
        number = f"-{hit.before - hit.after}"
        width = banner_width(number, SMALL)
        rise = int(ease(age / 0.4) * 5)
        seed = sum(map(ord, hit.id))
        for i in range(20):
            angle = -0.2 - (seed + i * 2.399) % 2.7
            speed = 10 + (i * 11 + seed) % 22
            px, py = end + cos(angle) * speed * age, p.cards * 2 + sin(angle) * speed * age + 26 * age * age
            c.spark(int(px), int(py), (SUN, light, 0xFFFFFF)[i % 3], max(0.0, 1 - age / 1.0))
    _shout(c, p, hit.tag, age, PINK)
    if age < 1.3:
        draw_banner(c, max(1, end - width // 2), p.cards * 2 - 5 - rise, number, T.damage_text, SMALL)


def _shout(c: Canvas, p: Plan, words: str, age: float, color: int) -> None:
    """A verdict in cabinet letters across the empty part of the tree."""
    if age > 1.3:
        return
    font = BIG if (banner_width(words, BIG) or 999) < c.w - 20 and p.roomy else SMALL
    width = banner_width(words, font)
    if width is None or width > c.w - 4:
        return
    y = (p.semis if p.roomy else p.semis - 1) * 2
    c.fill(p.cx - width // 2 - 3, y // 2, width + 6, font.rows + 1, T.bg)
    draw_banner(c, p.cx - width // 2, y + 1, words, 0xFFFFFF if age < 0.08 else color, font)


def _clearing(c: Canvas, p: Plan, x: int, w: int, h: int) -> None:
    """Room in the tree for large letters, without touching the corners above it."""
    top = max(p.crown, p.semis - (3 if p.roomy else 2))
    c.fill(x, top, w, h, T.bg)


def _knockout(c: Canvas, p: Plan, v: View) -> None:
    for concept in v.s.graveyard():
        age = v.now - concept.killed_at
        if not 0 <= age < 1.3:
            continue
        scale = 2 if p.roomy else 1
        width = banner_width("K.O.", BIG, scale)
        x, y = p.cx - width // 2, (p.semis - (2 if p.roomy else 1)) * 2 + round(3 * sin(age * 60) * max(0, 0.3 - age))
        _clearing(c, p, x - 4, width + 8, BIG.rows * scale + 2)
        draw_banner(c, x, y + scale, "K.O.", 0x8C1250, BIG, scale)
        draw_banner(c, x, y, "K.O.", 0xFFFFFF if age < 0.1 else SUN, BIG, scale)


def _shatter(c: Canvas, p: Plan, concept: Concept, now: float) -> None:
    """The card's own letters come loose and fall into the pit."""
    age = now - concept.killed_at - 0.42
    if not 0 <= age < 1.3:
        return
    x = p.fighter(concept.slot) - p.lane // 2 + 3
    w = p.lane - 5
    rows = (*wrap(concept.codename, w, 2), *wrap(concept.one_liner, w, 4))
    for r, line in enumerate(rows):
        for i, char in enumerate(line):
            if char == " ":
                continue
            seed = (r * 31 + i * 17) % 23
            fall = 20 * max(0.0, age - seed / 60) ** 2
            py = p.cards + 2 + r + fall
            px = x + i + (seed - 11) * age * 0.35
            if py < p.pit + 3:
                c.text(int(px), int(py), char, mix(BONE if r < 2 else T.dim, PINK, age), attr=BOLD if r < 2 else 0)


def _pit(c: Canvas, p: Plan, v: View) -> None:
    """The fallen lie where they fell, with the reason."""
    fallen = [k for k in v.s.graveyard() if k.fallen(v.now)]
    rows = 4 if p.roomy else 3
    c.fill(0, p.pit, c.w, rows, PIT)
    for x in range(c.w):  # a ragged edge
        if (x * 7 + x // 3) % 5 < 3:
            c.px(x, p.pit * 2, T.bg)
    if not fallen:
        return
    for concept in fallen:
        x = p.fighter(concept.slot) - p.lane // 2 + 1
        w = p.lane - 2
        c.text(x, p.pit + 1, fit(f"{concept.slot} {concept.codename}", w), T.dim, attr=STRIKE)
        for k, line in enumerate(wrap(concept.reason, w, rows - 2)):
            c.text(x, p.pit + 2 + k, line, mix(T.dim, PIT, 0.35))


def _fanfare(c: Canvas, p: Plan, v: View) -> None:
    """Each round is announced once, in the empty middle of the tree."""
    age = v.now - v.s.round_at
    if v.s.round_index not in (2, 3) or not 0 <= age < 1.6:
        return
    words = f"ROUND {v.s.round_index}"
    scale = 2 if p.roomy else 1
    width = banner_width(words, BIG, scale)
    x, y = p.cx - width // 2, (p.semis - (2 if p.roomy else 1)) * 2
    shown = int(ease(age / 0.35) * width)
    _clearing(c, p, x - 4, width + 8, BIG.rows * scale + 2)
    draw_banner(c, x, y, words, lambda px, _py: SUN if px < shown else None, BIG, scale)
