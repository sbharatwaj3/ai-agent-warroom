"""Studio: the debate as an edited manuscript. Wide margin, flush-left text, one red pencil, no movement
except words arriving."""

from __future__ import annotations

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, STRIKE, UNDER, Canvas
from .state import Concept
from .studio_end import draw_page
from .text import cells, fit, short_url, tail, wrap
from .theme import NAMES, THEMES, View
from .widgets import (
    GAVE_UP,
    LIT,
    ORDINALS,
    PLACES,
    YOURS,
    doing,
    draw_pitch,
    flags,
    quote,
    rebuilt,
    right,
    versioned,
)

T = THEMES[ArenaMode.STUDIO]
INK, GRAPHITE, RED = T.text, T.dim, T.damage
TYPING = 160  # characters per second


def moving(v: View) -> bool:
    if v.s.writing:
        return True  # words are arriving
    found = v.s.moment(v.now)
    typing = found is not None and v.now - found[2] < 4
    return typing or v.now < v.s.busy_until


class Grid:
    """Margin, text and notes columns."""

    def __init__(self, c: Canvas):
        self.roomy = c.w >= 130 and c.h >= 36
        self.margin = 22 if self.roomy else 16  # right edge of the marginalia is x - 4
        self.x = self.margin + 8 if self.roomy else self.margin + 5
        self.notes_w = 44 if self.roomy else 27
        self.notes = c.w - self.notes_w - (4 if self.roomy else 1)
        self.w = min(78, self.notes - self.x - (6 if self.roomy else 3))
        self.top = 2 if self.roomy else 0


def draw(c: Canvas, v: View) -> None:
    c.clear(T.bg)
    g = Grid(c)
    y = _title(c, g, v)
    if v.s.crowned_by(v.now):
        draw_page(c, g, y, c.h - 2, v)
    elif v.s.visible(v.now):
        _manuscript(c, g, y, c.h - 2, v)
        _notes(c, g, y, v)
    else:
        _reading(c, g, y, v)
    if v.s.directives:
        newest = list(v.s.directives.values())[-1]
        right(c, g.x - 3, c.h - 1, "your rule", GRAPHITE)
        fresh = v.now - newest.at < LIT
        c.text(g.x, c.h - 1, fit(newest.text, c.w - g.x - 2), INK, attr=BOLD if fresh else 0)


def _title(c: Canvas, g: Grid, v: View) -> int:
    s, y = v.s, g.top
    for line in wrap(s.topic, g.w, 2):
        c.text(g.x, y, line, INK, attr=BOLD)
        y += 1
    minutes = v.elapsed_ms // 60000
    if s.round_index:
        where = f"{s.round_title}, {ORDINALS[s.round_index]} round of five"
        c.text(g.x, y, fit(where, g.w), GRAPHITE)
    right(c, g.x - 3, g.top, f"{minutes} min" if minutes else "", GRAPHITE)
    if words := flags(v):
        right(c, g.x - 3, g.top + 1, words, RED)
    rules = [r for k, r in s.rules.items() if r.round_kind is s.round_kind and k not in YOURS]
    row, x = g.top, g.notes
    for rule in reversed(rules):
        label = fit(rule.label, g.notes_w)
        if x > g.notes and x + cells(label) > g.notes + g.notes_w:
            row, x = row + 1, g.notes
        if row > g.top + 1:
            break
        fresh = v.now - rule.at < LIT
        x = c.text(x, row, label, INK if fresh else GRAPHITE, attr=BOLD if fresh else 0) + 3
    if g.roomy:
        c.text(g.x, y + 2, "─" * (g.notes + g.notes_w - g.x), T.line)
    return y + (4 if g.roomy else 2)


