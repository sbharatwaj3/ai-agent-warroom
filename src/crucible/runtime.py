"""Wires engine, providers, prompts, git and store together, and runs a session without a TUI."""

from __future__ import annotations

import asyncio
import re
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from rich.console import Console
from rich.markup import escape

from .contracts import (
    AGENT_NAMES,
    STATUS_WORDS,
    TAG_WORDS,
    AgentId,
    ArenaEvent,
    ArenaMode,
    ChampionBlueprint,
    Emit,
    EventCallback,
    GateDecision,
    IdeationBrief,
    NodeStatus,
    PipelineEntryKind,
    RunSession,
)
from .engine.exports import slugify
from .engine.store import Store
from .engine.tournament import CrucibleEngine
from .foundry.checkpoints import Checkpoints
from .foundry.gauntlet import GauntletEngine
from .foundry.scheduler import BuildRequest, FoundryScheduler
from .foundry.worktree_mgr import WorktreeManager
from .prompts import TemplateCompiler
from .providers.mock_content import DEMO_BRIEF
from .providers.quota import QuotaManager
from .providers.registry import Pick, build_providers

COLOURS = {AgentId.CLAUDE: "#E08A63", AgentId.GEMINI: "#06B6D4", AgentId.GPT: "#10B981"}


def build_session(
    brief: IdeationBrief,
    *,
    picks: Sequence[Pick] | None = None,
    mock: bool = False,
    speed: float = 1.0,
    gate: asyncio.Event | None = None,
) -> CrucibleEngine:
    pause = {"reveal_pause": 0} if mock and speed == 0 else {}
    providers = build_providers(mock=mock, speed=speed, picks=picks, gate=gate)
    return CrucibleEngine(
        brief, providers, TemplateCompiler(), store=Store(), mock=mock, read_brief=True, plain_words=True, **pause
    )


def demo_brief(mode: ArenaMode) -> IdeationBrief:
    """The demo is scripted, so it always answers the same question."""
    return DEMO_BRIEF.model_copy(update={"mode": mode})


# --- the second act ---------------------------------------------------------------------------------


class _Workshop:
    """The real git, tests and seats of one build, made when its scheduler asks for them."""

    session: FoundryScheduler
    seats: QuotaManager

    def tools(self) -> dict:
        return {"keeper": WorktreeManager, "checker": self._checker, "quota": self._quota}

    def _quota(self, seats: Sequence[AgentId], emit: Emit) -> QuotaManager:
        self.seats = QuotaManager(seats, emit=emit)
        return self.seats

    def _checker(self, keeper: WorktreeManager) -> GauntletEngine:
        request = self.session.request
        return GauntletEngine(
            keeper, self.session.duel_order, effort=request.effort, turn_timeout=request.timeout_seconds, note=self.seats.note
        )


def free_folder(parent: Path, name: str) -> Path:
    """`parent/name`, or with a number behind it if somebody lives there already."""
    slug = slugify(name)
    for n in range(1, 1000):
        folder = parent / (slug if n == 1 else f"{slug}-{n}")
        if not folder.exists() or folder.is_dir() and not any(folder.iterdir()):
            return folder
    raise FileExistsError(f"There are too many folders named {slug} in {parent}.")


def title_of(spec: str) -> str:
    """What a plan calls itself: its first heading, or else its first words."""
    heading = re.search(r"^#+\s+(.+?)\s*#*$", spec, re.M)
    words = heading.group(1) if heading else " ".join(spec.split()[:8])
    return re.sub(r"[*_`]", "", words)[:80] or "a new program"


def blueprint_spec(b: ChampionBlueprint) -> str:
    """The winning idea as the text its architect gets."""
    return "\n\n".join(
        [f"# {b.codename}", b.tagline, b.executive_pitch, "## How it works", b.architecture_markdown,
         "## What to build", b.build_prompt_markdown]
    )  # fmt: skip


def build_foundry(
    request: BuildRequest,
    *,
    picks: Sequence[Pick] | None = None,
    speed: float = 1.0,
    gate: asyncio.Event | None = None,
    store: Store | None = None,
    **going_on,
) -> FoundryScheduler:
    providers = build_providers(mock=request.mock, speed=speed, picks=picks, gate=gate)
    workshop = _Workshop()
    workshop.session = FoundryScheduler(request, providers, store or Store(), **workshop.tools(), **going_on)
    return workshop.session


