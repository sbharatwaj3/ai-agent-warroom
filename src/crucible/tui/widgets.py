"""Pieces every stage shares: progress, rule chips, web scout, directives, the whisper bar and the key line."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from rich.style import Style
from rich.text import Text
from textual.binding import Binding
from textual.widgets import Input, Static

from crucible.contracts import AgentId

from .arena_canvas import BOLD, STRIKE, Canvas, mix
from .state import Agent, Hit, Search
from .text import cells, fit, short_url, tail, wrap
from .theme import GLYPHS, NAMES, STATE_WORDS, Theme, View

LIT = 5.0  # seconds a fired rule or a new directive takes to cool down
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
    i = y * c.w + ((c.w - (b - a)) // 2 if flush_right is None else flush_right - (b - a))
    for mine, theirs in ((c.ch, scratch.ch), (c.fg, scratch.fg), (c.bg, scratch.bg), (c.at, scratch.at)):
        mine[i : i + b - a] = theirs[a:b]


def bar(c: Canvas, x: int, y: int, w: int, value: float, was: float, fill: int, lost: int, track: int) -> None:
    """A thin integrity line. The part just lost stays visible in `lost` until the value has settled."""
    full, ghost = value / 100 * w, was / 100 * w
    for i in range(w):
        color = fill if i + 0.5 <= full else lost if i + 0.5 <= ghost else track
        c.text(x + i, y, "━" if color != track else "─", color)


def flags(v: View) -> str:
    """Words the header must carry whenever they are true."""
    return "  ".join(w for w in ("mock run" if v.s.mock else "", v.replay) if w)


def quote(search: Search, width: int) -> str:
    return f"“{fit(search.text, width - 2)}”" if search.kind == "search" else short_url(search.text, width)


def tag_words(hit: Hit) -> str:
    return hit.tag.lower()


def agent_name(c: Canvas, x: int, y: int, agent: AgentId | None, theme: Theme, attr: int = BOLD) -> int:
    if agent is None:
        return c.text(x, y, "A rival", theme.text, attr=attr)
    color = theme.agents[agent][0]
    return c.text(x, y, f"{GLYPHS[agent]} {NAMES[agent]}", color, attr=attr)


def doing(agent: Agent) -> tuple[str, str]:
    """(short state, the detail under it), without saying the same thing twice."""
    word = STATE_WORDS[agent.state]
    if agent.kind == "status" and agent.line.lower().startswith(word) and len(agent.line) < 24:
        return agent.line[0].lower() + agent.line[1:], ""
    return word, agent.line


def draw_chips(c: Canvas, x: int, y: int, w: int, v: View, theme: Theme) -> None:
    """Rules that fired, newest first. A fresh one is lit and cools down to plain dim words."""
    end = x + w
    for rule in reversed(v.s.rules.values()):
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


def draw_scout(c: Canvas, x: int, y: int, w: int, v: View, theme: Theme) -> None:
    """This round's look-ups on one line, newest on the left."""
    seen = [q for q in reversed(v.s.searches) if q.at >= v.s.round_at]
    end = x + w
    for i, search in enumerate(seen):
        room = end - x - 3
        if room < 24:
            return
        fade = min(0.6, i * 0.2)
        x = c.text(x, y, GLYPHS[search.agent] + " ", mix(theme.agents[search.agent][0], theme.bg, fade))
        x = c.text(x, y, quote(search, min(56, room)), mix(theme.text, theme.dim, min(1.0, i * 0.7))) + 3


def draw_directives(c: Canvas, x: int, y: int, w: int, v: View, theme: Theme, lead: str = "You asked: ") -> None:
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
        label = f" {fit(directive.text, min(60, room - 2))} "
        ground = mix(theme.raised, theme.accent, heat)
        c.text(x, y, label, theme.bg if heat > 0.45 else theme.text, ground)
        x += cells(label) + 1


