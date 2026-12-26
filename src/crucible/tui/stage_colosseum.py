"""Colosseum: an arcade cabinet. Fighters stand at the bottom, winners climb the tree, losers drop in the pit."""

from __future__ import annotations

from math import cos, sin

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, STRIKE, Canvas, faded, legible, mix
from .colosseum_end import MARGIN, draw_glory, draw_pit, lanes
from .icons import WIDTH, draw_emblem
from .lettering import BIG, SMALL, banner_width, draw_banner
from .state import DRAIN, TRAVEL, Concept, Hit, ease
from .text import fit, tail, wrap
from .theme import THEMES, View
from .widgets import (
    agent_name,
    centred,
    doing,
    draw_chips,
    draw_directives,
    draw_moment,
    draw_pitch,
    draw_places,
    flags,
    mood,
    quote,
    rebuilt,
    right,
    versioned,
)

T = THEMES[ArenaMode.COLOSSEUM]
SUN, PINK, BONE = T.accent, 0xFF2E88, T.text
CLIMB = 0.9  # seconds a winner's line needs to light up
REBUILD = 2.6  # seconds a survivor spends on the floor being rebuilt before it climbs


def moving(v: View) -> bool:
    working = any(a.working for a in v.s.agents.values())
    return working and not v.s.finished or v.now < v.s.busy_until


