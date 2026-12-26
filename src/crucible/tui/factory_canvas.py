"""What the four floors share: who is working, what broke, what is being written, and the frame around it all."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from math import sin

from crucible.contracts import AgentId, AgentVisualState, NodeStatus, ProviderQuotaStatus

from .arena_canvas import BOLD, Canvas, legible, mix
from .build_state import Blow, BuildState, Part
from .icons import WIDTH, draw_emblem
from .state import ease
from .text import cells, fit, wrap
from .theme import GLYPHS, NAMES, Theme
from .widgets import right

S = NodeStatus
CRIMSON = 0xF0435A
WALL_CLOCK = time.time  # replaced in tests


@dataclass
class Floor:
    """One moment of a build, as every room is handed it."""

    s: BuildState
    now: float
    elapsed_ms: int = 0
    replay: str = ""
    chosen: str = ""  # the part whose details are open

    @property
    def clock(self) -> str:
        seconds = self.elapsed_ms // 1000
        if seconds >= 3600:
            return f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"
        return f"{seconds // 60:02}:{seconds % 60:02}"


def noise(*key: int) -> float:
    """0..1, the same every time for the same key."""
    n = 2166136261
    for k in key:
        n = (n ^ (k & 0xFFFFFFFF)) * 16777619 & 0xFFFFFFFF
        n ^= n >> 13
    return (n * 2654435761 & 0xFFFFFFFF) / 0xFFFFFFFF


def seed(part: Part) -> int:
    return sum(ord(ch) * (i + 7) for i, ch in enumerate(part.id))


def builder_ink(part: Part, t: Theme) -> tuple[int, int]:
    return t.agents.get(part.builder, (t.accent, t.accent))


def status_ink(part: Part, now: float, t: Theme) -> int:
    status = part.status(now)
    if status in (S.BOUNCED, S.ESCALATED, S.GAUNTLET, S.TRIAGE):
        return t.damage_text
    return t.dim if status in (S.PENDING, S.FAILED) else t.text


def needs(f: Floor, part: Part) -> str:
    """What a waiting part waits for."""
    missing = [f.s.parts[d].title for d in part.depends_on if d in f.s.parts and f.s.parts[d].status(f.now) is not S.MERGED]
    if not missing:
        return "waiting for a free model"
    return f"waits for {missing[0]}" if len(missing) == 1 else f"waits for {len(missing)} parts"


def caption(f: Floor, part: Part) -> str:
    """Its status in words, with who is behind it."""
    step = part.step(f.now)
    if step.status is S.PENDING:
        return needs(f, part)
    if step.status is S.GAUNTLET:
        by = step.holder or part.reviewer
        return f"{NAMES[by]} attacks it" if by else "under attack"
    if step.status is S.MERGED:
        return f"joined, {part.tests} tests" if part.tests else "joined"
    if step.status in (S.BUILDING, S.CONTRACT) and (step.holder or part.builder):
        return f"{NAMES[step.holder or part.builder]} builds it"
    return part.words(f.now)


def ago(blow: Blow, now: float) -> float | None:
    """Seconds since it was judged, or None before that."""
    return now - blow.judged if blow.judged is not None and blow.judged <= now else None


def supports(f: Floor, part: Part) -> list[str]:
    """What a part stands on directly: without what one of its other supports already stands on."""

    def under(node: str, seen: set[str]) -> set[str]:
        for d in f.s.parts[node].depends_on:
            if d in f.s.parts and d not in seen:
                seen.add(d)
                under(d, seen)
        return seen

    sources = [d for d in part.depends_on if d in f.s.parts and d != part.id]
    covered = set().union(*(under(d, set()) for d in sources)) if sources else set()
    return [d for d in sources if d not in covered] or sources


def route(start: tuple[int, int], end: tuple[int, int], bend: int, lane: int | None = None, out: int = 2) -> list[tuple[int, int]]:
    """The pixels of a line with square corners that turns just before its end. One that has to pass other columns
    takes the `lane` (a pixel row) below them, so that it never seems to run into something it skips."""
    (x0, y0), (x1, y1) = start, end
    turns = [(x0, y0), (bend, y0), (bend, y1), (x1, y1)]
    if lane is not None:
        turns = [(x0, y0), (x0 + out, y0), (x0 + out, lane), (bend, lane), (bend, y1), (x1, y1)]
    path = []
    for (ax, ay), (bx, by) in zip(turns, turns[1:], strict=False):
        dx, dy = (bx > ax) - (bx < ax), (by > ay) - (by < ay)
        while (ax, ay) != (bx, by):
            path.append((ax, ay))
            ax, ay = (ax + dx, ay) if ax != bx else (ax, ay + dy)
    return path


BEAT = 1.35  # seconds between two strikes of an attack
FLIGHT = 0.6  # of which a strike is in the air


def strikes(blow: Blow, now: float) -> tuple[float, float]:
    """(flight 0..1 of the strike in the air, seconds since the last one landed). Flight is 0 between two."""
    age = now - blow.at
    if blow.judged is not None and now >= blow.judged:
        return 0.0, now - blow.judged
    beat = age % BEAT
    landed = beat - FLIGHT if beat >= FLIGHT else beat + BEAT - FLIGHT if age >= BEAT else 99.0
    return (beat / FLIGHT if beat < FLIGHT else 0.0), landed


def title_row(c: Canvas, m: int, y: int, f: Floor, t: Theme) -> None:
    end = right(c, c.w - m, y, f.clock, t.text) - 2
    flags = "  ".join(w for w in ("demo" if f.s.mock else "", f.replay) if w)
    if flags:
        end = right(c, end, y, flags, t.accent) - 2
    joined, total = f.s.counts(f.now)
    if total:
        end = right(c, end, y, f"{joined} of {total} joined", t.dim) - 2
    x = c.text(m, y, f.s.name or "crucible", t.accent, attr=BOLD) + 2
    c.text(x, y, fit(f.s.summary or f.s.request, end - x - 1), t.text)


def resting(agent: AgentId, f: Floor) -> str:
    rest = f.s.rests[agent]
    if rest.status is ProviderQuotaStatus.OFFLINE:
        return "out: not signed in or not working"
    if not rest.until_ms:
        return "resting, at its limit"
    left = rest.until_ms / 1000 - WALL_CLOCK()
    until = f"{datetime.fromtimestamp(rest.until_ms / 1000):%H:%M}"
    return f"resting until {until}" + (f", {left / 60:.0f} min" if 0 < left < 5400 else "")


def score(agent: AgentId, f: Floor) -> str:
    built, broke = f.s.joined_by.get(agent, 0), f.s.breaks_by.get(agent, 0)
    words = [f"{built} built"] if built else []
    if broke:
        words.append(f"{broke} broken")
    return ", ".join(words)


def draw_crew(c: Canvas, m: int, y: int, f: Floor, t: Theme, big: bool) -> dict[AgentId, tuple[int, int]]:
    """Who is here and what they are doing. Returns the cell under each emblem, where its beams start."""
    agents = list(f.s.agents.values())
    each = (c.w - 2 * m) // max(1, len(agents))
    size, ports = WIDTH[big], {}
    for i, agent in enumerate(agents):
        x = m + i * each
        rest, busy = f.s.rests.get(agent.id), f.s.doing(agent.id, f.now)
        attacking = busy and busy[1].status is S.GAUNTLET
        state = AgentVisualState.ERROR if rest else (
            AgentVisualState.ATTACKING if attacking else AgentVisualState.DRAFTING) if busy else AgentVisualState.IDLE
        draw_emblem(c, x, y, agent.id, state, t, f.now, big)
        ports[agent.id] = (x + size // 2, y + (5 if big else 3))
        tx, w = x + size + (3 if big else 1), each - size - (5 if big else 2)
        row = y + (0 if big else 0)
        end = c.text(tx, row, NAMES[agent.id], t.agents[agent.id][0] if not rest else t.dim, attr=BOLD)
        if agent.model and end - tx + 1 + cells(agent.model) <= w:
            c.text(end + 1, row, agent.model, t.dim)
        if rest:
            c.text(tx, row + 1, fit(resting(agent.id, f), w), t.accent)
        elif busy:
            part, step = busy
            verb = {S.GAUNTLET: "attacks", S.BOUNCED: "repairs", S.DUELING: "duels over", S.TRIAGE: "judges"}.get(step.status, "builds")
            c.text(tx, row + 1, fit(f"{verb} {part.title}", w), t.damage_text if attacking else t.text)
            if agent.line:
                c.text(tx, row + 2, fit(agent.line, w), t.dim)
        else:
            c.text(tx, row + 1, "finished" if f.s.finished else "free", t.dim)
        if big and (told := score(agent.id, f)):
            c.text(tx, row + 3, told, t.dim)
    return ports


def draw_break(c: Canvas, m: int, y: int, w: int, rows: int, f: Floor, t: Theme) -> None:
    """The newest thing that broke, in one sentence; before anything has, what the chosen or busiest part is for."""
    if found := f.s.newest_break(f.now):
        part, blow = found
        fixed = part.status(f.now) in (S.MERGED, S.GAUNTLET)
        x = m
        if blow.agent:
            x = c.text(x, y, f"{GLYPHS[blow.agent]} {NAMES[blow.agent]}", t.agents[blow.agent][0], attr=BOLD)
            x = c.text(x, y, " broke ", t.dim)
        else:
            x = c.text(x, y, "Rejected: ", t.dim)
        x = c.text(x, y, part.title, t.text, attr=BOLD) + 2
        if fixed:
            c.text(x, y, " REPAIRED ", legible(0xFFFFFF, mix(t.bg, t.accent, 0.35), 4.5), mix(t.bg, t.accent, 0.35), BOLD)
        else:
            x = c.text(x, y, " PROVEN BY A TEST ", 0xFFFFFF, t.stamp, BOLD)
        for i, line in enumerate(wrap(blow.what, min(w, 110), rows - 1)):
            c.text(m, y + 1 + i, line, t.text)
        return
    busy = next((p for p in f.s.parts.values() if p.status(f.now) in (S.BUILDING, S.CONTRACT, S.GAUNTLET, S.DUELING)), None)
    if busy:
        x = c.text(m, y, busy.title, t.text, attr=BOLD)
        for i, line in enumerate(wrap(busy.blurb, min(w, 110), rows - 1)):
            c.text(m, y + 1 + i, line, t.dim)


def draw_ticker(c: Canvas, m: int, y: int, w: int, rows: int, f: Floor, t: Theme) -> None:
    """The newest files and test runs, newest at the bottom."""
    shown = [tick for tick in f.s.ticks if tick.at <= f.now][-rows:]
    for i, tick in enumerate(shown):
        fresh = 1 - ease((f.now - tick.at) / 4)
        x = m
        if tick.agent:
            x = c.text(x, y + i, f"{GLYPHS[tick.agent]} ", t.agents[tick.agent][0])
        mark = "" if tick.good is None else "✓ " if tick.good else "✗ "
        where = f"{tick.part}: " if tick.part else ""
        ink = t.damage_text if tick.good is False else mix(t.dim, t.text, fresh)
        c.text(x, y + i, fit(f"{mark}{where}{tick.text}", w - (x - m)), ink)


def draw_rules(c: Canvas, m: int, y: int, w: int, f: Floor, t: Theme) -> None:
    if f.s.directives:
        at, text, hard = f.s.directives[-1]
        x = c.text(m, y, "Your rule, started over: " if hard else "Your rule: ", t.dim)
        c.text(x, y, fit(text, w - x + m), mix(t.accent, t.text, ease((f.now - at) / 5)))


def beam(c: Canvas, a: tuple[float, float], b: tuple[float, float], flight: float, color: int, lift: float = 0.25) -> None:
    """A strike between two PIXELS: a white head and a crimson tail that keeps its owner's colour at the end."""
    if not flight:
        return
    n = max(8, int(abs(b[0] - a[0]) + abs(b[1] - a[1])))
    head = int(n * ease(flight))
    tail = max(10, n // 3)
    for k in range(max(0, head - tail), head + 1):
        s = k / n
        x = a[0] + (b[0] - a[0]) * s
        y = a[1] + (b[1] - a[1]) * s - 4 * s * (1 - s) * lift * abs(b[0] - a[0]) * 0.4
        near = 1 - (head - k) / tail
        ink = 0xFFFFFF if near > 0.93 else mix(color, CRIMSON, near)
        c.spark(round(x), round(y), ink, 0.25 + 0.75 * near)
        c.spark(round(x), round(y) + 1, ink, 0.12 + 0.55 * near)


def sparks(c: Canvas, x: float, y: float, age: float, key: int, color: int, count: int = 14, reach: float = 9.0) -> None:
    """Thrown up at pixel (x, y) `age` seconds ago; they fall again."""
    if not 0 <= age < 1.1:
        return
    for i in range(count):
        speed = 0.45 + 0.55 * noise(key, i, 1)
        dx = (noise(key, i, 2) - 0.5) * 2 * reach * speed * age * 1.6
        dy = -reach * speed * age * 1.7 + 11 * age * age
        c.spark(round(x + dx), round(y + dy), mix(0xFFFFFF, color, min(1.0, age * 1.7)), max(0.0, 1 - age / 1.1))


def pulse(now: float, rate: float = 1.0) -> float:
    return 0.5 + 0.5 * sin(now * rate * 6.283)


def light(c: Canvas, sources: list[tuple[float, float, float, int, float]], y0: int, y1: int) -> None:
    """Warm the empty ground: (cell x, cell y, radius in cells, colour, strength 0..1). Rows y0..y1 only.
    Call it before anything is drawn there."""
    for x, y, radius, color, strength in sources:
        if strength <= 0.02:
            continue
        for row in range(max(y0, int(y - radius / 2)), min(y1, int(y + radius / 2) + 1)):
            dy = ((row + 0.5 - y) * 2 / radius) ** 2
            base = row * c.w
            for col in range(max(0, int(x - radius)), min(c.w, int(x + radius) + 1)):
                away = ((col + 0.5 - x) / radius) ** 2 + dy
                if away < 1:
                    i = base + col
                    c.fg[i] = c.bg[i] = mix(c.bg[i], color, strength * (1 - away) ** 2)


def embers(c: Canvas, x: float, y: float, spread: float, now: float, key: int, color: int, count: int, rise: float = 16) -> None:
    """Sparks that drift up from pixel row y, each on its own endless round."""
    for i in range(count):
        life = 1.8 + 2.4 * noise(key, i, 5)
        phase = now / life + noise(key, i, 6)
        age, turn = phase % 1, int(phase)
        px = x + (noise(key, i, turn) - 0.5) * 2 * spread + sin(phase * 5 + i) * 1.6
        c.spark(round(px), round(y - age * rise * (0.6 + 0.6 * noise(key, i, 8))), mix(color, CRIMSON, age * 0.5), (1 - age) * 0.85)