def resume_foundry(run_id: str, *, picks: Callable[[], Sequence[Pick]], mode: ArenaMode | None = None, speed: float = 1.0) -> FoundryScheduler:
    """LookupError messages are for the user. A demo is always gone on with as a demo, so only
    a real build asks who should take part."""
    store = Store()
    if run_id == "latest":
        run_id = next(iter(Checkpoints(store).unfinished()), "")
        if not run_id:
            raise LookupError("There is no unfinished build to go on with.")
    run_id = store.resolve_run_id(run_id)
    mock = next(run.mock for run in store.list_runs() if run.run_id == run_id)
    providers = build_providers(mock=mock, speed=speed, picks=None if mock else picks())
    workshop = _Workshop()
    workshop.session = FoundryScheduler.resume(run_id, providers, store, mode=mode, **workshop.tools())
    return workshop.session


class ShipSession:
    """A debate and then the build of its winner, as one run with one recording."""

    replay = None

    def __init__(self, debate: CrucibleEngine, build: Callable[..., FoundryScheduler]) -> None:
        self.debate, self._make = debate, build
        self.mode = debate.mode
        self.build: FoundryScheduler | None = None

    @property
    def result(self):
        return self.build.result if self.build else None

    async def run(self, on_event: EventCallback) -> None:
        last = None

        async def first_act(event: ArenaEvent) -> None:
            nonlocal last
            last = event
            if event.event_type != "run_completed":  # it is not over yet
                await on_event(event)

        await self.debate.run(first_act)
        if self.debate.result is None:
            return
        going_on = {"run_id": self.debate.run_id, "last_seq": last.seq, "clock_ms": last.timestamp_ms}
        self.build = self._make(self.debate.result.blueprint, self.debate.asked_for, **going_on)
        await self.build.run(on_event)

    async def inject_directive(self, text: str, hard_steer: bool) -> None:
        await (self.build or self.debate).inject_directive(text, hard_steer)

    async def decide(self, decision: GateDecision) -> None:
        if self.build:
            await self.build.decide(decision)


def build_ship(
    brief: IdeationBrief,
    *,
    out: Path | None = None,
    parent: Path,
    picks: Sequence[Pick] | None = None,
    duels: Sequence[str] = (),
    auto_ship: bool = False,
    mock: bool = False,
    speed: float = 1.0,
    gate: asyncio.Event | None = None,
) -> ShipSession:
    """The new repository goes to `out`, or into a folder of its own in `parent`."""
    debate = build_session(brief, picks=picks, mock=mock, speed=speed, gate=gate)

    def build(blueprint: ChampionBlueprint, rules: Sequence[str], **going_on) -> FoundryScheduler:
        request = BuildRequest(
            entry_kind=PipelineEntryKind.SHIP, title=blueprint.codename, spec=blueprint_spec(blueprint),
            repo=out or free_folder(parent, blueprint.codename), mode=brief.mode, duels=list(duels),
            constraints=[*brief.constraints, *rules], effort=brief.effort, auto_ship=auto_ship, mock=mock,
        )  # fmt: skip
        return build_foundry(request, picks=picks, speed=speed, gate=gate, store=debate.store, **going_on)

    return ShipSession(debate, build)


def demo_build(blueprint: ChampionBlueprint, mode: ArenaMode) -> FoundryScheduler:
    """The demo builds for real too, in a folder the system throws away."""
    folder = Path(tempfile.mkdtemp(prefix="crucible-demo-")) / slugify(blueprint.codename)
    request = BuildRequest(entry_kind=PipelineEntryKind.BUILD, title=blueprint.codename, spec=blueprint_spec(blueprint), repo=folder, mode=mode,
                           duels=["overlap"], mock=True)  # fmt: skip
    return build_foundry(request, speed=1.6)  # git and the tests take their own time on top


# --- without a window -------------------------------------------------------------------------------