class Plan:
    """Where things stand for one screen size. Rows are cells unless the name says px."""

    def __init__(self, c: Canvas, late: float = 0.0, seats: int = 6):
        """`late` 0..1: once the final three are seated the view tilts up and the floor leaves the screen."""
        self.roomy = c.w >= 130 and c.h >= 36
        self.m = MARGIN
        self.corner = 6 if self.roomy else 4  # agents
        self.pit = c.h - (6 if self.roomy else 4)
        # The bracket needs 41 rows to stay clear of the corners. What is missing comes off the seats first.
        short = max(0, 41 - c.h) if self.roomy else 0
        off = [min(2, short), min(2, max(0, short - 2)), min(1, max(0, short - 4))]
        self.moment = self.pit - (5 - off[2] if self.roomy else 4)
        self.card_h = 9 - off[1] if self.roomy else 7
        away = round(late * self.card_h)
        self.cards = self.moment - self.card_h - (1 if self.roomy else 0) + away
        self.crown = self.corner + (4 if self.roomy else 2)
        self.slots = "αβγδεζ"[:seats]
        self.finals = range(seats // 2)
        self.lane = (c.w - 2 * self.m + 1) // seats
        self.left = (c.w + 1 - seats * self.lane) // 2  # what does not divide evenly goes to the margins
        self.semi_w = 2 * self.lane - (6 if self.roomy else 2)
        self.low = self.cards - 2  # the trunk above the fighters
        self.semi_h = (5 - off[0] if self.roomy else 3) + round(late * 4)
        self.semis = self.low - self.semi_h - (1 if self.roomy else 0)
        self.high = self.semis - (2 if self.roomy else 1)  # the trunk above the finalists
        self.cx = c.w // 2

    def fighter(self, slot: str) -> int:
        """Centre column of a fighter."""
        return self.left + "αβγδεζ".index(slot) * self.lane + self.lane // 2

    def semi(self, j: int) -> int:
        return self.cx + (2 * j - self.finals[-1]) * self.lane


def draw(c: Canvas, v: View) -> None:
    c.clear(T.bg)
    if v.s.crowned_by(v.now) and v.now >= v.s.crowned.at + CLIMB:
        draw_glory(c, v, v.now - v.s.crowned.at - CLIMB)
        return
    p = Plan(c, _tilt(v), lanes(v))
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
            _shatter(c, p, concept, v)
        draw_moment(c, p.m, p.moment, c.w - 2 * p.m, 4 if p.roomy else 3, v, T)
        draw_pit(c, p.pit, 4 if p.roomy else 3, p.left, p.lane, v)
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
    return ease((v.now - ready - REBUILD - CLIMB - 0.3) / 0.7)


def _marquee(c: Canvas, p: Plan, v: View) -> None:
    """Round and clock in cabinet letters, the topic under them."""
    s = v.s
    top = 1 if p.roomy else 0
    right(c, c.w - p.m, top, v.clock, BONE, attr=BOLD)
    number = f"ROUND {s.round_index}" if s.round_index else "READY"
    title = s.round_title
    room = c.w - 2 * p.m - 9
    lead = banner_width(number, SMALL)
    draw_banner(c, p.m, top * 2, number, PINK, SMALL)
    if title and lead + 5 + (banner_width(title, SMALL) or 999) <= room:
        draw_banner(c, p.m + lead + 5, top * 2, title, SUN, SMALL)
    else:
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
        tx = x + WIDTH[False] + 2 if p.roomy else x
        if p.roomy:
            draw_emblem(c, x, p.corner, agent.id, mood(agent, v), T, v.now, big=False)
        word, detail, lit = doing(agent, v)
        room = x + w - tx - 2
        row = p.corner
        if p.roomy:
            versioned(c, tx, row, room, agent, T)
            row += 1
            c.text(tx, row, fit(word, room), T.text if lit else T.dim)
        else:
            end = agent_name(c, tx, row, agent.id, T)
            c.text(end + 1, row, fit(word, room - (end - tx) - 1), T.text if lit else T.dim)
        line = quote(agent.look_up, room) if agent.kind == "search" and detail else "".join(tail(detail, room, 1))
        c.text(tx, row + 1, line, T.dim)


def _training(c: Canvas, p: Plan, v: View) -> None:
    """Round one: the corners prepare, six unknown challengers wait in the dark."""
    w = (c.w - 2 * p.m) // max(1, len(v.s.agents))
    size = WIDTH[p.roomy]
    y = p.corner + 1
    for i, agent in enumerate(v.s.agents.values()):
        x = p.m + i * w
        draw_emblem(c, x, y, agent.id, agent.state, T, v.now, big=p.roomy)
        word, detail, _ = doing(agent, v)
        tx, room = x + size + 2, w - size - 4
        versioned(c, tx, y, room, agent, T)
        c.text(tx, y + 1, word, T.text)
        rows = 8 if p.roomy else 5
        if agent.kind == "search":
            seen = [q for q in reversed(v.s.searches) if q.agent is agent.id][:rows]
            for k, search in enumerate(seen):
                c.text(tx, y + 2 + k, quote(search, room), faded(T.text, T.bg, min(0.6, k * 0.12)))
        else:
            for k, line in enumerate(tail(detail, room, rows)):
                c.text(tx, y + 2 + k, line, T.text)
    top = p.cards + (1 if p.roomy else 2)
    _run(c, [(p.fighter("α"), (top - 2) * 2), (p.fighter(p.slots[-1]), (top - 2) * 2)], T.line)
    height = c.h - top - 3
    for i, slot in enumerate(p.slots):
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
    if len(alive) > lanes(v) // 2 and not late:
        return []
    return alive


def _advanced(concept: Concept, v: View) -> float:
    """0..1 along the climb from the floor to the semi-final seat."""
    if concept.mutated:
        return ease((v.now - concept.mutated.at - REBUILD) / CLIMB)
    return ease((v.now - v.s.round_at) / CLIMB) if v.s.round_index >= 4 else 0.0


def _tree(c: Canvas, p: Plan, v: View) -> None:
    low, high = p.low * 2, p.high * 2
    foot, crown = p.cards * 2 - 2, (p.crown + (4 if p.roomy else 1)) * 2
    for slot in p.slots:
        _run(c, [(p.fighter(slot), foot), (p.fighter(slot), low)], T.line)
    _run(c, [(p.fighter(p.slots[0]), low), (p.fighter(p.slots[-1]), low)], T.line)
    for j in p.finals:
        _run(c, [(p.semi(j), low), (p.semi(j), high)], T.line)
    _run(c, [(p.semi(0), high), (p.semi(p.finals[-1]), high)], T.line)
    _run(c, [(p.cx, high), (p.cx, crown)], T.line)
    for j, concept in enumerate(_survivors(v)[:3]):
        x, seat = p.fighter(concept.slot), p.semi(j)
        path = [(x, foot), (x, low), (seat, low), (seat, (p.semis + p.semi_h) * 2)]
        if (share := _advanced(concept, v)) > 0:
            _run(c, path, SUN, share)
        if concept.slot == v.s.champion and v.s.crowned_by(v.now):
            climb = ease((v.now - v.s.crowned.at) / CLIMB)
            _run(c, [(seat, p.semis * 2 - 1), (seat, high), (p.cx, high), (p.cx, crown)], SUN, climb)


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
    dying = concept.dying(now) > 0
    ground = mix(T.raised, T.stamp, fresh * 0.6)
    if hits and now - hits[-1].lands < 0.25:
        x += round(2 * sin(now * 60))
    c.fill(x, p.cards, w, p.card_h, ground)
    level = concept.level(now)
    score, ink = str(round(level)), legible(T.damage_text if level < 35 else BONE, ground, 4.5)
    last = p.cards + p.card_h - 1
    if p.roomy:
        _health(c, x + 1, p.cards * 2 + 1, w - 2, 3, concept, v)
        right(c, x + w - 1, last, score, ink, attr=BOLD)
    else:  # the score shares the bar's row, so the card can keep its pitch
        _health(c, x + 1, p.cards * 2, w - 6, 2, concept, v)
        right(c, x + w - 1, p.cards, score, ink, attr=BOLD)
    y = p.cards + (2 if p.roomy else 1)
    c.text(x + 1, y, concept.slot, SUN, attr=BOLD)
    lines = wrap(concept.called(v.now), w - 4, 2)
    for k, line in enumerate(lines):
        c.text(x + 3, y + k, line, BONE, attr=BOLD | (STRIKE if dying else 0))
    y += len(lines)
    draw_pitch(c, x + 3, y, w - 4, last - y, concept, v, T, legible(mix(T.dim, BONE, 0.25 + 0.5 * fresh), ground, 4.5))
    if concept.mutated and concept.mutated.at <= now:
        c.text(x + 3, last, rebuilt(concept), SUN, attr=BOLD)
    elif hits:
        c.text(x + 3, last, fit(hits[-1].tag, w - 4 - (4 if p.roomy else 0)), legible(T.damage_text, ground, 4.5))


def _semis(c: Canvas, p: Plan, v: View) -> None:
    for j, concept in enumerate(_survivors(v)[:3]):
        if _advanced(concept, v) < 1:
            continue
        x, w = p.semi(j) - p.semi_w // 2, p.semi_w
        c.fill(x, p.semis, w, p.semi_h, T.raised)
        _health(c, x + 1, p.semis * 2 + (1 if p.roomy else 0), w - 2, 2 if p.roomy else 1, concept, v)
        y = p.semis + (2 if p.roomy else 1)
        c.text(x + 1, y, concept.slot, SUN, attr=BOLD)
        c.text(x + 3, y, fit(concept.called(v.now), w - 8), BONE, attr=BOLD)
        right(c, x + w - 1, y, str(round(concept.level(v.now))), BONE, attr=BOLD)
        if v.s.votes:
            draw_places(c, x + 3, y + 1, concept.slot, v, T)
        else:
            c.text(x + 3, y + 1, rebuilt(concept) if concept.mutated else "Unchanged", SUN)
        rows = p.semis + p.semi_h - y - 2
        lines = wrap(concept.one_liner, w - 4, min(rows, 4 if p.roomy else 3))
        for k, line in enumerate(lines):
            c.text(x + 3, y + 2 + k, line, mix(T.dim, BONE, 0.5))
        for k, line in enumerate(wrap(concept.amendment, w - 4, max(0, rows - len(lines)))):
            c.text(x + 3, y + 2 + len(lines) + k, line, SUN)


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
        rise = int(ease(age / 0.4) * 2)
        seed = sum(map(ord, hit.id))
        for i in range(20):
            angle = -0.2 - (seed + i * 2.399) % 2.7
            speed = 10 + (i * 11 + seed) % 22
            px, py = end + cos(angle) * speed * age, p.cards * 2 + sin(angle) * speed * age + 26 * age * age
            c.spark(int(px), int(py), (SUN, light, 0xFFFFFF)[i % 3], max(0.0, 1 - age / 1.0))
    _shout(c, p, hit.tag.upper(), age, PINK)
    if age < 1.3:
        draw_banner(c, max(1, end - width // 2), p.cards * 2 - 4 - rise, number, T.damage_text, SMALL)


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


def _shatter(c: Canvas, p: Plan, concept: Concept, v: View) -> None:
    """The card's own letters come loose and fall into the pit."""
    age = v.now - concept.killed_at - 0.42
    if not 0 <= age < 1.3:
        return
    x = p.fighter(concept.slot) - p.lane // 2 + 3
    w = p.lane - 5
    rows = (*wrap(concept.called(v.now), w, 2), *wrap(concept.one_liner, w, 4))
    for r, line in enumerate(rows):
        for i, char in enumerate(line):
            if char == " ":
                continue
            seed = (r * 31 + i * 17) % 23
            fall = 20 * max(0.0, age - seed / 60) ** 2
            py = p.cards + 2 + r + fall
            px = x + i + (seed - 11) * age * 0.35
            if py < p.moment or p.pit - 1 <= py < p.pit + 1:  # never across the words
                c.text(int(px), int(py), char, mix(BONE if r < 2 else T.dim, PINK, age), attr=BOLD if r < 2 else 0)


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
