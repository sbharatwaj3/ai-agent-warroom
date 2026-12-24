"""Tribunal: one idea on the stand, everything else arranged around its axis."""

from __future__ import annotations

from math import cos, sin

from crucible.contracts import AgentId, ArenaMode

from .arena_canvas import BOLD, STRIKE, Canvas, mix
from .icons import draw_emblem
from .lettering import BIG, SMALL, Font, banner_width, draw_banner
from .state import DRAIN, Concept, ease
from .text import cells, fit, short_url, tail, wrap
from .theme import GLYPHS, NAMES, THEMES, View
from .widgets import (
    centre,
    centred,
    doing,
    draw_bench,
    draw_chips,
    draw_directives,
    draw_places,
    flags,
    quote,
    right,
)

T = THEMES[ArenaMode.TRIBUNAL]
GOLD = T.accent
STAMP_HOLD = 1.7  # seconds a ruling covers the stand
LETTERS = "ABCDEFGH"


def moving(v: View) -> bool:
    working = any(a.working for a in v.s.agents.values())
    return working and not v.s.finished or v.now < v.s.busy_until


def draw(c: Canvas, v: View) -> None:
    c.clear(T.bg)
    roomy = c.w >= 130 and c.h >= 36
    top = 1 if roomy else 0
    _header(c, top, v)
    y = top + (5 if roomy else 3)
    scale_h = 9 if roomy else 6
    if not v.s.visible(v.now):
        y += (c.h - y - 27) // 2 if roomy else 2
        _scale(c, y, scale_h, 0.0, v.now, None)
        _counsel(c, y + scale_h + (2 if roomy else 1), v, roomy)
    else:
        slot, moment = _on_the_stand(v)
        concept = v.s.concepts[slot]
        _scale(c, y, scale_h, _tilt(v, slot), v.now, _counts(v, slot))
        stand = y + scale_h + 1
        _stand(c, stand, concept, v, roomy)
        _rails(c, y - (1 if roomy else 0), concept, moment, v, roomy)
        _docket(c, c.h - (6 if roomy else 5), slot, v, roomy)
        _stamp(c, stand, v, roomy)
        centred(c, c.h - 2, T.bg, lambda s: draw_bench(s, 0, 0, c.w - 2, v, T))
    centred(c, c.h - 1, T.bg, lambda s: draw_directives(s, 0, 0, c.w - 4, v, T))


def _header(c: Canvas, y: int, v: View) -> None:
    s = v.s
    m = 3 if c.w >= 130 else 1
    left = c.text(m, y, "crucible", GOLD, attr=BOLD) + 2
    c.text(left, y, flags(v), GOLD)
    right(c, c.w - m, y, v.clock, T.text)
    centre(c, 0, c.w, y, fit(s.topic, c.w - 2 * max(24, left + 14)), T.text)
    if s.round_index:
        centre(c, 0, c.w, y + 1, f"round {s.round_index} of 5   {s.round_title}", T.dim)
    centred(c, y + 2, T.bg, lambda s: draw_chips(s, 0, 0, c.w - 8, _this_round(v), T))


def _this_round(v: View) -> View:
    """Only the rules of the round in session: a court reads out the articles it is applying."""
    return View(_Rules(v.s), v.now)


class _Rules:
    def __init__(self, s):
        self.round_kind = s.round_kind
        self.rules = {k: r for k, r in s.rules.items() if r.round_kind is s.round_kind}


def _on_the_stand(v: View) -> tuple[str, tuple | None]:
    moment = v.s.moment(v.now)
    if not moment:
        return v.s.visible(v.now)[-1].slot, None
    kind, thing, _ = moment
    return (thing.ranking[0] if kind == "vote" else thing.slot), moment


def _counts(v: View, slot: str) -> tuple[int, int]:
    """(charges still standing, charges thrown out)"""
    out = {r.argument for r in v.s.rulings if r.slot == slot and r.ruling == "OVERRULED" and r.at <= v.now}
    hits = v.s.hits_on(slot, v.now)
    return sum(h.argument not in out for h in hits), sum(h.argument in out for h in hits)


