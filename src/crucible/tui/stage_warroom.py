"""War room: a foundry table. Three burners feed one melt; six ideas sit around it."""

from __future__ import annotations

from math import cos, sin

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, STRIKE, Canvas, mix
from .icons import draw_emblem
from .lettering import BIG, SMALL, banner_width, draw_banner
from .melt import draw_melt
from .state import DRAIN, TRAVEL, Concept, Hit, ease
from .text import cells, fit, tail, wrap
from .theme import NAMES, THEMES, View
from .widgets import (
    bar,
    doing,
    draw_chips,
    draw_directives,
    draw_moment,
    draw_places,
    draw_scout,
    flags,
    quote,
    right,
    tag_words,
)

T = THEMES[ArenaMode.WARROOM]


def moving(v: View) -> bool:
    return not v.s.finished or v.now < v.s.busy_until


def draw(c: Canvas, v: View) -> None:
    c.clear(T.bg)
    roomy = c.w >= 130 and c.h >= 36
    m = 3 if roomy else 1
    y = 1 if roomy else 0
    _header(c, m, y, v)
    draw_chips(c, m, y + 1, c.w - 2 * m, v, T)
    y += 3
    rows = 5 if roomy else 3
    ports = _pods(c, m, y, v, roomy)
    y += rows + 1
    foot = c.h - (7 if roomy else 6)
    if v.s.visible(v.now):
        _table(c, m, y, foot - y, v, ports)
        draw_moment(c, m, foot, c.w - 2 * m, 4 if roomy else 3, v, T)
        draw_scout(c, m, c.h - 2, c.w - 2 * m, v, T)
    else:
        _scouting(c, m, y, c.h - 1 - y, v, ports)
    draw_directives(c, m, c.h - 1, c.w - 2 * m, v, T)


def _header(c: Canvas, m: int, y: int, v: View) -> None:
    s = v.s
    x = right(c, c.w - m, y, v.clock, T.text) - 3
    for i in range(5, 0, -1):
        x -= 3
        c.text(x, y, "━━", T.accent if i <= s.round_index else T.line)
    x = right(c, x - 1, y, s.round_title, T.text, attr=BOLD) - 3
    if s.round_index and c.w >= 130:
        x = right(c, x + 1, y, f"round {s.round_index} of 5", T.dim) - 2
    if words := flags(v):
        x = right(c, x, y, words, T.accent) - 2
    start = c.text(m, y, "crucible", T.accent, attr=BOLD) + 2
    c.text(start, y, fit(s.topic, x - start - 1), T.text)


def _side(c: Canvas) -> int:
    return min(50, max(32, int(c.w * 0.285)))


def _lanes(c: Canvas, m: int, side: int) -> list[tuple[int, int]]:
    """(x, width) of the three columns: the outer two stand exactly over the cards."""
    inner = c.w - 2 * (m + side)
    inset = 6 if inner > 50 else 2
    return [(m, side), (m + side + inset, inner - inset - 2), (c.w - m - side, side)]