def describe(event: ArenaEvent) -> str | None:
    """One Rich-markup progress line, or None for events that only matter to the TUI."""
    p = event.payload
    who = ""
    if event.agent:
        who = f"[{COLOURS[event.agent.family]}]{AGENT_NAMES[event.agent]:<6}[/] "
    slot = f"[bold]{event.target_slot}[/]"
    match event.event_type:
        case "round_started":
            again = "  (restarted)" if p["restart"] else ""
            return f"\n[bold]Round {p['index']} of 5  {escape(p['title'])}[/]{again}"
        case "brief_read":
            return f"  {who}read your prompt as: {escape(p['ask'])}"
        case "web_search":
            return f"  {who}[dim]{p['kind']}  {escape(event.url_or_query or '')}[/]"
        case "pitch_submitted":
            return f"  {slot} [bold]{escape(p['codename'])}[/]  {escape(p['one_liner'])}"
        case "attack_beam":
            tag = TAG_WORDS[p["verdict_tag"]]
            return f"  {who}hits {slot}  [red]{tag}[/] ({p['severity'].lower()})  health {p['integrity_after']}"
        case "concept_killed":
            return f"  {slot} [red]dies[/]  {escape(p['codename'])}: {escape(p['reason'])}"
        case "concept_mutated":
            return f"  {slot} [green]survives[/] as [bold]{escape(p['codename'])}[/]"
        case "tribunal_ruling":
            return f"  {who}rules {p['ruling'].lower()} on {slot}  [dim]{escape(p['reasoning'])}[/]"
        case "vote_cast":
            return f"  {who}ranks {' > '.join(p['ranking'])}"
        case "champion_crowned":
            return f"  [bold]Champion: {slot} {escape(p['codename'])}[/]  [dim]{escape(p['decided_by'])}[/]"
        case "user_directive" | "hard_steer":
            return f"  You: {escape(p['text'])}"
        case "run_error":
            return f"  [red]{'Stopped' if p['fatal'] else 'Problem'}:[/] {escape(event.summary)}"
        case "run_completed":
            return f"\nSaved to {escape(str(p['export_dir']))}" if p["export_dir"] else None
    return _describe_build(event, who)


def _describe_build(event: ArenaEvent, who: str) -> str | None:
    p, part = event.payload, f"[bold]{escape(event.node_id or '')}[/]"
    match event.event_type:
        case "build_started":
            return f"\n[bold]Building {escape(p['project_name'])}[/]"
        case "plan_created":
            rows = [f"    [bold]{escape(t['node_id'])}[/]  {escape(t.get('blurb') or t['title'])}{'  (duel)' if t['is_duel'] else ''}" for t in p["plan"]["tasks"]]
            return "\n".join([f"  {who}planned {len(rows)} parts", *rows])
        case "node_status" if p["status"] not in (NodeStatus.PENDING.value, NodeStatus.MERGED.value):
            telling = p.get("reason") and p["status"] != NodeStatus.GAUNTLET.value
            reason = f": {escape(p['reason'])}" if telling else ""
            return f"  {who}{part} {STATUS_WORDS[NodeStatus(p['status'])]}{reason}"
        case "node_tool_activity" if p["kind"] == "edit":
            return f"  {who}[dim]writes {escape(p['target'])}[/]"
        case "scope_violation":
            return f"  {who}{part} [red]touched files that are not its own[/]: {escape(', '.join(p['files'][:3]))}"
        case "gauntlet_verdict":
            if p["passed"]:
                return f"  {who}could not break {part} ({p['tests_run']} tests)"
            why = p["proven"][0]["title"] if p["proven"] else p["summary"]
            return f"  {who}[red]broke[/] {part}: {escape(why)}"
        case "duel_cell_result":
            word = "[green]holds[/]" if p["passed"] else "[red]breaks[/]"
            return f"    {AGENT_NAMES[AgentId(p['attacker'])]} attacks {AGENT_NAMES[AgentId(p['defender'])]}: {word}"
        case "duel_winner":
            return f"  {who}wins the duel for {part}. {escape(p['decided_by'])}"
        case "provider_cooldown":
            return f"  {escape(event.summary)}"
        case "node_merged":
            return f"  {part} [green]joined[/]  +{p['insertions']} -{p['deletions']}, {p['tests_passed']} tests pass"
        case "node_escalated":
            return f"  {part} [red]needs you[/]: {escape(p['reason'])}"
    return None


async def run_headless(session: RunSession, console: Console) -> None:
    async def on_event(event: ArenaEvent) -> None:
        if line := describe(event):
            console.print(line, highlight=False)

    await session.run(on_event)
