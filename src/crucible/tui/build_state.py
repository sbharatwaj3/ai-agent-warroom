"""Everything the interface knows about a build, from its events only. No Textual here.

As in the debate, facts are true the moment they arrive but take time to show: each part has a timeline of
`Step`s whose `at` may lie a little ahead, so that a burst of events still reads as one thing after another.
Every drawing is a pure function of (state, now).
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from math import exp

from crucible.contracts import (
    ASSEMBLY,
    FAMILIES,
    FOUNDATION,
    STATUS_WORDS,
    AgentId,
    AgentVisualState,
    ArenaEvent,
    ArenaMode,
    BuildDebrief,
    NodeStatus,
    ProviderQuotaStatus,
)

from .state import Agent, clean, ease

S = NodeStatus
WORKING = (S.CONTRACT, S.BUILDING, S.BOUNCED, S.TRIAGE)
HOLD = {S.GAUNTLET: 2.6, S.BOUNCED: 3.4, S.MERGED: 2.0, S.TRIAGE: 1.5, S.ESCALATED: 2.5}  # shortest time a step shows
SETTLE = 1.1  # seconds the level of a part takes to change
FLOW = 1.6  # seconds the metal needs from one part to the next
_JARGON = re.compile(r"\b\w*(?:Error|Exception|Failure)(?: \[\w+\])?: ?|^E\s+")
_TEST_RUN = re.compile(r"\bpytest\b|--test\b|\b(?:npm|pnpm|yarn|cargo|go) (?:run )?test\b|\bjest\b|\bvitest\b")


def plain(cause: str) -> str:
    """What a failing test says, without the words of its machinery."""
    words = _JARGON.sub("", clean(cause)).strip(" .:")
    return words[:1].upper() + words[1:]


def tests(n: int) -> str:
    return f"{n} test" if n == 1 else f"{n} tests"


VERBS = {"edit": "writes", "run": "runs", "read": "reads", "search": "looks up"}


@dataclass(slots=True)
class Step:
    at: float
    status: NodeStatus
    holder: AgentId | None = None
    bounce: int = 0
    reason: str = ""


@dataclass(slots=True)
class Blow:
    """One hostile review: it starts, and later it has broken something or not."""

    at: float
    agent: AgentId | None
    file: str = ""
    title: str = ""
    judged: float | None = None
    broke: bool = False
    what: str = ""  # one readable line: what broke, or what the reviewer said
    excerpt: str = ""
    tests: int = 0


@dataclass(slots=True)
class Cell:
    at: float
    passed: bool
    run: int
    failed: int
    excerpt: str


@dataclass(slots=True)
class Duel:
    at: float
    contestants: list[AgentId]
    cells: dict[tuple[AgentId, AgentId], Cell] = field(default_factory=dict)  # (attacker, defender)
    edits: dict[AgentId, int] = field(default_factory=dict)
    last: dict[AgentId, str] = field(default_factory=dict)
    winner: AgentId | None = None
    won_at: float = 0.0
    decided_by: str = ""
    rates: dict[AgentId, float] = field(default_factory=dict)
    latency: dict[AgentId, float] = field(default_factory=dict)


@dataclass(slots=True)
class Part:
    id: str
    title: str
    blurb: str
    wave: int
    depends_on: list[str]
    reviewer: AgentId | None
    builder: AgentId | None
    is_duel: bool = False
    high_risk: bool = False
    max_bounces: int = 2
    checks: list[str] = field(default_factory=list)
    files_owned: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    levels: list[tuple[float, float]] = field(default_factory=lambda: [(0.0, 0.0)])
    blows: list[Blow] = field(default_factory=list)
    files: int = 0
    edited: list[tuple[float, str]] = field(default_factory=list)
    commit: str = ""
    lines: tuple[int, int] = (0, 0)
    tests: int = 0
    duel: Duel | None = None
    worktree: str = ""

    @property
    def fact(self) -> Step:
        """The newest step, shown yet or not."""
        return self.steps[-1]

    def step(self, now: float) -> Step:
        """The step on show."""
        return next((s for s in reversed(self.steps) if s.at <= now), self.steps[0])

    def status(self, now: float) -> NodeStatus:
        return self.step(now).status

    def since(self, now: float) -> float:
        return now - self.step(now).at

    def level(self, now: float) -> float:
        """How much of it stands, 0..1. Nobody knows how far a model is, so this only says that it is moving:
        every file adds a share of what is missing, and it never looks finished before it is."""
        shown = 0.0
        for at, value in self.levels:
            if at > now:
                break
            shown += (value - shown) * ease((now - at) / SETTLE)
        if self.status(now) in WORKING:
            shown += max(0.0, 0.86 - shown) * (1 - exp(-self.since(now) / 260))
        return min(1.0, shown)

    def joined(self, now: float) -> float | None:
        """Seconds since it became part of the whole."""
        step = self.step(now)
        return now - step.at if step.status is S.MERGED else None

    def under_attack(self, now: float) -> Blow | None:
        if self.status(now) is not S.GAUNTLET:
            return None
        return next((b for b in reversed(self.blows) if b.at <= now), None)

    def broken(self, now: float) -> Blow | None:
        """The failure that is still open, if any."""
        status = self.status(now)
        if status is S.GAUNTLET:  # it has only just happened, and the part has not gone back yet
            blow = self.under_attack(now)
            return blow if blow and blow.broke and (blow.judged or now) < now else None
        if status not in (S.BOUNCED, S.TRIAGE, S.ESCALATED):
            return None
        return next((b for b in reversed(self.blows) if b.broke and (b.judged or 0) <= now), None)

    def mended(self, blow: Blow, now: float) -> bool:
        """Whether this failure has been answered: the part went back for it and came out again."""
        if self.status(now) is S.MERGED:
            return True
        back = [s.at for s in self.steps if s.status in (S.BOUNCED, S.TRIAGE) and (blow.judged or 0) - 4 < s.at <= now]
        return bool(back) and self.status(now) is S.GAUNTLET and self.step(now).at > max(back)

    def repaired(self, now: float) -> float:
        """How far the open failure has been mended, 0..1: every file touched since then is a third of it."""
        blow = self.broken(now)
        if not blow:
            return 1.0
        return min(1.0, sum(ease((now - at) / 0.8) for at, _ in self.edited if (blow.judged or 0) < at <= now) / 3)

    def words(self, now: float) -> str:
        step = self.step(now)
        text = STATUS_WORDS[step.status]
        if step.status is S.BOUNCED:
            return f"broken, fix {max(1, step.bounce)} of {self.max_bounces}"
        return text


@dataclass(slots=True)
class Tick:
    """One line of the ticker."""

    at: float
    agent: AgentId | None
    text: str
    part: str
    good: bool | None = None


@dataclass(slots=True)
class Rest:
    status: ProviderQuotaStatus
    until_ms: int
    reason: str


class BuildState:
    def __init__(self) -> None:
        self.name = ""
        self.request = ""
        self.kind = "build"
        self.mock = self.resumed = False
        self.mode = ArenaMode.WARROOM
        self.repo = ""
        self.summary = ""
        self.packages: list[str] = []
        self.calls = (0, 0)
        self.uncommitted = 0
        self.stack = ""
        self.agents = {a: Agent(a) for a in FAMILIES}
        self.rests: dict[AgentId, Rest] = {}
        self.joined_by: dict[AgentId, int] = {}
        self.breaks_by: dict[AgentId, int] = {}
        self.parts: dict[str, Part] = {}
        self.architect: AgentId | None = None
        self.planned_at: float | None = None
        self.gate_open = False
        self.approved: bool | None = None
        self.began = 0.0
        self.work_at: float | None = None  # when the first part started
        self.ticks: deque[Tick] = deque(maxlen=200)
        self.directives: list[tuple[float, str, bool]] = []
        self.errors: list[str] = []
        self.debrief: BuildDebrief | None = None
        self.done_at: float | None = None
        self.fatal: str | None = None
        self.finished = False
        self.export_dir = ""
        self.last_ms = self.began_ms = 0
        self.last_at = 0.0
        self.busy_until = 0.0

    # --- reading ---------------------------------------------------------------------------------

    @property
    def active(self) -> bool:
        """The floor has something to show."""
        return self.work_at is not None

    def columns(self) -> list[list[Part]]:
        """The parts by how much has to stand before them."""
        depth: dict[str, int] = {}

        def deep(part: Part, trail: tuple[str, ...] = ()) -> int:
            if part.id not in depth:
                needs = [self.parts[d] for d in part.depends_on if d in self.parts and d not in trail]
                depth[part.id] = 1 + max((deep(p, (*trail, part.id)) for p in needs), default=-1)
            return depth[part.id]

        for part in self.parts.values():
            deep(part)
        last = max(depth.values(), default=0)
        if ASSEMBLY in depth and last:
            depth[ASSEMBLY] = max(depth[ASSEMBLY], 1 + max((d for k, d in depth.items() if k != ASSEMBLY), default=0))
        out: list[list[Part]] = [[] for _ in range(max(depth.values(), default=-1) + 1)]
        for part in self.parts.values():
            out[depth[part.id]].append(part)
        return out

    def between(self) -> list[Part]:
        """The parts proper, without the base and the assembly."""
        return [p for p in self.parts.values() if p.id not in (FOUNDATION, ASSEMBLY)]

    def doing(self, agent: AgentId, now: float) -> tuple[Part, Step] | None:
        """What a model is busy with, as shown."""
        for part in self.parts.values():
            step = part.step(now)
            if step.holder is agent and step.status not in (S.PENDING, S.MERGED, S.ESCALATED, S.FAILED):
                return part, step
            if step.status is S.DUELING and part.duel and agent in part.duel.contestants and not part.duel.winner:
                return part, step
        return None

    def duelling(self, now: float) -> Part | None:
        """A duel to watch: from its start until a moment after its winner is known."""
        for part in self.parts.values():
            if part.duel and part.duel.at <= now and (not part.duel.winner or now - part.duel.won_at < 7):
                return part
        return None

    def newest_break(self, now: float) -> tuple[Part, Blow] | None:
        found = [(b.judged, p.id, p, b) for p in self.parts.values() for b in p.blows if b.broke and (b.judged or 0) <= now]
        return max(found, key=lambda f: f[:2])[2:] if found else None

    def counts(self, now: float) -> tuple[int, int]:
        return sum(p.status(now) is S.MERGED for p in self.parts.values()), len(self.parts)

    def elapsed_ms(self, now: float, live: bool) -> int:
        ms = self.last_ms - self.began_ms
        return ms + int((now - self.last_at) * 1000) if live and not self.finished and self.last_at else ms

    # --- applying events -------------------------------------------------------------------------

    def apply(self, e: ArenaEvent, now: float) -> None:
        self.last_ms, self.last_at = e.timestamp_ms, now
        if handler := getattr(self, f"_on_{e.event_type}", None):
            handler(e, e.payload, now)

    def _part(self, e: ArenaEvent) -> Part | None:
        return self.parts.get(e.node_id or "")

    def _tick(self, now: float, agent: AgentId | None, text: str, part: Part | None, good: bool | None = None) -> None:
        self.ticks.append(Tick(now, agent, clean(text), part.title if part else "", good))

    def _did(self, now: float, agent: AgentId | None, text: str, part: Part | None, good: bool | None) -> None:
        """A command is told twice, when it starts and when it ends, and a file many times. Each is one line."""
        title = part.title if part else ""
        for tick in list(self.ticks)[-6:]:
            if (tick.agent, tick.text, tick.part) == (agent, text, title) and now - tick.at < 90 and (tick.good is None or text.startswith("writes")):
                tick.good = good
                return
        self._tick(now, agent, text, part, good)

    def _busy(self, until: float) -> None:
        self.busy_until = max(self.busy_until, until)

    def _on_build_started(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.__init__()
        self.last_ms = self.began_ms = e.timestamp_ms
        self.last_at = self.began = now
        self.name, self.request, self.kind = clean(p["project_name"]), clean(p["request"]), p["entry_kind"]
        self.mock, self.resumed, self.mode = p["mock"], p.get("resumed", False), ArenaMode(p["mode"])
        self.repo = p.get("repo_path", "")
        versions = p.get("models", {})
        self.agents = {AgentId(a): Agent(AgentId(a), since=now, model=clean(versions.get(a, ""))) for a in p["agents"]}

    def _on_model_reported(self, e: ArenaEvent, p: dict, now: float) -> None:
        if agent := self.agents.get(e.agent):
            agent.model = clean(p["model"])

    def _on_plan_created(self, e: ArenaEvent, p: dict, now: float) -> None:
        plan, old = p["plan"], self.parts
        self.architect = e.agent or self.architect
        self.name, self.summary = clean(plan["project_name"]) or self.name, clean(plan["summary"])
        self.packages, self.stack = plan.get("packages", []), plan["repo"].get("stack", "")
        self.parts = {}
        for t in plan["tasks"]:
            part = old.get(t["node_id"]) or Part(t["node_id"], "", "", 0, [], None, None)
            part.title, part.blurb, part.wave = clean(t["title"]), clean(t.get("blurb", "")), t["wave"]
            part.depends_on, part.is_duel, part.high_risk = t["depends_on"], t["is_duel"], t.get("high_risk", False)
            part.max_bounces, part.checks = t["max_bounces"], [clean(c) for c in t["acceptance_checks"]]
            part.files_owned = t["owned_globs"]
            part.builder, part.reviewer = AgentId(t["assigned_builder"]), AgentId(t["assigned_reviewer"])
            if not part.steps:
                part.steps = [Step(now, S(t["status"]) if S(t["status"]) is S.MERGED else S.PENDING)]
                if part.steps[0].status is S.MERGED:
                    part.levels, part.commit = [(now, 1.0)], (t.get("commit_sha") or "")[:7]
                    part.files = len(t.get("files_changed", []))
            self.parts[part.id] = part
        if self.planned_at is None:
            self.planned_at = now

    def _on_launch_gate_ready(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.gate_open, self.calls = True, tuple(p.get("calls", (0, 0)))
        self.packages, self.uncommitted = p.get("packages", self.packages), p.get("uncommitted_files", 0)

    def _on_gate_decided(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.gate_open, self.approved = False, p["approved"]

    def _on_node_status(self, e: ArenaEvent, p: dict, now: float) -> None:
        if not (part := self._part(e)):
            return
        status, last = S(p["status"]), part.steps[-1]
        part.files = p.get("files") or part.files
        for role in ("builder", "reviewer"):
            if p.get(role):
                setattr(part, role, AgentId(p[role]))
        # Each step waits until the one before it could be seen, but never more than a few seconds.
        at = min(max(now, last.at + (HOLD.get(last.status, 0.5) if last.at > now - 10 else 0)), now + 8)
        part.steps.append(Step(at, status, e.agent, p.get("bounce", 0), clean(p.get("reason", ""))))
        if status in (S.CONTRACT, S.BUILDING, S.DUELING, S.GAUNTLET) and self.work_at is None:
            self.work_at = now
        if status in (S.CONTRACT, S.BUILDING) and part.levels[-1][1] < 0.06:
            part.levels.append((at, 0.06))
        elif status in (S.GAUNTLET, S.MERGED):
            part.levels.append((at, 1.0))
        elif status is S.BOUNCED:
            part.levels.append((at, 0.84))
        elif status is S.PENDING and last.status is not S.PENDING:  # started over by a hard steer
            part.levels.append((at, 0.0))
        self._busy(at + 3)

    def _on_agent_state(self, e: ArenaEvent, p: dict, now: float) -> None:
        if (agent := self.agents.get(e.agent)) and e.visual_state and e.visual_state is not agent.state:
            agent.was_working, agent.state, agent.since = agent.working, e.visual_state, now

    def _on_agent_stream_chunk(self, e: ArenaEvent, p: dict, now: float) -> None:
        if (agent := self.agents.get(e.agent)) and e.detail.strip():
            agent.line, agent.kind = clean(e.detail)[-400:], "stream"

    def _on_node_tool_activity(self, e: ArenaEvent, p: dict, now: float) -> None:
        part, kind, target = self._part(e), p["kind"], clean(p["target"])
        short = target.rsplit("/", 1)[-1] if kind in ("edit", "read") else "the tests" if _TEST_RUN.search(target) else target
        if agent := self.agents.get(e.agent):
            agent.line, agent.kind = f"{VERBS.get(kind, kind)} {short}", "tool"
            if not agent.working:
                agent.was_working, agent.state, agent.since = False, AgentVisualState.DRAFTING, now
        if part and kind == "edit":
            part.edited.append((now, target))
            if part.duel and not part.duel.winner and e.agent:
                part.duel.edits[e.agent] = part.duel.edits.get(e.agent, 0) + 1
                part.duel.last[e.agent] = short
            if part.fact.status in (*WORKING, S.DUELING):
                have = part.levels[-1][1]
                part.levels.append((max(now, part.levels[-1][0]), have + (0.9 - have) * 0.26 if have < 0.9 else have))
        if kind in ("edit", "run"):
            self._did(now, e.agent, f"{VERBS[kind]} {short}", part, p.get("ok"))

    def _on_scope_violation(self, e: ArenaEvent, p: dict, now: float) -> None:
        part, files = self._part(e), ", ".join(p["files"][:3])
        if part:
            part.blows.append(Blow(now, None, judged=now, broke=True, what=f"It changed files that are not its own: {files}"))
        self._tick(now, e.agent, f"touched files that are not its own: {files}", part, False)

    def _on_gauntlet_attack(self, e: ArenaEvent, p: dict, now: float) -> None:
        if not (part := self._part(e)) or part.duel and part.fact.status is S.DUELING:
            return  # what happens in a duel is shown by its cells
        blow = part.blows[-1] if part.blows and part.blows[-1].judged is None else None
        if blow is None:
            blow = Blow(max(now, part.steps[-1].at), e.agent)
            part.blows.append(blow)
        blow.file, blow.title = p.get("file", ""), clean(p.get("title", ""))
        if p.get("phase") == "running":
            self._tick(now, e.agent, f"attacks with {blow.title or blow.file or 'a test'}", part)

    def _on_gauntlet_verdict(self, e: ArenaEvent, p: dict, now: float) -> None:
        if not (part := self._part(e)):
            return
        if not part.blows or part.blows[-1].judged is not None:
            part.blows.append(Blow(max(now, part.steps[-1].at), e.agent))
        blow, proven = part.blows[-1], p.get("proven", [])
        blow.judged = max(now, blow.at + 1.6)
        blow.broke, blow.tests = not p["passed"], p.get("tests_run", 0)
        if proven:
            blow.what, blow.excerpt = plain(proven[0]["title"]), proven[0].get("excerpt", "")
        elif blow.broke:
            blow.what = clean(p.get("summary", "")) or "One of its tests failed"
        else:
            blow.what = clean(p.get("summary", ""))
        if blow.broke and e.agent:
            self.breaks_by[e.agent] = self.breaks_by.get(e.agent, 0) + 1
        said = f"broke it: {blow.what}" if blow.broke else f"could not break it ({tests(blow.tests)})"
        self._tick(now, e.agent, said, part, not blow.broke)

    def _on_duel_started(self, e: ArenaEvent, p: dict, now: float) -> None:
        if part := self._part(e):
            part.is_duel, part.duel = True, Duel(now, [AgentId(a) for a in p["contestants"]])
            self.work_at = self.work_at or now

    def _on_duel_cell_result(self, e: ArenaEvent, p: dict, now: float) -> None:
        if (part := self._part(e)) and part.duel:
            at = max([now, *(c.at + 0.45 for c in part.duel.cells.values())])
            key = AgentId(p["attacker"]), AgentId(p["defender"])
            part.duel.cells[key] = Cell(at, p["passed"], p["tests_run"], p["tests_failed"], plain(e.summary or p.get("excerpt", "")))
            self._busy(at + 1)

    def _on_duel_winner(self, e: ArenaEvent, p: dict, now: float) -> None:
        if (part := self._part(e)) and part.duel:
            duel = part.duel
            duel.winner, duel.won_at = AgentId(p["winner"]), max([now, *(c.at + 1.2 for c in duel.cells.values())])
            duel.rates = {AgentId(a): v for a, v in p["pass_rates"].items()}
            duel.latency = {AgentId(a): v for a, v in p["latency_ms"].items()}
            duel.decided_by, part.builder = clean(p["decided_by"]).rstrip("."), duel.winner
            self._tick(now, duel.winner, "won the duel", part, True)
            self._busy(duel.won_at + 7)

    def _on_provider_cooldown(self, e: ArenaEvent, p: dict, now: float) -> None:
        if e.agent not in self.agents:
            return
        status = ProviderQuotaStatus(p["status"])
        if status in (ProviderQuotaStatus.COOLDOWN, ProviderQuotaStatus.OFFLINE):
            self.rests[e.agent] = Rest(status, p.get("until_ms", 0), clean(p.get("reason", "")))
            self._tick(now, e.agent, "has reached its limit and rests" if status is ProviderQuotaStatus.COOLDOWN else "is out", None, False)
        elif self.rests.pop(e.agent, None):
            self._tick(now, e.agent, "is back", None, True)

    def _on_node_merged(self, e: ArenaEvent, p: dict, now: float) -> None:
        if not (part := self._part(e)):
            return
        part.commit, part.files = p["commit"][:7], p["files"] or part.files
        part.lines, part.tests = (p["insertions"], p["deletions"]), p["tests_passed"]
        builder = e.agent or part.builder
        if builder:
            self.joined_by[builder] = self.joined_by.get(builder, 0) + 1
        if part.fact.status is not S.MERGED:
            self._on_node_status(e, {"status": S.MERGED.value}, now)
        self._tick(now, builder, "joined the project", part, True)

    def _on_node_escalated(self, e: ArenaEvent, p: dict, now: float) -> None:
        if part := self._part(e):
            part.worktree = p.get("worktree", "")
            if part.fact.status is not S.ESCALATED:
                self._on_node_status(e, {"status": S.ESCALATED.value, "reason": p["reason"]}, now)
            self._tick(now, None, f"needs you: {p['reason']}", part, False)

    def _on_user_directive(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.directives.append((now, clean(p["text"]), p["hard_steer"]))

    def _on_run_error(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.errors.append(clean(e.summary))
        if p.get("fatal"):
            self.fatal, self.finished = clean(e.summary), True

    def _on_build_completed(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.debrief = BuildDebrief.model_validate(p["debrief"])
        self.done_at = max([now, *(part.steps[-1].at + 2.5 for part in self.parts.values())])
        self._busy(self.done_at + 2)

    def _on_run_completed(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.finished, self.export_dir = True, p.get("export_dir") or ""
        for agent in self.agents.values():
            agent.was_working, agent.state, agent.since = agent.working, AgentVisualState.DONE, now