def _tilt(v: View, slot: str) -> float:
    """-1 the charges weigh most .. 1 the idea does. Integrity is the weight, so the scale never lies."""
    level = v.s.concepts[slot].level(v.now)
    return (level - 60) / 40 if level > 60 else (level - 60) / 60


def _scale(c: Canvas, y: int, h: int, tilt: float, now: float, counts: tuple[int, int] | None) -> None:
    """A balance in pixels. Left pan: charges, crimson. Right pan: what still stands, gold."""
    cx, top, foot = c.w // 2, y * 2 + 1, (y + h) * 2 - 1
    arm = 25 if h > 7 else 14
    angle = (0.2 if h > 7 else 0.13) * tilt + 0.008 * sin(now * 1.3)
    dim = mix(T.bg, GOLD, 0.55)
    for py in range(top, foot):
        c.px(cx, py, GOLD)
        c.px(cx - 1, py, dim)
    for i, half in enumerate((3, 6, 9) if h > 7 else (3, 6)):
        for px in range(cx - half, cx + half):
            c.px(px, foot - (2 if h > 7 else 1) + i, GOLD if i else dim)
    for px in (-1, 0):
        c.px(cx + px, top - 1, 0xF3DC8A)
    for step in range(-arm * 2, arm * 2 + 1):
        d = step / 2
        c.px(round(cx + d * cos(angle)), round(top + 1 + d * sin(angle)), GOLD)
    for side, color in ((-1, T.damage), (1, GOLD)):
        ax, ay = cx + side * arm * cos(angle), top + 1 + side * arm * sin(angle)
        drop = h - 4 if h > 7 else 4
        pan = 7 if h > 7 else 4
        for k in range(drop):
            spread = k / drop * pan
            c.px(round(ax - spread), round(ay + 1 + k), dim)
            c.px(round(ax + spread), round(ay + 1 + k), dim)
        for px in range(-pan, pan + 1):
            c.px(round(ax + px), round(ay + 1 + drop), color)
            if abs(px) < pan - 1:
                c.px(round(ax + px), round(ay + 2 + drop), mix(color, T.bg, 0.4))
        if counts:
            for n in range(min(counts[0 if side < 0 else 1], pan)):
                for px in (0, 1):
                    c.px(round(ax - pan + 2 + n * 3 + px), round(ay + drop), T.damage_text if side < 0 else 0xF3DC8A)


