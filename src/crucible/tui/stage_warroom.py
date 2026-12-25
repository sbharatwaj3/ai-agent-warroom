"""War room: a foundry table. Three burners feed one melt; six ideas sit around it."""

from __future__ import annotations

from math import cos, sin

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, STRIKE, Canvas, faded, legible, mix
from .icons import WIDTH, draw_emblem
from .melt import draw_melt
from .state import DRAIN, KILL_TIME, TRAVEL, Concept, Hit, ease
from .text import fit, tail, wrap
from .theme import THEMES, View
from .warroom_end import casting, draw_casting, draw_ingot
from .widgets import (
    GAVE_UP,
    bar,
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

T = THEMES[ArenaMode.WARROOM]
GRIP = 0.6  # seconds a condemned card stays put, struck through, before it is pulled
SWALLOWED = 1.45  # when the melt closes over it


def moving(v: View) -> bool:
    return not v.s.finished or v.now < v.s.busy_until


def draw(c: Canvas, v: View) -> None:
    c.clear(T.bg)
    roomy = c.w >= 130 and c.h >= 36
    m = 3 if roomy else 1
    y = _header(c, m, v, roomy)
    if casting(v) > 0:
        draw_casting(c, m, y + (1 if roomy else 0), v, roomy, _pool(c, m, y + (7 if roomy else 3), _foot(c, roomy)))
        draw_directives(c, m, c.h - 2, c.w - 2 * m, v, T)
        return
    y += 1 if roomy else 0
    ports = _pods(c, m, y, v, roomy)
    y += 6 if roomy else 3
    if v.s.visible(v.now):
        foot = _foot(c, roomy)
        _table(c, m, y, foot - y, v, ports)
        draw_moment(c, m, foot, c.w - 2 * m, 5 if roomy else 3, v, T)
    else:
        _scouting(c, m, y + (0 if roomy else 1), c.h - 2 - y, v, ports)
    draw_directives(c, m, c.h - 2, c.w - 2 * m, v, T)


def _foot(c: Canvas, roomy: bool) -> int:
    """First row under the table."""
    return c.h - (8 if roomy else 5)


def _header(c: Canvas, m: int, v: View, roomy: bool) -> int:
    """Name, topic, round and clock; at 100 columns the topic gets a row of its own. Returns the next row."""
    s, y = v.s, 1 if roomy else 0
    x = right(c, c.w - m, y, v.clock, T.text) - 3
    for i in range(5, 0, -1):
        x -= 3
        c.text(x, y, "━━", T.accent if i <= s.round_index else T.line)
    x = right(c, x - 1, y, s.round_title, T.text, attr=BOLD) - 3
    if s.round_index and roomy:
        x = right(c, x + 1, y, f"round {s.round_index} of 5", T.dim) - 2
    if words := flags(v):
        x = right(c, x, y, words, T.accent) - 2
    start = c.text(m, y, "crucible", T.accent, attr=BOLD) + 2
    if roomy:
        c.text(start, y, fit(s.topic, x - start - 1), T.text)
        draw_chips(c, m, y + 1, c.w - 2 * m, v, T)
        return y + 2
    draw_chips(c, start, y, x - start, v, T)
    c.text(m, y + 1, fit(s.topic, c.w - 2 * m), T.dim)
    return y + 2


def _pool(c: Canvas, m: int, y: int, foot: int) -> tuple[int, int, int, int]:
    side = _side(c)
    return m + side + 2, y, c.w - 2 * (m + side + 2), foot - y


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
    size, rows = WIDTH[roomy], 5 if roomy else 3
    for agent, (x, w) in zip(v.s.agents.values(), lanes, strict=False):
        draw_emblem(c, x, y, agent.id, mood(agent, v), T, v.now, big=roomy)
        tx, room = x + size + 2, w - size - 2
        word, detail, lit = doing(agent, v)
        versioned(c, tx, y, room, agent, T)
        c.text(tx, y + 1, fit(word, room), T.text if lit else T.dim)
        searching = agent.kind == "search" and detail
        lines = (quote(agent.look_up, room),) if searching else tail(detail, room, rows - 2)
        for k, line in enumerate(lines):
            c.text(tx, y + 2 + k, line, T.dim)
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
        inset = WIDTH[c.w >= 130] + 2
        for k, search in enumerate(found[:lanes]):
            c.text(x + inset, y + k, quote(search, w - inset), faded(T.dim, T.bg, k / lanes * 0.6))


def _table(c: Canvas, m: int, y: int, h: int, v: View, ports) -> None:
    now = v.now
    side, pool = _side(c), _pool(c, m, y, y + h)
    card_h = h // 3
    seats = {}
    left = _on_the_left(v)
    for i, slot in enumerate("αβγδεζ"):
        seats[slot] = (m if i < left else c.w - m - side, y + (i if i < left else i - left) % 3 * card_h, side, card_h)
    splashes = []
    for hit in v.s.flying(now, 1.6):
        side_x = -0.55 if "αβγδεζ".index(hit.slot) < left else 0.55
        splashes.append((side_x, 0.0, now - hit.at - TRAVEL * 0.6))
    flare = 0.0
    for concept in v.s.graveyard():
        since = now - concept.killed_at - SWALLOWED
        if 0 <= since < 1.6:
            splashes.append((-0.3 if "αβγδεζ".index(concept.slot) < left else 0.3, 0.0, since))
        flare = max(flare, ease(since / 0.15) * (1 - ease((since - 0.15) / 1.1)))
    metal = ease((now - v.s.crowned.at) / 1.2) if v.s.crowned_by(now) else 0.0
    burners = [(colors, max(energy, metal)) for colors, energy in _burners(v)]
    draw_melt(c, *pool, now, T.bg, burners, splashes, metal, flare)
    if metal:
        draw_ingot(c, pool, v.s.concepts[v.s.champion].codename)
    for hit in v.s.flying(now):
        if hit.agent in v.s.agents:
            _beam(c, hit, now, ports[list(v.s.agents).index(hit.agent)], seats, pool)
    for concept in v.s.visible(now):
        if not 0 < concept.dying(now) < 1:
            draw_card(c, seats[concept.slot], concept, v)
    for concept in v.s.graveyard():
        if 0 < concept.dying(now) < 1:
            _drag(c, seats[concept.slot], pool, concept, v)
    for hit in v.s.flying(now):
        _sparks(c, seats[hit.slot], hit, now)


def _on_the_left(v: View) -> int:
    """How many cards stand on the left: half of them, so that a duel's four ideas balance too."""
    return max(2, (len(v.s.concepts) + 1) // 2) if len(v.s.agents) < 3 else 3


def _drag(c: Canvas, seat, pool, concept: Concept, v: View) -> None:
    """The whole card is pulled off the table and goes under, glowing where the melt has reached it."""
    x, y, w, h = seat
    tile = Canvas(w, h)
    tile.clear(T.bg)
    draw_card(tile, (0, 0, w, h), concept, v)
    age = v.now - concept.killed_at
    pull = min(1.0, max(0.0, (age - GRIP) / (KILL_TIME - GRIP)))
    pull *= pull
    px, py, pw, ph = pool
    dx = (px + pw / 2 - x - w / 2) * pull
    dy = (py + ph / 2 - y - h / 2) * pull**2.5  # across first, so it does not ride over its neighbour
    heat = min(1.0, age / GRIP) * 0.25
    for j in range(h):
        for i in range(w):
            k = j * w + i
            if tile.bg[k] == T.bg and tile.fg[k] == T.bg:
                continue
            gx, gy = round(x + dx + i), round(y + dy + j)
            if not (0 <= gx < c.w and py - 1 <= gy < py + ph + 1):
                continue
            nx, ny = (gx + 0.5 - px) * 2 / pw - 1, (gy + 0.5 - py) * 2 / ph - 1
            deep = max(0.0, 1 - abs(nx) ** 2.6 - abs(ny) ** 2.6) * 1.5
            if deep + pull * 0.35 > 1:
                continue
            glow = min(1.0, heat + deep)
            at = gy * c.w + gx
            c.ch[at], c.at[at] = tile.ch[k], tile.at[k]
            c.bg[at] = mix(tile.bg[k], 0xFFB27A, glow)
            c.fg[at] = mix(tile.fg[k], 0xFFF3DC if tile.ch[k] != "▀" else 0xFFB27A, glow)


def draw_card(c: Canvas, seat, concept: Concept, v: View) -> None:
    x, y, w, h = seat
    now, s = v.now, v.s
    if concept.fallen(now):
        c.text(x + 2, y + 1, concept.slot, T.dim)
        c.text(x + 4, y + 1, fit(concept.called(v.now), w - 6), T.dim, attr=STRIKE)
        c.text(x + 4, y + 2, GAVE_UP, T.dim)
        for k, line in enumerate(wrap(concept.reason, w - 6, h - 4)):
            c.text(x + 4, y + 3 + k, line, faded(T.dim, T.bg, 0.25))
        return
    hits = s.hits_on(concept.slot, now)
    fresh = max(0.0, 1 - (now - hits[-1].lands) / 1.6) if hits else 0.0
    beaten = s.crowned_by(now) and s.champion != concept.slot
    ground = mix(T.raised, T.damage, fresh * 0.4)
    if s.crowned_by(now) and not beaten:
        ground = 0x2C2B2D  # warmed by the metal beside it, not tinted by any model
    c.fill(x, y + 1, w, h - 2, ground)
    tall = h > 6  # room for a bar and a last row of their own
    level, was = concept.level(now), concept.level(now - DRAIN)
    for i in range(w):  # half-row lips give the card padding without spending whole rows
        c.px(x + i, y * 2 + 1, ground)
        foot = ground
        if not tall:
            at = (i + 0.5) / w * 100
            foot = (T.dim if beaten else T.accent) if at <= level else T.damage if at <= was else T.line
        c.px(x + i, (y + h - 1) * 2, foot)
    dying = concept.dying(now) > 0
    ink = T.dim if beaten else T.text
    c.text(x + 2, y + 1, concept.slot, T.dim if beaten else T.accent, attr=BOLD)
    score = str(round(level))
    end = right(c, x + w - 2, y + 1, score, legible(T.damage if level < 45 else ink, ground, 4.5), attr=BOLD)
    if fresh and not tall:
        end = right(c, end - 1, y + 1, f"−{hits[-1].before - hits[-1].after}", legible(T.damage, ground, 4.5), attr=BOLD)
    c.text(x + 4, y + 1, fit(concept.called(v.now), end - x - 5), ink, attr=BOLD | (STRIKE if dying else 0))
    rows = h - 5 if tall else h - 3
    draw_pitch(c, x + 4, y + 2, w - 6, rows, concept, v, T, legible(T.dim, ground, 3.1))
    if tall:
        bar(c, x + 4, y + h - 3, w - 6, level, was, T.dim if beaten else T.accent, T.damage, T.line)
        _marks(c, x + 4, y + h - 2, w - 6, concept, v, hits, fresh)
    elif fresh or concept.rebuilding(now):
        c.fill(x, y + h - 2, w, 1, ground)
        if fresh:
            c.text(x + 4, y + h - 2, f" {hits[-1].tag.upper()} ", 0xFFFFFF, T.stamp, BOLD)
        else:
            c.text(x + 4, y + h - 2, rebuilt(concept), T.accent, attr=BOLD)


def _marks(c: Canvas, x: int, y: int, w: int, concept: Concept, v: View, hits: list[Hit], fresh: float) -> None:
    """The last row of a card: what it has been through."""
    if fresh:
        c.text(x, y, f" {hits[-1].tag.upper()} ", 0xFFFFFF, T.stamp, BOLD)
        right(c, x + w, y, f"−{hits[-1].before - hits[-1].after}", legible(T.damage, c.bg[y * c.w + x + w - 1]), attr=BOLD)
        return
    if concept.killed and concept.killed.at <= v.now:
        c.text(x, y, GAVE_UP, T.text)
        return
    if v.s.votes and concept.alive:
        draw_places(c, x, y, concept.slot, v, T)
        return
    if concept.mutated and concept.mutated.at <= v.now:
        c.text(x, y, rebuilt(concept), T.accent, attr=BOLD if concept.rebuilding(v.now) else 0)
        return
    c.text(x, y, fit(", ".join(dict.fromkeys(h.tag for h in hits)), w), T.damage)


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