def _reading(c: Canvas, g: Grid, y: int, v: View) -> None:
    """Round one: three writers at their desks, each with a pile of sources."""
    n = max(1, len(v.s.agents))
    each = (c.h - 2 - y) // n
    for i, agent in enumerate(v.s.agents.values()):
        top = y + i * each
        word, detail, _ = doing(agent, v)
        right(c, g.x - 3, top, NAMES[agent.id], T.agents[agent.id][0], attr=BOLD)
        right(c, g.x - 3, top + 1, fit(agent.model, g.margin - 2), GRAPHITE)
        right(c, g.x - 3, top + 2, word, GRAPHITE)
        looks = [q for q in reversed(v.s.searches) if q.agent is agent.id]
        if agent.kind == "search" and detail:
            c.text(g.x, top, quote(agent.look_up, g.w), INK)
            row = top + 1
            for search in looks[1 : each - 2]:
                c.text(g.x, row, quote(search, g.w), GRAPHITE)
                row += 1
            continue
        for k, line in enumerate(tail(detail, g.w, each - 2)):
            c.text(g.x, top + k, line, INK)
        for k, search in enumerate(looks[: each - 2]):
            c.text(g.notes, top + k, quote(search, g.notes_w), GRAPHITE)


class Setting:
    """How generously the page is set: body lines, lines per margin note, space between entries."""

    def __init__(self, body: int, note: int, gap: int):
        self.body, self.note, self.gap = body, note, gap


SETTINGS = [Setting(3, 4, 2), Setting(3, 4, 1), Setting(2, 3, 1), Setting(2, 2, 1), Setting(1, 2, 1), Setting(1, 1, 1), Setting(1, 1, 0)]


def _manuscript(c: Canvas, g: Grid, y: int, foot: int, v: View) -> None:
    concepts = v.s.visible(v.now)
    for setting in SETTINGS:  # the loosest setting that fits the page
        heights = [_height(g, concept, setting, v) + setting.gap for concept in concepts]
        if y + sum(heights) - setting.gap <= foot:
            break
    for concept, height in zip(concepts, heights, strict=True):
        if y + height - setting.gap > foot + 1:
            return
        _entry(c, g, y, concept, setting, v)
        y += height


def _struck(concept: Concept, v: View) -> bool:
    return concept.killed is not None and concept.killed.at <= v.now


def _rebuilt(concept: Concept, v: View) -> bool:
    return concept.mutated is not None and concept.mutated.at <= v.now


def _height(g: Grid, concept: Concept, setting: Setting, v: View) -> int:
    if _struck(concept, v):
        return max(2, 1 + len(wrap(concept.reason, g.margin - 3, setting.note)))
    insertion = wrap(concept.amendment, g.w - 2, min(2, setting.body)) if _rebuilt(concept, v) else ()
    pencil = 3 if _ballots(concept, v) else 1 + len(v.s.hits_on(concept.slot, v.now))
    text = concept.pitch(v.now)[0]
    return max(min(max(3, setting.note), pencil), 1 + len(wrap(text, g.w, setting.body)) + len(insertion))


def _entry(c: Canvas, g: Grid, y: int, concept: Concept, setting: Setting, v: View) -> None:
    edge = g.x - 3
    c.text(g.x - 2, y, concept.slot, GRAPHITE)
    if _struck(concept, v):
        c.text(g.x, y, fit(concept.called(v.now), g.w), RED, attr=STRIKE)
        c.text(g.x, y + 1, fit(concept.one_liner, g.w), GRAPHITE, attr=STRIKE)
        right(c, edge, y, "given up", RED, attr=BOLD)
        left = _typed(v, concept.killed.at)
        for k, line in enumerate(wrap(concept.reason, g.margin - 3, setting.note) if setting.note > 1 else ()):
            c.text(edge - cells(line), y + 1 + k, line[: max(0, left)], RED)
            left -= len(line)
        return
    level = round(concept.level(v.now))
    c.text(g.x, y, fit(concept.called(v.now), g.w - 5), INK, attr=BOLD)
    right(c, g.x + g.w, y, str(level), RED if level < 45 else GRAPHITE)
    row = y + 1 + draw_pitch(c, g.x, y + 1, g.w, setting.body, concept, v, T, INK)
    if _rebuilt(concept, v) and v.now - concept.mutated.at > 2:
        c.text(g.x, row, "‸", RED, attr=BOLD)
        left = _typed(v, concept.mutated.at + 2)
        for line in wrap(concept.amendment, g.w - 2, min(2, setting.body)):
            c.text(g.x + 2, row, line[: max(0, left)], RED, attr=UNDER)
            left -= len(line)
            row += 1
    _margin(c, edge, y, max(3, setting.note), g.margin - 3, concept, v)


