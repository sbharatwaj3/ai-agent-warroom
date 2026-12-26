"""Pieces every stage shares: progress, rule chips, web scout, directives, the whisper bar and the key line."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from rich.style import Style
from rich.text import Text
from textual.binding import Binding
from textual.widgets import Input, Static

from crucible.contracts import AgentId, AgentVisualState, RuleCode

from .arena_canvas import BOLD, STRIKE, Canvas, mix
from .state import Agent, Concept, Search
from .text import cells, fit, flow, short_url, tail, wrap
from .theme import GLYPHS, NAMES, STATE_WORDS, Theme, View

LIT = 5.0  # seconds a fired rule or a new directive takes to cool down
PLACES = ("1st", "2nd", "3rd")
GAVE_UP = "Its author gave it up"
YOURS = (RuleCode.USER_DIRECTIVE, RuleCode.HARD_STEER)  # rules the viewer made, shown in their own words
OWN_VOTES = "A vote for your own idea does not count"
ORDINALS = ("", "first", "second", "third", "fourth", "fifth")


def right(c: Canvas, x_end: int, y: int, s: str, fg: int, bg: int | None = None, attr: int = 0) -> int:
    """Text ending just before column x_end; returns where it starts."""
    x = x_end - cells(s)
    c.text(x, y, s, fg, bg, attr)
    return x


def centre(c: Canvas, x: int, w: int, y: int, s: str, fg: int, bg: int | None = None, attr: int = 0) -> None:
    c.text(x + (w - cells(s)) // 2, y, s, fg, bg, attr)


def centred(c: Canvas, y: int, bg: int, draw: Callable[[Canvas], None], flush_right: int | None = None) -> None:
    """Let `draw` fill row 0 of a scratch canvas, then place what it wrote in the middle of row y,
    or ending at column `flush_right`."""
    scratch = Canvas(c.w, 1)
    scratch.clear(bg)
    draw(scratch)
    used = [x for x in range(c.w) if scratch.ch[x] != " " or scratch.bg[x] != bg]
    if not used:
        return
    a, b = used[0], used[-1] + 1
    c.paste(scratch, 0, a, b, (c.w - (b - a)) // 2 if flush_right is None else flush_right - (b - a), y)


def bar(c: Canvas, x: int, y: int, w: int, value: float, was: float, fill: int, lost: int, track: int) -> None:
    """A thin integrity line. The part just lost stays visible in `lost` until the value has settled."""
    full, ghost = value / 100 * w, was / 100 * w
    for i in range(w):
        color = fill if i + 0.5 <= full else lost if i + 0.5 <= ghost else track
        c.text(x + i, y, "━" if color != track else "─", color)


def flags(v: View) -> str:
    """Words the header must carry whenever they are true."""
    return "  ".join(w for w in ("demo" if v.s.mock else "", v.replay) if w)


def quote(search: Search, width: int) -> str:
    return f"“{fit(search.text, width - 2)}”" if search.kind == "search" else short_url(search.text, width)


def agent_name(c: Canvas, x: int, y: int, agent: AgentId | None, theme: Theme, attr: int = BOLD) -> int:
    if agent is None:
        return c.text(x, y, "A rival", theme.text, attr=attr)
    color = theme.agents[agent][0]
    return c.text(x, y, f"{GLYPHS[agent]} {NAMES[agent]}", color, attr=attr)


def versioned(c: Canvas, x: int, y: int, w: int, agent: Agent, theme: Theme, glyph: bool = False) -> int:
    """Its name in its colour, and the version it runs beside it. Returns the column after."""
    name = (GLYPHS[agent.id] + " " if glyph else "") + NAMES[agent.id]
    end = c.text(x, y, name, theme.agents[agent.id][0], attr=BOLD)
    return c.text(end + 1, y, fit(agent.model, x + w - end - 1), theme.dim) if agent.model and x + w - end > 5 else end


def doing(agent: Agent, v: View) -> tuple[str, str, bool]:
    """(what it is doing, the detail under it, in the light?). Follows the scene on stage: while somebody's
    attack is being shown, that agent is lit and the others wait their turn."""
    acting = v.s.acting(v.now)
    if acting and acting[0] is agent.id:
        _, verb, slot = acting
        name = f" {slot} {v.s.concepts[slot].called(v.now)}" if verb != "voting" else ""
        return verb + name, "", True
    word = STATE_WORDS[agent.state]
    if agent.state is AgentVisualState.ERROR:
        return word, agent.line, False
    if v.s.writing:  # one of them is, and saying which would unmask the champion
        return "", "", False
    if not agent.working:
        return word, "", False
    if agent.kind == "status" and agent.line.lower().startswith(word):
        return word, "", not acting
    return word, agent.line, not acting


def mood(agent: Agent, v: View) -> AgentVisualState:
    """How its emblem should look: the actor of the scene moves, whoever is waiting holds still."""
    acting = v.s.acting(v.now)
    if agent.state is AgentVisualState.ERROR or not (acting or v.s.writing):
        return agent.state
    return AgentVisualState.ATTACKING if acting and acting[0] is agent.id else AgentVisualState.DONE


def draw_chips(c: Canvas, x: int, y: int, w: int, v: View, theme: Theme) -> None:
    """Rules that fired, newest first. A fresh one is lit and cools down to plain dim words."""
    end = x + w
    for code, rule in reversed(v.s.rules.items()):
        if code in YOURS:
            continue  # the words themselves are on show as "Your rule"
        if rule.round_kind is not v.s.round_kind:
            continue  # what no longer applies would only be one more thing to read
        heat = max(0.0, 1 - (v.now - rule.at) / LIT)
        label = f" {fit(rule.label, 28)} "
        if x + len(label) > end:
            return
        current = rule.round_kind is v.s.round_kind
        ground = mix(theme.raised, theme.accent, heat)
        if heat > 0.45:
            c.text(x, y, label, theme.bg, ground, BOLD)
        else:
            c.text(x, y, label, theme.text if current else theme.dim, ground if current else None)
        x += cells(label) + 1


def draw_directives(c: Canvas, x: int, y: int, w: int, v: View, theme: Theme, lead: str = "Your rule: ") -> None:
    """What the viewer has asked for, newest first, on one line."""
    if not v.s.directives:
        return
    end = x + w
    x = c.text(x, y, lead, theme.dim)
    for directive in reversed(v.s.directives.values()):
        room = end - x - 2
        if room < 12:
            return
        heat = max(0.0, 1 - (v.now - directive.at) / LIT)
        label = ("!" if directive.hard else "") + fit(directive.text, min(60, room - 1))
        if heat > 0.45:
            c.text(x, y, f" {label} ", theme.bg, mix(theme.raised, theme.accent, heat))
        else:
            c.text(x, y, label, theme.text)
        x += cells(label) + 3


def draw_places(c: Canvas, x: int, y: int, slot: str, v: View, theme: Theme) -> None:
    """Where each voter put this finalist, once their ballot is on show."""
    for ballot in v.s.votes.values():
        if ballot.cue.at <= v.now and slot in ballot.ranking:
            place = PLACES[ballot.ranking.index(slot)]
            x = c.text(x, y, GLYPHS[ballot.voter] + " ", theme.agents[ballot.voter][0])
            x = c.text(x, y, place, theme.text if place == "1st" else theme.dim) + 2


def draw_bench(c: Canvas, x: int, y: int, w: int, v: View, theme: Theme) -> None:
    """All three models on one line: who, doing what, and the newest words of it."""
    each = w // max(1, len(v.s.agents)) - 3
    for agent in v.s.agents.values():
        word, detail, lit = doing(agent, v)
        end = agent_name(c, x, y, agent.id, theme)
        end = c.text(end + 1, y, fit(word, each - (end - x) - 1), theme.text if lit else theme.dim)
        room = x + each - end - 1
        if detail and room > 12:
            line = quote(agent.look_up, room) if agent.kind == "search" else "".join(tail(detail, room, 1))
            end = c.text(end + 1, y, line, theme.dim)
        x = end + 3


def draw_moment(c: Canvas, x: int, y: int, w: int, h: int, v: View, theme: Theme) -> None:
    """The argument behind the newest event, in full, until the next one lands."""
    found = v.s.moment(v.now)
    w = min(w, 132)
    if v.s.fatal or not found:
        return
    kind, thing, _ = found
    if kind == "hit":
        end = agent_name(c, x, y, thing.agent, theme)
        end = c.text(end, y, " on ", theme.dim)
        concept = v.s.concepts[thing.slot]
        end = c.text(end, y, f"{thing.slot} {concept.called(v.now)}", theme.text, attr=BOLD) + 2
        end = c.text(end, y, f" {thing.tag.upper()} ", 0xFFFFFF, theme.stamp, BOLD) + 1
        end = c.text(end, y, thing.severity.lower(), theme.damage) + 3
        if thing.urls and c.w - end - x > 20:
            c.text(end, y, short_url(thing.urls[0], min(48, x + w - end)), theme.dim)
        body = wrap(thing.argument, w, h - 1)
    elif kind == "kill":
        end = c.text(x, y, f"{thing.slot} {thing.codename}", theme.text, attr=BOLD | STRIKE)
        c.text(end + 2, y, GAVE_UP, theme.damage_text, attr=BOLD)
        body = wrap(thing.reason, w, h - 1)
    elif kind == "mutation":
        end = c.text(x, y, f"{thing.slot} {thing.codename}", theme.text, attr=BOLD)
        c.text(end + 2, y, rebuilt(thing), theme.accent, attr=BOLD)
        body = wrap("  ".join(change.words for change in thing.changes), w, h - 1)
    elif kind == "vote":
        end = agent_name(c, x, y, thing.voter, theme)
        end = c.text(end, y, " ranks them ", theme.dim)
        for i, slot in enumerate(thing.ranking):
            name = v.s.concepts[slot].codename if slot in v.s.concepts else slot
            end = c.text(end, y, fit(f"{i + 1}. {name}", x + w - end), theme.text, attr=BOLD if not i else 0) + 2
        body = wrap(thing.rationale, w, h - 1)
    elif kind == "crown":
        c.text(x, y, f"{thing.slot} {thing.codename} wins", theme.accent, attr=BOLD)
        body = wrap(why(v), w, h - 2)
        draw_votes(c, x, y + 1 + len(body), w, v, theme)
    else:
        return
    for k, line in enumerate(body):
        c.text(x, y + 1 + k, line, theme.text)


def rebuilt(concept: Concept) -> str:
    return f"Rebuilt +{concept.gained}" if concept.gained > 0 else "Rebuilt"


def why(v: View) -> str:
    """One judge's reason for the champion, in that judge's words."""
    ballot = v.s.reason()
    if not ballot:
        return f"Decided by {v.s.decided_by}."
    place = "first" if ballot.ranking[0] == v.s.champion else "high"
    return f"{NAMES[ballot.voter]} put it {place}: {ballot.rationale}"


def draw_votes(c: Canvas, x: int, y: int, w: int, v: View, theme: Theme) -> int:
    """How each model placed the champion, by name, and the rule that makes it fair. Returns the row after."""
    end = x
    for ballot in v.s.votes.values():
        if v.s.champion in ballot.ranking:
            if end + 14 > x + w:
                end, y = x, y + 1
            place = PLACES[ballot.ranking.index(v.s.champion)]
            end = agent_name(c, end, y, ballot.voter, theme, 0)
            end = c.text(end + 1, y, place, theme.text, attr=BOLD) + 3
    if cells(OWN_VOTES) <= x + w - end:
        c.text(end, y, OWN_VOTES, theme.dim)
        return y + 1
    lines = wrap(OWN_VOTES, w, 2)
    for k, line in enumerate(lines):
        c.text(x, y + 1 + k, line, theme.dim)
    return y + 1 + len(lines)


def draw_pitch(c: Canvas, x: int, y: int, w: int, lines: int, concept: Concept, v: View, theme: Theme, color: int) -> int:
    """The one-liner. A rebuilt one is crossed out first, then its successor is typed in its place."""
    text, struck, left = concept.pitch(v.now)
    rows = wrap(text, w, lines)
    for k, row in enumerate(rows):
        c.text(x, y + k, row[: max(0, left)], theme.damage_text if struck else color, attr=STRIKE if struck else 0)
        left -= len(row) + 1
    return len(rows)


def draw_draft(c: Canvas, x: int, y: int, w: int, h: int, v: View, theme: Theme, hot: int) -> None:
    """The blueprint while it is being written: its words arrive hot and cool as they settle."""
    seconds = max(0, v.elapsed_ms - v.s.round_ms) // 1000
    end = c.text(x, y, "The blueprint is being written", theme.accent, attr=BOLD)
    c.text(end + 3, y, f"{seconds // 60}:{seconds % 60:02}", theme.dim)
    looks = v.s.draft_searches[-3:][::-1] if h > 9 else v.s.draft_searches[-1:]
    room = h - 2 - (len(looks) + 1 if looks else 0)
    rows = flow(v.s.draft_shown(v.now), w)[-max(1, room) :]
    behind = 0  # characters written since
    for k in range(len(rows) - 1, -1, -1):
        row, heading = rows[k]
        px = c.text(x, y + 2 + k, row, theme.text, attr=BOLD if heading else 0)
        for char in reversed(row) if behind < 90 and row.isascii() else ():
            px -= cells(char)
            c.text(px, y + 2 + k, char, mix(hot, theme.text, behind / 90), attr=BOLD if heading else 0)
            behind += 1
        behind += 1
    if not rows:
        c.text(x, y + 2, fit("Reading the attacks, the votes and your rules first.", w), theme.dim)
    for k, look in enumerate(looks):
        c.text(x, y + h - len(looks) + k, ("looking up " if look.kind == "search" else "reading ") + quote(look, w - 11), theme.dim)


class WhisperBar(Input):
    """The one place to type a rule. Enter applies it from the next round; a leading ! restarts this round."""

    BINDINGS = [Binding("escape", "leave", "Back to the arena")]

    def __init__(self, hint: str = "Type / to add a rule. It applies next round; start with ! to restart now.") -> None:
        super().__init__(
            placeholder=hint,
            id="whisper", compact=True, select_on_focus=False,
        )  # fmt: skip

    def action_leave(self) -> None:
        self.screen.set_focus(None)
        self.app.release_reveal()

    @staticmethod
    def parse(value: str) -> tuple[str, bool] | None:
        """(text, hard steer) or None when there is nothing to send."""
        value = value.strip().removeprefix("/").strip()  # "/" opens the bar, also out of habit when it is open
        hard = value.startswith("!")
        text = value[1:].strip() if hard else value
        return (text, hard) if text else None


class KeyLine(Static):
    """The keys that work right now, and nothing else."""

    shown = None

    def show(self, keys: Sequence[tuple[str, str]], key: str, words: str) -> None:
        if (keys, key, words) == self.shown:
            return
        self.shown = (keys, key, words)
        line = Text(no_wrap=True, overflow="ellipsis")
        for i, (name, what) in enumerate(keys):
            line.append("   " if i else "")
            line.append(name, Style(color=key, bold=True))
            line.append(f" {what}" if name else what, Style(color=words))
        self.update(line)
