"""Studio: the debate as an edited manuscript. Wide margin, flush-left text, one red pencil, no movement
except words arriving."""

from __future__ import annotations

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, STRIKE, UNDER, Canvas, mix
from .state import Concept
from .text import cells, fit, short_url, tail, wrap
from .theme import NAMES, THEMES, View
from .widgets import LIT, ORDINALS, doing, flags, quote, right

T = THEMES[ArenaMode.STUDIO]
INK, GRAPHITE, RED = T.text, T.dim, T.damage
TYPING = 160  # characters per second


def moving(v: View) -> bool:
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
    if v.s.visible(v.now):
        _manuscript(c, g, y, c.h - 2, v)
        _notes(c, g, y, v)
    else:
        _reading(c, g, y, v)
    if v.s.directives:
        newest = list(v.s.directives.values())[-1]
        right(c, g.x - 3, c.h - 1, "you asked", GRAPHITE)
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
    rules = [r for r in s.rules.values() if r.round_kind is s.round_kind]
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
        word, detail = doing(agent)
        right(c, g.x - 3, top, NAMES[agent.id], T.agents[agent.id][0], attr=BOLD)
        right(c, g.x - 3, top + 1, word, GRAPHITE)
        looks = [q for q in reversed(v.s.searches) if q.agent is agent.id]
        if agent.kind == "search":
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


SETTINGS = [Setting(3, 4, 2), Setting(3, 4, 1), Setting(2, 3, 1), Setting(2, 2, 1), Setting(1, 2, 1), Setting(1, 1, 0)]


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


def _inserted(concept: Concept, v: View) -> str:
    return concept.mutations[-1] if concept.mutated and concept.mutated.at <= v.now and concept.mutations else ""


def _height(g: Grid, concept: Concept, setting: Setting, v: View) -> int:
    if _struck(concept, v):
        return max(2 if setting.body > 1 else 1, len(wrap(concept.reason, g.margin - 3, setting.note)))
    insertion = wrap(_inserted(concept, v), g.w - 2, min(2, setting.body))
    notes = min(setting.note, 1 + len(v.s.hits_on(concept.slot, v.now)))
    return max(notes, 1 + len(wrap(concept.one_liner, g.w, setting.body)) + len(insertion))


def _entry(c: Canvas, g: Grid, y: int, concept: Concept, setting: Setting, v: View) -> None:
    edge = g.x - 3
    c.text(g.x - 2, y, concept.slot, GRAPHITE)
    if _struck(concept, v):
        c.text(g.x, y, fit(concept.codename, g.w), RED, attr=STRIKE)
        if setting.body > 1:
            c.text(g.x, y + 1, fit(concept.one_liner, g.w), mix(GRAPHITE, T.bg, 0.2), attr=STRIKE)
        left = _typed(v, concept.killed.at)
        for k, line in enumerate(wrap(concept.reason, g.margin - 3, setting.note)):
            c.text(edge - cells(line), y + k, line[: max(0, left)], RED)
            left -= len(line)
        return
    level = round(concept.level(v.now))
    c.text(g.x, y, fit(concept.codename, g.w - 5), INK, attr=BOLD)
    right(c, g.x + g.w, y, str(level), RED if level < 45 else GRAPHITE)
    row = y + 1
    for line in wrap(concept.one_liner, g.w, setting.body):
        c.text(g.x, row, line, INK)
        row += 1
    if insertion := _inserted(concept, v):
        c.text(g.x, row, "‸", RED, attr=BOLD)
        left = _typed(v, concept.mutated.at)
        for line in wrap(insertion, g.w - 2, min(2, setting.body)):
            c.text(g.x + 2, row, line[: max(0, left)], RED, attr=UNDER)
            left -= len(line)
            row += 1
    _margin(c, edge, y, setting.note, g.margin - 3, concept, v)


def _margin(c: Canvas, edge: int, y: int, h: int, w: int, concept: Concept, v: View) -> None:
    """What the pencil wrote beside an entry: a tick per hit, or how the voters placed it."""
    hits = v.s.hits_on(concept.slot, v.now)
    ballots = [b for b in v.s.votes.values() if b.cue.at <= v.now and concept.slot in b.ranking]
    if v.s.champion == concept.slot and v.s.crowned_by(v.now):
        right(c, edge, y, "stet", RED, attr=BOLD)  # the proofreader's "let it stand"
        right(c, edge, y + 1, "first choice", GRAPHITE)
        return
    if ballots:
        places = ("1st", "2nd", "3rd")
        x = edge
        for ballot in reversed(ballots):
            x = right(c, x, y, places[ballot.ranking.index(concept.slot)], T.agents[ballot.voter][0], attr=BOLD) - 1
        return
    if not hits:
        return
    right(c, edge, y, "╱" * min(len(hits), 6), RED, attr=BOLD)
    for k, hit in enumerate(reversed(hits[-(h - 1) :] if h > 1 else [])):
        right(c, edge, y + 1 + k, fit(hit.tag.lower(), w), RED)


def _typed(v: View, since: float) -> int:
    """How many characters of a text that began arriving at `since` are on the page."""
    return max(0, int((v.now - since) * TYPING))


def _notes(c: Canvas, g: Grid, y: int, v: View) -> None:
    """The right-hand column: who is doing what, then the newest remark in full."""
    for agent in v.s.agents.values():
        word, detail = doing(agent)
        end = c.text(g.notes, y, NAMES[agent.id], T.agents[agent.id][0], attr=BOLD)
        c.text(end + 1, y, fit(word, g.notes + g.notes_w - end - 1), INK if agent.working else GRAPHITE)
        y += 1
        if agent.working and detail:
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
        head, body, urls = f"{thing.slot} {thing.tag.lower()}", thing.argument, thing.urls
    elif kind == "kill":
        head, body = f"{thing.slot} {thing.codename}, cut", thing.reason
    elif kind == "mutation":
        head, body = f"{thing.slot} {thing.codename}, revised", " ".join(thing.mutations)
    elif kind == "vote":
        head, body = f"{NAMES[thing.voter]} chose {thing.ranking[0]}", thing.rationale
    elif kind == "crown":
        head, body = f"{thing.codename} stands", thing.one_liner
    else:
        head, body = f"{thing.slot} {thing.ruling.lower()}", thing.reason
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