def _ballots(concept: Concept, v: View) -> list:
    return [b for b in v.s.votes.values() if b.cue.at <= v.now and concept.slot in b.ranking]


def _margin(c: Canvas, edge: int, y: int, h: int, w: int, concept: Concept, v: View) -> None:
    """What the pencil wrote beside an entry: a tick per hit, that it was rebuilt, or how each voter placed it."""
    for k, ballot in enumerate(_ballots(concept, v)):
        x = right(c, edge, y + k, PLACES[ballot.ranking.index(concept.slot)], INK) - 1
        right(c, x, y + k, NAMES[ballot.voter], T.agents[ballot.voter][0])
    if _ballots(concept, v):
        return
    if _rebuilt(concept, v):
        right(c, edge, y, rebuilt(concept).lower(), RED, attr=BOLD)
        return
    hits = v.s.hits_on(concept.slot, v.now)
    right(c, edge, y, "╱" * min(len(hits), 6), RED, attr=BOLD)
    for k, hit in enumerate(reversed(hits[-(h - 1) :])):
        right(c, edge, y + 1 + k, fit(hit.tag, w), RED)


def _typed(v: View, since: float) -> int:
    """How many characters of a text that began arriving at `since` are on the page."""
    return max(0, int((v.now - since) * TYPING))


def _notes(c: Canvas, g: Grid, y: int, v: View) -> None:
    """The right-hand column: who is doing what, then the newest remark in full."""
    for agent in v.s.agents.values():
        word, detail, lit = doing(agent, v)
        end = versioned(c, g.notes, y, 24 if g.roomy else 14, agent, T)
        c.text(end + 1, y, fit(word, g.notes + g.notes_w - end - 1), INK if lit else GRAPHITE)
        y += 1
        if detail:
            lines = (quote(agent.look_up, g.notes_w),) if agent.kind == "search" else tail(detail, g.notes_w, 2)
            for line in lines:
                c.text(g.notes, y, line, GRAPHITE)
                y += 1
    y += 2 if g.roomy else 1
    foot = c.h - 2
    newest = True
    for kind, thing, since in v.s.moments(v.now):
        if foot - y < (1 if newest else 4):
            return
        y = _remark(c, g, y, foot, kind, thing, _typed(v, since), newest) + 1
        newest = False


def _remark(c: Canvas, g: Grid, y: int, foot: int, kind: str, thing, left: int, newest: bool) -> int:
    """One remark: what it is, its words, and who said it with which source."""
    urls = []
    if kind == "hit":
        head, body, urls = f"{thing.slot} {thing.tag}", thing.argument, thing.urls
    elif kind == "kill":
        head, body = f"{thing.slot} {GAVE_UP.lower()}", thing.reason
    elif kind == "mutation":
        head, body = f"{thing.slot} {rebuilt(thing).lower()}", "  ".join(change.words for change in thing.changes)
    elif kind == "vote":
        head, body = f"{NAMES[thing.voter]} chose {thing.ranking[0]}", thing.rationale
    else:
        head, body = f"{thing.slot} {getattr(thing, 'ruling', kind).lower()}", getattr(thing, "reason", "")
    c.text(g.notes, y, fit(head, g.notes_w), RED if newest else GRAPHITE, attr=BOLD)
    lines = wrap(body, g.notes_w, max(1, foot - y - 1 - (kind == "hit")))
    for k, line in enumerate(lines):
        c.text(g.notes, y + 1 + k, line[: max(0, left)], INK if newest else GRAPHITE)
        left -= len(line)
    y += 1 + len(lines)
    if kind == "hit":
        end = c.text(g.notes, y, f"{NAMES.get(thing.agent, 'A rival')}  ", T.agents.get(thing.agent, (INK, INK))[0])
        if urls:
            c.text(end, y, short_url(urls[0], g.notes + g.notes_w - end), GRAPHITE, attr=UNDER)
        y += 1
    return y