def _pods(c: Canvas, m: int, y: int, v: View, roomy: bool) -> list[tuple[int, int]]:
    """Three seats across the top. Returns the pixel each one's beam leaves from."""
    ports = []
    side = _side(c)
    lanes = _lanes(c, m, side)
    size, rows = (9, 5) if roomy else (5, 3)
    for agent, (x, w) in zip(v.s.agents.values(), lanes, strict=False):
        draw_emblem(c, x, y, agent.id, agent.state, T, v.now, big=roomy)
        tx, room = x + size + 2, w - size - 2
        top = y + (1 if roomy else 0)
        word, detail = doing(agent)
        end = c.text(tx, top, NAMES[agent.id], T.agents[agent.id][0], attr=BOLD)
        c.text(end + 1, top, fit(word, room - (end - tx) - 1), T.text if agent.working else T.dim)
        lines = (quote(agent.look_up, room),) if agent.kind == "search" else tail(detail, room, rows - 1 - roomy)
        for k, line in enumerate(lines):
            c.text(tx, top + 1 + k, line, T.dim)
        ports.append((x + size // 2, (y + rows) * 2))
    return ports


def _burners(v: View) -> list:
    now = v.now
    boost = {h.agent: 0.6 * max(0.0, 1 - abs(now - h.at - TRAVEL / 2) / 0.8) for h in v.s.flying(now)}
    return [(T.agents[a.id], min(1.4, a.energy(now) + boost.get(a.id, 0))) for a in v.s.agents.values()]


def _scouting(c: Canvas, m: int, y: int, h: int, v: View, ports) -> None:
    """Round one: what each model finds is ore, sinking into one wide pool."""
    lanes = min(6, h // 3)
    draw_melt(c, m, y + lanes - 1, c.w - 2 * m, h - lanes + 1, v.now, T.bg, _burners(v))
    for agent, (x, w) in zip(v.s.agents.values(), _lanes(c, m, _side(c)), strict=False):
        found = [q for q in reversed(v.s.searches) if q.agent is agent.id][1 if agent.kind == "search" else 0 :]
        inset = 11 if c.w >= 130 else 7
        for k, search in enumerate(found[:lanes]):
            c.text(x + inset, y + k, quote(search, w - inset), mix(T.dim, T.bg, k / lanes * 0.6))


def _table(c: Canvas, m: int, y: int, h: int, v: View, ports) -> None:
    now = v.now
    side = _side(c)
    pool = (m + side + 2, y, c.w - 2 * (m + side + 2), h)
    card_h = h // 3
    seats = {}
    for i, slot in enumerate("αβγδεζ"):
        seats[slot] = (m if i < 3 else c.w - m - side, y + (i % 3) * card_h, side, card_h)
    splashes = []
    for hit in v.s.flying(now, 1.6):
        side_x = -0.55 if "αβγδεζ".index(hit.slot) < 3 else 0.55
        splashes.append((side_x, 0.0, now - hit.at - TRAVEL * 0.6))
    for concept in v.s.graveyard():
        if concept.killed_at + 1.0 <= now < concept.killed_at + 3:
            splashes.append((0.0, 0.0, now - concept.killed_at - 1.0))
    crowned = ease((now - v.s.crowned.at) / 1.5) if v.s.crowned_by(now) else 0.0
    draw_melt(c, *pool, now, T.bg, _burners(v), splashes, crowned)
    if crowned:
        _pour(c, pool, v)
    for hit in v.s.flying(now):
        if hit.agent in v.s.agents:
            _beam(c, hit, now, ports[list(v.s.agents).index(hit.agent)], seats, pool)
    for concept in v.s.visible(now):
        _card(c, seats[concept.slot], concept, v)
    for concept in v.s.graveyard():
        _sink(c, seats[concept.slot], pool, concept, now)
    for hit in v.s.flying(now):
        _sparks(c, seats[hit.slot], hit, now)


def _pour(c: Canvas, pool, v: View) -> None:
    x, y, w, h = pool
    name = v.s.concepts[v.s.champion].codename
    font = BIG if (banner_width(name, BIG) or 999) <= w else SMALL
    width = banner_width(name, font)
    if width is None or width > w:
        name = fit(name, w - 6)
        left = x + (w - cells(name)) // 2
        _ingot(c, left - 3, (y + h // 2) * 2 - 2, cells(name) + 6, 6)
        c.text(left, y + h // 2, name, 0x2A1A05, 0xE8B048, BOLD)
        return
    left, top = x + (w - width) // 2, (y + h // 2) * 2 - font.height // 2
    _ingot(c, left - 3, top - 3, width + 6, font.height + 6)
    draw_banner(c, left, top, name, 0x2A1A05, font)


def _ingot(c: Canvas, x: int, y: int, w: int, h: int) -> None:
    """A bar of poured metal, in pixels: lit along the top, dark along the foot."""
    for j in range(h):
        shade = 0xFFE9B0 if j == 0 else 0x9A6414 if j == h - 1 else 0xE8B048
        for i in range(w):
            c.px(x + i, y + j, shade)


def _card(c: Canvas, seat, concept: Concept, v: View) -> None:
    x, y, w, h = seat
    now, s = v.now, v.s
    if concept.fallen(now):
        c.text(x + 2, y + 1, concept.slot, T.dim)
        c.text(x + 4, y + 1, fit(concept.codename, w - 6), T.dim, attr=STRIKE)
        for k, line in enumerate(wrap(concept.reason, w - 6, 2 if h > 5 else 1)):
            c.text(x + 4, y + 2 + k, line, mix(T.dim, T.bg, 0.25))
        return
    hits = s.hits_on(concept.slot, now)
    fresh = max(0.0, 1 - (now - hits[-1].lands) / 1.6) if hits else 0.0
    champion = s.champion == concept.slot and s.crowned_by(now)
    ground = mix(0x2B2417 if champion else T.raised, T.damage, fresh * 0.4)
    c.fill(x, y + 1, w, h - 2, ground)
    level, was = concept.level(now), concept.level(now - DRAIN)
    for i in range(w):  # half-row lips give the card padding without spending whole rows
        c.px(x + i, y * 2 + 1, ground)
        foot = ground
        if h <= 5:  # no room for a bar of its own, so the lower lip is the bar
            at = (i + 0.5) / w * 100
            foot = T.accent if at <= level else T.damage if at <= was else T.line
        c.px(x + i, (y + h - 1) * 2, foot)
    dying = concept.dying(now)
    ink = mix(T.text, T.damage, min(1.0, dying * 3)) if dying else T.text
    strike = STRIKE if dying else 0
    c.text(x + 2, y + 1, concept.slot, T.dim if dying else T.accent, attr=BOLD)
    name = fit(concept.codename, w - 6 - 4)
    for i, char in enumerate(name):
        if not _gone(dying, i, len(name), x < c.w // 2):
            c.text(x + 4 + cells(name[:i]), y + 1, char, ink, attr=BOLD | strike)
    if not dying:
        right(c, x + w - 2, y + 1, str(round(level)), T.damage if level < 45 else T.text, attr=BOLD)
    text_rows = h - 5 if h > 5 else h - 3
    for k, line in enumerate(wrap(concept.one_liner, w - 6, text_rows)):
        c.text(x + 4, y + 2 + k, line, mix(T.dim, ground, dying))
    if h > 5:
        bar(c, x + 4, y + h - 3, w - 6, level, was, T.accent, T.damage, T.line)
        _marks(c, x + 4, y + h - 2, w - 6, concept, v, hits, fresh)
    elif fresh:
        c.fill(x, y + h - 2, w, 1, ground)
        c.text(x + 4, y + h - 2, f" {hits[-1].tag} ", 0xFFFFFF, T.stamp, BOLD)


def _marks(c: Canvas, x: int, y: int, w: int, concept: Concept, v: View, hits: list[Hit], fresh: float) -> None:
    """The last row of a card: what it has been through."""
    if fresh:
        c.text(x, y, f" {hits[-1].tag} ", 0xFFFFFF, T.stamp, BOLD)
        right(c, x + w, y, f"−{hits[-1].before - hits[-1].after}", T.damage, attr=BOLD)
        return
    if v.s.votes and concept.alive:
        draw_places(c, x, y, concept.slot, v, T)
        return
    if concept.mutated and concept.mutated.at <= v.now and concept.mutations:
        c.text(x, y, fit("now: " + concept.mutations[-1], w), T.accent)
        return
    words = list(dict.fromkeys(tag_words(h) for h in hits))
    c.text(x, y, fit(", ".join(words), w), T.damage)


def _path(k: float, a, b, cx: float) -> tuple[float, float]:
    """Out of the burner, across the melt, into the card."""
    u = 1 - k
    px = u**3 * a[0] + 3 * u * u * k * cx + 3 * u * k * k * cx + k**3 * b[0]
    py = a[1] + (b[1] - a[1]) * (3 * k * k - 2 * k**3)
    return px, py


def _beam(c: Canvas, hit: Hit, now: float, port, seats, pool) -> None:
    head = (now - hit.at) / TRAVEL
    main, light = T.agents[hit.agent]
    x, y, w, h = seats[hit.slot]
    left = x < c.w // 2
    end = (x + w if left else x - 1, y * 2 + h)
    cx = pool[0] + pool[2] / 2
    steps = 150
    for i in range(steps):
        k = i / steps
        behind = head - k
        if behind < 0 or behind > 0.85:
            continue
        px, py = _path(k, port, end, cx)
        glow = 1 - behind / 0.85
        color = 0xFFFFFF if behind < 0.05 else mix(main, light, glow)
        c.px(int(px), int(py), color, 0.15 + 0.85 * glow**1.5)
        if behind < 0.22:
            c.px(int(px), int(py) + 1, light, glow * 0.8)


def _sparks(c: Canvas, seat, hit: Hit, now: float) -> None:
    age = now - hit.lands
    if not 0 <= age < 1.1:
        return
    x, y, w, h = seat
    out = 1 if x < c.w // 2 else -1
    ox, oy = (x + w if out > 0 else x - 1), y * 2 + h
    light = T.agents[hit.agent][1]
    seed = sum(map(ord, hit.id))
    for i in range(22):
        angle = (seed * 0.7 + i * 2.399) % 2.6 - 1.3
        speed = 9 + (i * 7 + seed) % 17
        px = ox + out * cos(angle) * speed * age
        py = oy + sin(angle) * speed * age + 16 * age * age
        c.spark(int(px), int(py), mix(0xFFFFFF if i % 3 else T.damage, light, age), max(0.0, 1 - age / 1.1))


def _gone(dying: float, i: int, n: int, leftwards: bool) -> float:
    """How far letter i of a dying name has travelled, 0..1. The one nearest the melt goes first."""
    order = n - 1 - i if leftwards else i
    return min(1.0, max(0.0, (dying - 0.3 - order * 0.35 / max(1, n)) / 0.35))


def _sink(c: Canvas, seat, pool, concept: Concept, now: float) -> None:
    """The struck-out name drifts off its card and into the melt."""
    k = concept.dying(now)
    if not 0.3 < k < 1.0:
        return
    x, y, w, h = seat
    tx, ty = pool[0] + pool[2] / 2, pool[1] + pool[3] / 2
    letters = fit(concept.codename, w - 10)
    for i, char in enumerate(letters):
        own = _gone(k, i, len(letters), x < c.w // 2)
        go = own * own
        if 0 < own < 1 and char != " ":
            px, py = x + 4 + i, y + 1
            c.text(int(px + (tx - px) * go), int(py + (ty - py) * go**1.5), char, mix(T.damage, 0xFFF3DC, own), attr=BOLD)