def _counsel(c: Canvas, y: int, v: View, roomy: bool) -> None:
    """Before there is anything to judge: the three prepare their cases."""
    n = max(1, len(v.s.agents))
    w = (c.w - 4) // n
    size = 9 if roomy else 5
    for i, agent in enumerate(v.s.agents.values()):
        x = 2 + i * w
        draw_emblem(c, x + (w - size) // 2, y, agent.id, agent.state, T, v.now, big=roomy)
        row = y + (6 if roomy else 3)
        word, detail = doing(agent)
        label = f"{NAMES[agent.id]} {word}"
        lx = x + (w - cells(label)) // 2
        c.text(c.text(lx, row, NAMES[agent.id], T.agents[agent.id][0], attr=BOLD) + 1, row, word, T.text)
        room = w - (12 if roomy else 4)
        if agent.kind == "search":
            seen = [q for q in reversed(v.s.searches) if q.agent is agent.id][: 7 if roomy else 5]
            for k, search in enumerate(seen):
                centre(c, x, w, row + 2 + k, quote(search, room), mix(T.text, T.bg, min(0.62, k * 0.2)))
        else:
            for k, line in enumerate(tail(detail, room, 6 if roomy else 4)):
                centre(c, x, w, row + 2 + k, line, T.text)


def _name_plate(name: str, w: int, room: int) -> tuple[Font, tuple[str, ...]] | None:
    """The largest lettering in which the whole name fits `w` cells and `room` rows, on one or two lines."""
    for font in (BIG, SMALL):
        for lines in ((name,), _halves(name)):
            widths = [banner_width(line, font) for line in lines]
            if lines and all(n and n <= w for n in widths) and len(lines) * (font.rows + 1) <= room:
                return font, lines
    return None


def _halves(name: str) -> tuple[str, ...]:
    words = name.split()
    cuts = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    return min(cuts, key=lambda pair: max(map(len, pair)), default=())


def _stand(c: Canvas, y: int, concept: Concept, v: View, roomy: bool) -> None:
    now = v.now
    w = c.w - 2 * _rail_width(c) - (12 if roomy else 4)
    x = (c.w - w) // 2
    crowned = v.s.champion == concept.slot and v.s.crowned_by(now)
    dying = concept.dying(now)
    ink = GOLD if crowned else mix(T.text, T.damage_text, min(1, dying * 3))
    plate = _name_plate(concept.codename, w, 9 if roomy else 8)
    if plate and dying < 1:
        font, lines = plate
        depth = len(lines) * (font.rows + 1) * 2
        sunk = int(max(0.0, dying - 0.3) / 0.7 * depth)  # the condemned drop through the floor of the stand
        for k, line in enumerate(lines):
            top = k * (font.rows + 1) * 2 + sunk

            def shade(_px: int, py: int, top: int = top) -> int | None:
                return ink if top + py < depth - 1 else None

            draw_banner(c, (c.w - banner_width(line, font)) // 2, y * 2 + top, line, shade, font)
        y += depth // 2
    else:
        lines = wrap(concept.codename, w, 2)
        for k, line in enumerate(lines):
            centre(c, x, w, y + 1 + k, line, ink, attr=BOLD | (STRIKE if dying else 0))
        y += len(lines) + 2
    level, was = concept.level(now), concept.level(now - DRAIN)
    # The plinth is the integrity: it wears away from both ends towards the axis.
    half = min(w, 72 if roomy else 44) // 2
    for i in range(half):
        at = (i + 0.5) / half * 100
        color = GOLD if at <= level else T.damage if at <= was else T.line
        for px in (c.w // 2 - 1 - i, c.w // 2 + i):
            c.px(px, y * 2, color)
            if i < half - 2:
                c.px(px, y * 2 + 1, mix(color, T.bg, 0.55))
    number = f"{concept.slot}   integrity {round(level)}"
    centre(c, x, w, y + 1, number, T.damage_text if level < 45 else T.dim)
    y += 3 if roomy else 2
    foot = c.h - (7 if roomy else 5)
    text = concept.reason if concept.killed and concept.killed.at <= now else concept.one_liner
    lines = wrap(text, min(w, 64), max(1, min(5, foot - y)))
    for k, line in enumerate(lines):
        centre(c, x, w, y + k, line, T.text)
    y += len(lines) + 1
    if concept.mutated and concept.mutated.at <= now and concept.mutations and concept.alive:
        for k, line in enumerate(wrap("Amended: " + concept.mutations[-1], min(w, 64), max(0, min(3, foot - y)))):
            centre(c, x, w, y + k, line, GOLD)


def _rail_width(c: Canvas) -> int:
    return 38 if c.w >= 130 else 26


def _rail_head(c: Canvas, x: int, y: int, w: int, agent: AgentId | None, role: str, v: View, roomy: bool, flip: bool):
    """Emblem on the outer edge, name and role beside it. Returns the first row for text."""
    size = 9 if roomy else 5
    state = v.s.agents[agent].state if agent in v.s.agents else None
    if state:
        draw_emblem(c, x + w - size if flip else x, y, agent, state, T, v.now, big=roomy)
    row = y + (1 if roomy else 0)
    name, color = (NAMES[agent], T.agents[agent][0]) if agent else ("", T.text)
    if flip:
        right(c, x + w - size - 2, row, name, color, attr=BOLD)
        right(c, x + w - size - 2, row + 1, role, T.dim)
    else:
        c.text(x + size + 2, row, name, color, attr=BOLD)
        c.text(x + size + 2, row + 1, role, T.dim)
    return y + (6 if roomy else 4)


def _rails(c: Canvas, y: int, concept: Concept, moment, v: View, roomy: bool) -> None:
    w = _rail_width(c)
    m = 3 if roomy else 1
    lx, rx = m, c.w - m - w
    foot = c.h - (7 if roomy else 6)
    kind, thing, _ = moment or ("", None, 0)
    if kind == "hit":
        row = _rail_head(c, lx, y, w, thing.agent, "prosecuting", v, roomy, False)
        _charge(c, lx, row, w, foot, thing.tag, thing.severity.lower(), thing.argument, thing.urls, thing.fix)
        _record(c, rx, y, w, foot, concept, thing, v)
    elif kind == "ruling":
        row = _rail_head(c, lx, y, w, thing.prosecutor, "prosecuting", v, roomy, False)
        hit = next((h for h in reversed(v.s.hits) if h.argument == thing.argument), None)
        _charge(c, lx, row, w, foot, thing.tag, "", thing.argument, hit.urls if hit else [], "")
        row = _rail_head(c, rx, y, w, thing.examiner, "cross-examining", v, roomy, True)
        sustained = thing.ruling == "SUSTAINED"
        c.text(rx, row, f" {thing.ruling} ", T.text if sustained else T.bg, T.damage if sustained else GOLD, BOLD)
        row = _paragraph(c, rx, row + 1, w, foot - 1, thing.reason, T.text)
        if thing.exhibit and row < foot:
            _exhibit(c, rx, row, w, "B", thing.exhibit)
    elif kind == "vote":
        row = _rail_head(c, lx, y, w, thing.voter, "casting a ballot", v, roomy, False)
        _paragraph(c, lx, row, w, foot, thing.rationale, T.text)
        _ballots(c, rx, y, w, v)
    elif kind in ("crown", "kill", "mutation"):
        if kind == "crown":
            _ballots(c, rx, y, w, v)
            c.text(lx, y + 1, "Judgement", GOLD, attr=BOLD)
            _paragraph(c, lx, y + 2, w, foot, f"{thing.codename} wins, decided by {v.s.decided_by}.", T.text)
        else:
            word = "Withdrawn" if kind == "kill" else "Amended"
            c.text(lx, y + 1, word, T.damage_text if kind == "kill" else GOLD, attr=BOLD)
            words = "Its own author gave it up." if kind == "kill" else " ".join(thing.mutations)
            _paragraph(c, lx, y + 2, w, foot, words, T.text)
            _record(c, rx, y, w, foot, concept, None, v)


def _paragraph(c: Canvas, x: int, y: int, w: int, foot: int, text: str, color: int) -> int:
    lines = wrap(text, w, max(1, foot - y))
    for k, line in enumerate(lines):
        c.text(x, y + k, line, color)
    return y + len(lines) + 1


def _exhibit(c: Canvas, x: int, y: int, w: int, letter: str, url: str) -> None:
    end = c.text(x, y, f"Exhibit {letter}  ", GOLD, attr=BOLD)
    c.text(end, y, short_url(url, x + w - end), T.dim)


def _charge(c: Canvas, x: int, y: int, w: int, foot: int, tag: str, severity: str, argument: str, urls, fix: str) -> None:
    end = c.text(x, y, f" {tag} ", T.text, T.damage, BOLD)
    c.text(end + 1, y, severity, T.damage_text)
    keep = min(len(urls), 3)
    row = _paragraph(c, x, y + 1, w, foot - keep, argument, T.text)
    for i, url in enumerate(urls[:keep]):
        if row < foot:
            _exhibit(c, x, row, w, LETTERS[i], url)
            row += 1
    if fix and row + 2 < foot:
        _paragraph(c, x, row + 1, w, foot, f"Demands: {fix}", T.dim)


def _record(c: Canvas, x: int, y: int, w: int, foot: int, concept: Concept, current, v: View) -> None:
    """Other charges already heard against the same idea."""
    others = [h for h in reversed(v.s.hits_on(concept.slot, v.now)) if h is not current]
    if not others:
        if concept.demo:
            c.text(x, y + 1, "In its defence", T.text, attr=BOLD)
            _paragraph(c, x, y + 2, w, foot, concept.demo, T.dim)
        return
    c.text(x, y + 1, "Also charged" if current else "Charges heard", T.text, attr=BOLD)
    row = y + 3
    for hit in others:
        if row + 2 >= foot:
            return
        end = c.text(x, row, GLYPHS[hit.agent] + " ", T.agents[hit.agent][0]) if hit.agent else x
        c.text(end, row, hit.tag.lower(), T.damage_text)
        row = _paragraph(c, x, row + 1, w, min(foot, row + 5), hit.argument, T.dim)


def _ballots(c: Canvas, x: int, y: int, w: int, v: View) -> None:
    c.text(x, y + 1, "Ballots", T.text, attr=BOLD)
    row = y + 3
    for concept in v.s.visible(v.now):
        if not concept.alive:
            continue
        won = v.s.champion == concept.slot and v.s.crowned_by(v.now)
        c.text(x, row, fit(f"{concept.slot} {concept.codename}", w), GOLD if won else T.text, attr=BOLD if won else 0)
        draw_places(c, x + 2, row + 1, concept.slot, v, T)
        row += 3


def _docket(c: Canvas, y: int, slot: str, v: View, roomy: bool) -> None:
    """Every case on one line: who is up, who is next, who is gone."""
    cases = v.s.visible(v.now)
    w = (c.w - 6) // 6
    x0 = (c.w - w * len(cases)) // 2
    coming = v.s.next_slot(v.now)
    for i in range(w * len(cases)):
        c.text(x0 + i, y, "─", T.line)
    for i, concept in enumerate(cases):
        x = x0 + i * w
        here = concept.slot == slot
        gone = concept.fallen(v.now)
        if here:
            for k in range(w):
                c.text(x + k, y, "━", GOLD)
        name = fit(f"{concept.slot} {concept.codename}", w - 2)
        color = T.text if here else mix(T.dim, T.bg, 0.25) if gone else T.dim
        centre(c, x, w, y + 1, name, color, attr=(BOLD if here else 0) | (STRIKE if gone else 0))
        note = "withdrawn" if gone else "on the stand" if here else "next" if concept.slot == coming else str(concept.integrity)
        centre(c, x, w, y + 2, note, GOLD if here or note == "next" else mix(T.dim, T.bg, 0.25))


def _stamp(c: Canvas, y: int, v: View, roomy: bool) -> None:
    """The ruling slams across the whole room, holds, and opens again from the middle."""
    ruling = v.s.last_ruling(v.now)
    if not ruling:
        return
    age = v.now - ruling.at
    if age >= STAMP_HOLD + 0.35:
        return
    sustained = ruling.ruling == "SUSTAINED"
    ground, ink = (T.damage, 0xFFF6E4) if sustained else (GOLD, 0x000000)
    scale = 2 if roomy else 1
    rows = 11 if roomy else 8
    top = y - (2 if roomy else 1)
    slam = max(0.0, 1 - age / 0.16)
    shake = round(3 * sin(age * 70) * max(0.0, 1 - age / 0.4))
    opened = int(ease((age - STAMP_HOLD) / 0.35) * c.w / 2)
    grown = int(slam * 7)
    band = Canvas(c.w, rows + 2 * grown)
    band.clear(mix(ground, 0xFFFFFF, slam * 0.6))
    width = banner_width(ruling.ruling, BIG, scale)
    draw_banner(band, (c.w - width) // 2 + shake, band.h - BIG.height * scale // 2 - (scale % 2), ruling.ruling, ink, BIG, scale)
    for row in range(band.h):
        at = top - grown + row
        if not 0 <= at < c.h:
            continue
        for lo, hi in ((0, c.w // 2 - opened), (c.w // 2 + opened, c.w)) if opened else ((0, c.w),):
            a, b = row * c.w, at * c.w
            for mine, theirs in ((c.ch, band.ch), (c.fg, band.fg), (c.bg, band.bg), (c.at, band.at)):
                mine[b + lo : b + hi] = theirs[a + lo : a + hi]