def draw_places(c: Canvas, x: int, y: int, slot: str, v: View, theme: Theme) -> None:
    """Where each voter put this finalist, once their ballot is on show."""
    for ballot in v.s.votes.values():
        if ballot.cue.at <= v.now and slot in ballot.ranking:
            place = ("1st", "2nd", "3rd")[ballot.ranking.index(slot)]
            x = c.text(x, y, GLYPHS[ballot.voter] + " ", theme.agents[ballot.voter][0])
            x = c.text(x, y, place, theme.text if place == "1st" else theme.dim) + 2


def draw_bench(c: Canvas, x: int, y: int, w: int, v: View, theme: Theme) -> None:
    """All three models on one line: who, doing what, and the newest words of it."""
    each = w // max(1, len(v.s.agents)) - 3
    for agent in v.s.agents.values():
        word, detail = doing(agent)
        end = agent_name(c, x, y, agent.id, theme)
        end = c.text(end + 1, y, fit(word, each - (end - x) - 1), theme.text if agent.working else theme.dim)
        room = x + each - end - 1
        if agent.working and room > 12:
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
        end = c.text(end, y, f"{thing.slot} {concept.codename}", theme.text, attr=BOLD) + 2
        end = c.text(end, y, f" {thing.tag} ", 0xFFFFFF, theme.stamp, BOLD) + 1
        end = c.text(end, y, thing.severity.lower(), theme.damage) + 3
        if thing.urls and c.w - end - x > 20:
            c.text(end, y, short_url(thing.urls[0], min(48, x + w - end)), theme.dim)
        body = wrap(thing.argument, w, h - 1)
    elif kind == "kill":
        end = c.text(x, y, f"{thing.slot} {thing.codename}", theme.text, attr=BOLD | STRIKE)
        c.text(end + 1, y, "is out", theme.damage, attr=BOLD)
        body = wrap(thing.reason, w, h - 1)
    elif kind == "mutation":
        c.text(x, y, f"{thing.slot} {thing.codename}", theme.text, attr=BOLD)
        c.text(x + cells(thing.codename) + 3, y, "changed to survive", theme.accent)
        body = wrap(" ".join(thing.mutations), w, h - 1)
    elif kind == "vote":
        end = agent_name(c, x, y, thing.voter, theme)
        end = c.text(end, y, " ranks them ", theme.dim)
        for i, slot in enumerate(thing.ranking):
            name = v.s.concepts[slot].codename if slot in v.s.concepts else slot
            end = c.text(end, y, fit(f"{i + 1}. {name}", x + w - end), theme.text, attr=BOLD if not i else 0) + 2
        body = wrap(thing.rationale, w, h - 1)
    elif kind == "crown":
        end = c.text(x, y, f"{thing.codename} wins", theme.accent, attr=BOLD) + 2
        c.text(end, y, f"decided by {v.s.decided_by}", theme.dim)
        body = wrap(thing.one_liner, w, h - 1)
    else:
        return
    for k, line in enumerate(body):
        c.text(x, y + 1 + k, line, theme.text)


class WhisperBar(Input):
    """The one place to type. Enter asks for the next round; a leading ! restarts this round now."""

    BINDINGS = [Binding("escape", "leave", "Back to the arena")]

    def __init__(self) -> None:
        super().__init__(
            placeholder="Press / to whisper.  Enter: heard next round.  !text: restart this round with it",
            id="whisper", compact=True, select_on_focus=False,
        )  # fmt: skip

    def action_leave(self) -> None:
        self.screen.set_focus(None)

    @staticmethod
    def parse(value: str) -> tuple[str, bool] | None:
        """(text, hard steer) or None when there is nothing to send."""
        value = value.strip()
        hard = value.startswith("!")
        text = value[1:].strip() if hard else value
        return (text, hard) if text else None


class KeyLine(Static):
    """The keys that work right now, and nothing else."""

    def show(self, keys: Sequence[tuple[str, str]], key: str, words: str) -> None:
        line = Text(no_wrap=True, overflow="ellipsis")
        for i, (name, what) in enumerate(keys):
            line.append("   " if i else "")
            line.append(name, Style(color=key, bold=True))
            line.append(f" {what}", Style(color=words))
        self.update(line)
