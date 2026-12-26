"""Runs a build: the plan, the launch gate, every part from first line to merge, and the debrief.

Git, tests and seats are only touched through Keeper, Checker and Quota. Two rules hold everywhere:
a seat is given back before the next one is asked for, so nobody waits for each other in a circle, and
a change to the repository is seen through once it has begun, whatever is cancelled meanwhile.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import re
import sqlite3
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any

from crucible.contracts import (
    AGENT_NAMES,
    ASSEMBLY,
    DONE_STATUSES,
    FOUNDATION,
    STATUS_WORDS,
    AgentId,
    AgentProvider,
    AgentVisualState,
    ArenaEvent,
    ArenaMode,
    Checker,
    DuelOutcome,
    Emit,
    EventCallback,
    EventType,
    GateDecision,
    GauntletVerdict,
    IdeationBrief,
    Keeper,
    NodeStatus,
    PipelineEntryKind,
    PlanDraft,
    ProofFailure,
    ProviderError,
    ProviderQuotaStatus,
    Quota,
    RoundKind,
    UserDirective,
    WorkshopError,
    WorkspaceTurnResult,
    WorktreeTask,
)
from crucible.engine.staging import WORKING
from crucible.engine.steering import Reach, Steering, cancel_and_wait
from crucible.engine.store import RunStatus, Store, default_runs_dir
from crucible.engine.stream import EventStream
from crucible.prompts import build as prompts

from . import architect, report
from .checkpoints import Build, BuildRequest, Checkpoints
from .repo_mapper import IS_TEST, read_repo, read_source
from .toolchain import check_new_folder, create_repository, git, new_profile

__all__ = ["BuildRequest", "FoundryScheduler"]

log = logging.getLogger(__name__)

GRACE_SECONDS = 30  # in case a provider misses its own deadline
MAX_TURNS = 80
MAX_LIMITS = 12  # rate limits in a row on one piece of work
SHARED_LIMIT = 40_000  # characters of shared files in a prompt
_LIMIT_WORDS = re.compile(r"rate.?limit|usage limit|limit reached|quota|too many requests|\b429\b", re.I)
_AWAKE = (ProviderQuotaStatus.HEALTHY, ProviderQuotaStatus.BUSY)
_NOBODY = "No other model was available to attack it."


@dataclass
class _Problem:
    """Why a part cannot be joined yet."""

    text: str  # one sentence for people and for whoever repairs it
    failures: list[ProofFailure] = field(default_factory=list)
    empty: bool = False  # there is no work to repair
    clash: bool = False  # has to start again from the joined parts
    objection: str = ""  # the builder says the test is wrong

    @property
    def attacks(self) -> list[str]:
        return [f.reproducer_file for f in self.failures if f.reproducer_file]


@dataclass
class _Job:
    """One part while it is being worked on."""

    task: WorktreeTask
    name: str = ""  # of its worktree
    path: Path = Path()
    authors: set[AgentId] = field(default_factory=set)
    referee: AgentId | None = None  # repaired the code as a third party, so must not judge it either
    triaged: bool = False

    @property
    def attempt(self) -> int:
        return self.task.bounce_count + 1 + self.triaged


@dataclass
class _Settled:
    """What a turn left behind, once everything it was not allowed to do is undone."""

    forbidden: list[str]
    removed: list[str]  # attack tests a referee threw out
    work: list[str]  # the part's own files so far
    sha: str | None  # None if the turn changed nothing


class _Stream(EventStream):
    """Goes on where an earlier stream of the same run ended."""

    def __init__(self, store: Store, run_id: str, on_event: EventCallback, last_seq: int, clock_ms: int) -> None:
        super().__init__(store, run_id, on_event)
        self._seq = last_seq
        self._started -= (clock_ms + 1) / 1000  # rounding must not take the clock back


class FoundryScheduler:
    """Implements contracts.BuildSession."""

    replay = None

    def __init__(
        self,
        request: BuildRequest,
        providers: Mapping[AgentId, AgentProvider],
        store: Store,
        *,
        keeper: Callable[..., Keeper],
        checker: Callable[[Keeper], Checker],
        quota: Callable[[Sequence[AgentId], Emit], Quota],
        run_id: str = "",
        last_seq: int = 0,
        clock_ms: int = 0,
        saved: Build | None = None,
    ) -> None:
        """For `ship`, `run_id` is the debate's, `last_seq` and `clock_ms` those of its last event."""
        if not providers:
            raise ValueError("A build needs at least one provider.")
        self.request = request
        self.mode = request.mode
        self.providers = dict(providers)
        self.agents = [agent for agent in AgentId if agent in providers]
        self.models = {a: label for a in self.agents if (label := getattr(providers[a], "model_label", ""))}
        self.store = store
        self.build: Build | None = saved
        self.result = None  # the BuildDebrief, once there is one
        self._resumed = saved is not None
        self._make_keeper, self._make_checker, self._make_quota = keeper, checker, quota
        self._keeper: Keeper
        self._checker: Checker
        self._quota: Quota
        self._run_id, self._last_seq, self._clock_ms = run_id, last_seq, clock_ms
        self._checkpoints = Checkpoints(store)
        self._stream: _Stream | None = None
        self._steering = Steering()
        for d in saved.directives if saved else ():
            self._steering.add(d.text, d.hard_steer, d.injected_at_round, d.timestamp_ms)
        self._over = False
        self._closing = False
        self._broken = ""  # why nothing can be joined any more
        self._decision: asyncio.Future[GateDecision] | None = None
        self._architect: AgentId | None = None
        self._again: set[str] | None = None  # parts to start over; None while no parts are being built
        self._wake = asyncio.Event()
        self._merging = asyncio.Lock()
        self._gathering = asyncio.Lock()  # two duels collecting seats at once could wait for each other
        self._turns: Counter[AgentId] = Counter()
        self._suite: tuple[int, ProofFailure | None] | None = None  # the last run on the integration branch as it is

    @classmethod
    def resume(
        cls,
        run_id: str,
        providers: Mapping[AgentId, AgentProvider],
        store: Store,
        *,
        keeper: Callable[..., Keeper],
        checker: Callable[[Keeper], Checker],
        quota: Callable[[Sequence[AgentId], Emit], Quota],
        mode: ArenaMode | None = None,
    ) -> FoundryScheduler:
        """Go on with a build. LookupError messages are for the user."""
        checkpoints = Checkpoints(store)
        if run_id == "latest":
            run_id = next(iter(checkpoints.unfinished()), "latest")
            if run_id == "latest":
                raise LookupError("There is no unfinished build to go on with.")
        run_id = store.resolve_run_id(run_id)
        saved = checkpoints.load_build(run_id)
        if saved is None:
            raise LookupError(f"Run {run_id} never got as far as building, so there is nothing to go on with.")
        if saved.phase == "done" and all(t.status is NodeStatus.MERGED for t in saved.plan.tasks):
            raise LookupError(f"Run {run_id} is finished, every part is joined.")
        request = dataclasses.replace(saved.request, mode=mode) if mode else saved.request
        events = store.load_events(run_id)
        return cls(
            request, providers, store, keeper=keeper, checker=checker, quota=quota, run_id=run_id, saved=saved,
            last_seq=events[-1].seq if events else 0, clock_ms=events[-1].timestamp_ms if events else 0,
        )  # fmt: skip

    def duel_order(self, task: WorktreeTask, rules: Sequence[UserDirective]) -> str:
        """What each side of a duel is told: the same as a single builder."""
        return prompts.build(self.build.plan, task, rules, shared=self._shared(_Job(task, path=self._keeper.integration)))

    # ------------------------------------------------------------ the session

    async def run(self, on_event: EventCallback) -> None:
        """Play the whole build. One that cannot finish ends with a fatal run_error, not an exception."""
        if self._stream:
            raise RuntimeError("This build has already run; make a new session, or resume it.")
        try:
            if self._run_id:
                self.store.finish_run(self._run_id, "running", self._clock_ms)
            else:
                brief = IdeationBrief(topic=self.request.title, mode=self.mode)
                self._run_id = self.store.create_run(brief, mock=self.request.mock)
        except sqlite3.Error as error:
            self._over = True
            self._steering.close()
            self._stream = _Stream(self.store, "", on_event, 0, 0)
            summary = f"The run history cannot be written ({error}). Close other war room windows and try again."
            await self._stream.send_unrecorded("run_error", summary=summary, payload={"fatal": True})
            return
        self._stream = _Stream(self.store, self._run_id, on_event, self._last_seq, self._clock_ms)
        self.build = self.build or Build(run_id=self._run_id, request=self.request)
        if self.build.plan:
            self.build.plan.mode = self.mode
        self._quota = self._make_quota(self.agents, self._emit)
        for old in self.build.stats:
            if old.agent in self.providers:
                self._quota.credit(
                    old.agent, tasks=old.tasks_completed, kills=old.gauntlet_kills_proven, duels=old.duels_won
                )
        delivery = asyncio.ensure_future(self._stream.deliver())
        try:
            try:
                await self._play()
            except asyncio.CancelledError:
                self._end("aborted")
                raise
            except WorkshopError as error:
                self._emit("run_error", summary=str(error), payload={"fatal": True})
                self._end("failed")
            except Exception as error:
                log.exception("the build failed")
                hint = f"What is joined so far is safe. Go on with: warroom resume {self._run_id}"
                summary = f"The build broke ({type(error).__name__}: {error}). {hint}"
                self._emit("run_error", summary=summary, payload={"fatal": True})
                self._end("failed")
            self._stream.close()
            await asyncio.wait({delivery})
        finally:
            await cancel_and_wait(delivery)

    async def decide(self, decision: GateDecision) -> None:
        if self._decision and not self._decision.done():
            self._decision.set_result(decision)

    async def inject_directive(self, text: str, hard_steer: bool) -> None:
        """A hard one may start with the id of a part, and is then only about that part."""
        text = text.strip()
        if not text:
            return
        plan = self.build.plan if self.build else None
        target = None
        if hard_steer and plan:
            first, _, rest = text.partition(" ")
            target = next((t for t in plan.tasks if t.node_id == first.rstrip(":").lower() and rest.strip()), None)
            text = rest.strip() if target else text
        now = self._stream.now_ms() if self._stream else 0
        directive, reach = self._steering.add(text, hard_steer, RoundKind.SYNTHESIS, now)
        too_late = {"summary": f"Too late to change this build: {text}", "payload": {"fatal": False}}
        if self._over:
            await self._stream.send_unrecorded("run_error", **too_late)
            return
        if not self._stream:
            return
        self._announce(directive)
        if reach is Reach.TOO_LATE:
            self._emit("run_error", **too_late)
        elif hard_steer:
            self._steer(directive, reach, target)
        self._save()

    def _announce(self, directive: UserDirective) -> None:
        payload = {"id": directive.id, "text": directive.text, "hard_steer": directive.hard_steer}
        self._emit("user_directive", summary=directive.text, payload=payload)

    def _steer(self, directive: UserDirective, reach: Reach, target: WorktreeTask | None) -> None:
        effect = "The rule counts from here on."
        if reach is Reach.RESTARTS_ROUND:
            effect = "The plan is drawn up again with this rule."
        elif self._again is not None:
            wanted = [target] if target else self.build.plan.tasks
            nodes = {t.node_id for t in wanted if t.status not in (NodeStatus.MERGED, NodeStatus.PENDING)}
            if target and target.status is NodeStatus.MERGED:
                effect = f"{target.title} is already joined. The rule counts for everything after it."
            elif target:
                self.build.targets[directive.id] = target.node_id
                effect = f"{target.title} starts again with this rule." if nodes else f"The rule counts for {target.title}."
            elif nodes:
                effect = f"{len(nodes)} unfinished {'part starts' if len(nodes) == 1 else 'parts start'} again with this rule."
            self._again |= nodes
            self._wake.set()
        elif target:
            self.build.targets[directive.id] = target.node_id
        payload = {"id": directive.id, "text": directive.text}
        self._emit("hard_steer", node_id=target and target.node_id, summary=effect, payload=payload)

    def _end(self, status: RunStatus) -> None:
        if self._over:
            return
        self._over = True
        self._steering.close()
        self._save()
        for _ in range(2):
            try:
                self.store.finish_run(self._run_id, status, self._stream.now_ms())
                return
            except sqlite3.Error as error:
                problem = error
        log.warning("could not save how the build ended: %s", problem)
        self._warn(f"How this build ended could not be saved ({problem}).")

    async def _play(self) -> None:
        build, request = self.build, self.request
        name = build.plan.project_name if build.plan else _absolute(request.repo).name
        payload = {
            "run_id": self._run_id, "entry_kind": request.entry_kind.value, "project_name": name,
            "request": request.title, "mode": self.mode.value, "mock": request.mock,
            "agents": [a.value for a in self.agents], "models": {a.value: m for a, m in self.models.items()},
            "repo_path": request.repo.as_posix(), "resumed": self._resumed,
        }  # fmt: skip
        self._emit("build_started", summary=request.title, payload=payload)
        if not self._resumed:
            for directive in self._steering.directives:
                self._announce(directive)
        if build.phase == "planning":
            await self._read_repository()
            await self._draw_plan()
        elif build.phase == "gate":
            self._show_plan()
        if build.phase == "gate" and not await self._pass_gate():
            self._end("completed" if request.entry_kind is PipelineEntryKind.SHIP else "aborted")
            folder = default_runs_dir() / self._run_id
            payload = {"export_dir": str(folder) if folder.is_dir() else "", "duration_ms": self._stream.now_ms()}
            self._emit("run_completed", summary="Stopped before building.", payload=payload)
            return
        await self._open_workshop()
        await self._build_parts()
        await self._debrief()

    # ------------------------------------------------------------ plan and gate

    async def _read_repository(self) -> None:
        request, build = self.request, self.build
        if request.new:
            check_new_folder(request.repo)
            return
        build.profile, notes = await read_repo(request.repo, title=request.title, branch=request.branch)
        build.base = await git(Path(build.profile.root_path), "rev-parse", "HEAD")
        for note in notes:
            self._warn(note)

    async def _draw_plan(self) -> None:
        build, request = self.build, self.request
        draft = await self._steering.play(lambda restart: None, lambda directives, attempt: self._draft(directives))
        profile = build.profile or new_profile(_absolute(request.repo), draft.stack, draft.packages)
        build.plan = architect.to_plan(
            draft, run_id=self._run_id, kind=request.entry_kind, profile=profile, seats=self.agents, mode=self.mode
        )
        build.how_to_run = draft.how_to_run.strip()
        build.phase = "gate"
        unknown = architect.set_duels(build.plan, request.duels)
        self._save()
        self._show_plan()
        self._report_unknown(unknown)

    async def _draft(self, directives: list[UserDirective]) -> PlanDraft:
        request, profile = self.request, self.build.profile
        material: dict[str, Any] = {}
        if profile:
            source = await read_source(Path(profile.root_path), f"{request.title}\n{request.spec}")
            material = {"profile": profile, "sources": source.files, "outline": source.outline}
        prompt = prompts.plan(
            kind=request.entry_kind, title=request.title, spec=request.spec, rules=self._rules(), **material
        )
        return await architect.draw_up(self._ask_architect, prompt, profile)

    async def _ask_architect(self, prompt: str) -> PlanDraft:
        """The first answer from anybody, Claude first. Whoever drew the plan also repairs it."""
        limit, tried, limits = self.request.timeout_seconds, set(), 0
        prefer = sorted(self.agents, key=lambda a: (a != self._architect, a.family != architect.AFFINITY["contracts"]))
        while True:
            agent = await self._borrow(prefer, tried)
            feed = partial(self._relay, agent, None)
            try:
                working = AgentVisualState.THINKING
                self._emit("agent_state", agent=agent, visual_state=working, summary="working out the parts")
                async with asyncio.timeout(limit + GRACE_SECONDS):
                    draft = await self.providers[agent].invoke_structured(
                        prompt=prompt, response_model=PlanDraft, web_research=False, effort=self.request.effort,
                        timeout_seconds=limit, on_event=feed,
                    )  # fmt: skip
                self._architect = agent
                self._emit("agent_state", agent=agent, visual_state=AgentVisualState.DONE)
                return draft
            except TimeoutError:
                reason = f"no answer after {limit} seconds"
            except ProviderError as error:
                reason = str(error).splitlines()[0]
            finally:
                self._quota.give_back(agent)
            limited = bool(_LIMIT_WORDS.search(reason)) and "no valid JSON" not in reason
            self._quota.note(WorkspaceTurnResult(agent=agent, ok=False, rate_limited=limited, error_message=reason))
            self._emit("agent_state", agent=agent, visual_state=AgentVisualState.ERROR, summary=reason)
            self._warn(f"{AGENT_NAMES[agent]} could not draw up the plan: {reason}", agent=agent)
            limits += limited
            if not limited:
                tried.add(agent)
            if tried >= set(self.agents) or limits > MAX_LIMITS:
                raise WorkshopError(f"No model could draw up a plan. The last one said: {reason}")

    def _show_plan(self) -> None:
        plan = self.build.plan
        parts = sum(t.role == "worker" for t in plan.tasks)
        summary = f"{plan.project_name}: {parts} {'part' if parts == 1 else 'parts'}, then the assembly"
        self._emit("plan_created", agent=self._architect, summary=summary, payload={"plan": plan.model_dump(mode="json")})

    async def _pass_gate(self) -> bool:
        build, plan = self.build, self.build.plan
        self._decision = asyncio.get_running_loop().create_future()
        calls = self._calls()
        payload = {"packages": plan.packages, "calls": calls, "uncommitted_files": plan.repo.uncommitted_files}
        self._emit("launch_gate_ready", summary=f"Ready to build, in {calls[0]} to {calls[1]} turns of a model.", payload=payload)
        before = [t.node_id for t in plan.tasks if t.is_duel]
        try:
            decision = GateDecision(approved=True, duels=before) if self.request.auto_ship else await self._decision
        finally:
            self._decision = None
        unknown = architect.set_duels(plan, decision.duels) if decision.approved else []
        duels = [t.node_id for t in plan.tasks if t.is_duel]
        rules = [c.strip() for c in decision.constraints if c.strip()]
        build.constraints += rules
        summary = "Building starts." if decision.approved else "Not building this one."
        payload = {"approved": decision.approved, "duels": duels, "constraints": rules}
        self._emit("gate_decided", summary=summary, payload=payload)
        self._report_unknown(unknown)
        if duels != before:
            self._show_plan()
        self._save()
        return decision.approved

    def _calls(self) -> list[int]:
        """The fewest and the most turns, when nobody runs into a limit."""
        fewest = most = 0
        for task in self.build.plan.tasks:
            if not task.owned_globs:
                continue
            reviewed = task.role != "contracts"
            start = 2 * min(3, len(self.agents)) if task.is_duel and len(self.agents) > 1 else 1
            fewest += start + reviewed
            most += start + reviewed + (task.max_bounces + 1) * (1 + reviewed)
        return [fewest, most]

    def _report_unknown(self, duels: list[str]) -> None:
        if duels:
            parts = ", ".join(t.node_id for t in self.build.plan.tasks if t.role == "worker")
            names = ", ".join(repr(d) for d in duels)
            self._warn(f"There is no part called {names} to hold a duel over. The parts are: {parts}.")

    # ------------------------------------------------------------ the repository

    async def _open_workshop(self) -> None:
        build, plan = self.build, self.build.plan
        root = Path(plan.repo.root_path)
        underway = build.phase != "gate"
        if self.request.new:
            if not underway:
                check_new_folder(root)
            build.phase = "building"
            self._save()
            if not build.base:
                base = plan.task(FOUNDATION)
                self._status(base, NodeStatus.PENDING, reason="The empty project is being set up.")
                build.base = await create_repository(plan.repo, plan.project_name, plan.packages)
        elif not root.is_dir():  # noqa: ASYNC240
            raise WorkshopError(f"The repository {root} is gone, so this build cannot go on.")
        build.phase = "building"
        self._save()
        self._keeper = self._make_keeper(
            root, run_id=self._run_id, integration_branch=plan.repo.integration_branch, base=build.base, profile=plan.repo
        )
        await self._keeper.prepare()
        self._checker = self._make_checker(self._keeper)
        if underway:
            await self._believe_git()
            self._show_plan()
        if plan.repo.is_existing_repo and not any(t.commit_sha for t in plan.tasks):
            _, failure = await self._checker.own_tests(self._keeper.integration, plan.repo)
            if failure and failure.exit_code != 5:  # pytest's way of saying that there are no tests yet
                raise WorkshopError(
                    "The tests of this repository already fail, before anything was changed "
                    f"({_line(failure.root_cause_summary)}). Repair that first, or nobody can tell what a new part breaks."
                )

    async def _believe_git(self) -> None:
        """After a break: what git does not have is not joined, whatever was written down."""
        build = self.build
        commits = await self._keeper.log()
        for task in build.plan.tasks:
            if task.status is NodeStatus.MERGED and not task.commit_sha:
                continue  # there was nothing to do
            if task.node_id == build.joining and task.status is not NodeStatus.MERGED:
                task.commit_sha = await self._confirm_merge(task, commits)
                known = bool(task.commit_sha)
            else:
                known = task.status is NodeStatus.MERGED and any(_same(c, task.commit_sha) for c in commits)
            task.status = NodeStatus.MERGED if known else NodeStatus.PENDING
            if not known:
                task.commit_sha, task.bounce_count = None, 0
        build.joining = ""
        self._save()

    async def _confirm_merge(self, task: WorktreeTask, commits: list[str]) -> str | None:
        """The window closed after this part was merged and before its tests had run."""
        found = next((c for c in reversed(commits) if c.partition(" ")[2] == _subject(task)), None)
        if found is None:
            return None
        passed, failure = await self._checker.own_tests(self._keeper.integration, self.build.plan.repo)
        if failure:
            await self._keeper.undo_merge()
            return None
        self._suite = passed, None
        self._quota.credit(task.assigned_builder, tasks=1)
        return found.partition(" ")[0]

    # ------------------------------------------------------------ all parts

    async def _build_parts(self) -> None:
        running: dict[str, asyncio.Task] = {}
        self._again = set()
        try:
            while True:
                while self._again:
                    again, self._again = self._again, set()
                    await cancel_and_wait(*(running.pop(n) for n in again if n in running))
                    self._start_over(again)
                if self._broken:
                    raise WorkshopError(self._broken)
                for task in self._ready():
                    if task.node_id not in running:
                        running[task.node_id] = asyncio.ensure_future(self._part(task))
                if not running:
                    break
                self._wake.clear()
                woken = asyncio.ensure_future(self._wake.wait())
                try:
                    await asyncio.wait({*running.values(), woken}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    woken.cancel()
                running = {n: t for n, t in running.items() if not t.done()}
        finally:
            self._again = None
            self._closing = True
            await cancel_and_wait(*running.values())
        self._steering.close()

    def _ready(self) -> list[WorktreeTask]:
        """Parts that can start. Marks those that never will."""
        ready, plan = [], self.build.plan
        for task in sorted(plan.tasks, key=lambda t: t.wave):
            if task.status is not NodeStatus.PENDING:
                continue
            needed = [plan.task(d) for d in task.depends_on]
            missing = [t.title for t in needed if t.status in (NodeStatus.ESCALATED, NodeStatus.FAILED)]
            if missing:
                self._status(task, NodeStatus.FAILED, reason=f"It needs {_listed(missing)}, which could not be finished.")
            elif all(t.status is NodeStatus.MERGED for t in needed):
                ready.append(task)
        return ready

    def _start_over(self, nodes: Collection[str]) -> None:
        build = self.build
        for task in sorted(build.plan.tasks, key=lambda t: t.wave):
            steered = task.node_id in nodes and task.status is not NodeStatus.MERGED
            blocked = any(build.plan.task(d).status in (NodeStatus.ESCALATED, NodeStatus.FAILED) for d in task.depends_on)
            if not steered and (task.status is not NodeStatus.FAILED or blocked):
                continue
            if steered:
                build.duels = [d for d in build.duels if d.node_id != task.node_id]
                task.worktree_path, task.last_failure_summary, task.files_changed = "", None, []
                task.bounce_count = 0
            self._status(task, NodeStatus.PENDING, reason="Starting again with your new rule.")

    async def _part(self, task: WorktreeTask) -> None:
        """One part, from first line to merge. Ends in one of DONE_STATUSES unless it is cancelled."""
        try:
            await self._make(task)
        except WorkshopError as error:
            self._give_up(task, _Problem(str(error)))
        except Exception as error:
            log.exception("part %s failed", task.node_id)
            self._give_up(task, _Problem(f"Something broke in the workshop itself ({type(error).__name__}: {error})."))

    async def _make(self, task: WorktreeTask) -> None:
        if not task.owned_globs:
            self._status(task, NodeStatus.MERGED, reason="Nothing was needed here.")
            return
        job = _Job(task)
        outcome = await self._duel(job) if task.is_duel and not task.worktree_path else None
        if outcome:
            broken = outcome.open_failures
            problem = _broken_by("The winner of the duel still breaks", broken) if broken else None
        else:
            await self._open(job)
            problem = await self._write(job)
        while True:
            problem = problem or await self._check(job) or await self._join(job)
            if problem is None:
                return
            task.last_failure_summary = problem.text
            if job.triaged:
                self._give_up(task, problem)
                return
            if problem.objection or task.bounce_count >= task.max_bounces:
                job.triaged = True
                problem = await self._triage(job, problem)
            else:
                task.bounce_count += 1
                self._status(task, NodeStatus.BOUNCED, task.assigned_builder, problem.text)
                problem = await self._repair(job, problem)

    def _give_up(self, task: WorktreeTask, problem: _Problem) -> None:
        task.last_failure_summary = problem.text
        self._status(task, NodeStatus.ESCALATED, reason=problem.text)
        payload = {"reason": problem.text, "worktree": task.worktree_path, "reproducer": next(iter(problem.attacks), "")}
        summary = f"{task.title} needs you: {problem.text}"
        self._emit("node_escalated", node_id=task.node_id, summary=summary, payload=payload)

    # ------------------------------------------------------------ building one part

    async def _open(self, job: _Job, *, fresh: bool = False) -> None:
        task = job.task
        fresh = fresh or not task.worktree_path
        job.name = task.node_id if fresh else task.branch_name.rpartition("/")[2]
        job.path = await self._keeper.open(job.name, fresh=fresh)
        # An install may leave a lock file behind, and a turn that was cut off anything at all. Neither is the
        # fault of whoever comes next.
        noise = await self._keeper.changed(job.name)
        if not fresh:
            noise = self._keeper.outside(noise, [*task.owned_globs, self.build.plan.repo.attack_glob])
        if noise:
            await _see_through(self._keeper.restore(job.name, noise))
        task.worktree_path, task.branch_name = job.path.as_posix(), self._keeper.branch(job.name)
        self._save()

    async def _write(self, job: _Job) -> _Problem | None:
        """The first version of a part, or the rest of one that somebody began."""
        task = job.task
        status = NodeStatus.CONTRACT if task.role == "contracts" else NodeStatus.BUILDING
        trouble = task.last_failure_summary

        async def prompt() -> str:
            files = await self._own_files(job)
            return self._first_prompt(job, prompts.begun(files, trouble))

        turn, settled = await self._turn(job, status, prompt, done=lambda turn, s: turn.ok and bool(s.work))
        if settled.forbidden:
            return self._out_of_bounds(settled.forbidden)
        if not settled.work:
            return _Problem(f"Two tries brought no result: {_said(turn)}", empty=True)
        return None  # even if the turn ended badly: git has something, and the tests decide

    async def _repair(self, job: _Job, problem: _Problem) -> _Problem | None:
        task, plan = job.task, self.build.plan
        if problem.clash:
            await self._open(job, fresh=True)
        if problem.clash or problem.empty:
            return await self._write(job)

        async def prompt() -> str:
            return prompts.fix(
                plan, task, self._rules(task), attempt=job.attempt, trouble=problem.text, failures=problem.failures,
                tests=_read_texts(job.path, problem.attacks), shared=self._shared(job),
            )  # fmt: skip

        def done(turn: WorkspaceTurnResult, settled: _Settled) -> bool:
            unchanged_on_purpose = bool(problem.attacks and turn.summary.strip()) or not problem.failures
            return turn.ok and (bool(settled.sha) or unchanged_on_purpose)

        turn, settled = await self._turn(job, NodeStatus.BOUNCED, prompt, done=done, reason=problem.text)
        if settled.forbidden:
            _, failure = await self._checker.own_tests(job.path, plan.repo)
            still = [self._name_the_test(job, failure)] if failure else []
            return self._out_of_bounds(settled.forbidden, still)
        if settled.sha or not problem.failures:
            return None
        if done(turn, settled):
            return dataclasses.replace(problem, objection=turn.summary.strip())
        return problem

    async def _triage(self, job: _Job, problem: _Problem) -> _Problem | None:
        """Somebody who neither built it nor broke it settles the matter, once."""
        task, plan = job.task, self.build.plan
        builder, attacker = task.assigned_builder, task.assigned_reviewer
        avoid = {builder, *job.authors} | ({attacker} if problem.attacks else set())
        if not self._awake(avoid):
            avoid = {builder}
        if not self._possible(avoid) or problem.empty or problem.clash:
            return problem
        diff = await self._keeper.diff(job.name)

        async def prompt() -> str:
            return prompts.triage(
                plan, task, self._rules(task), attempt=job.attempt, trouble=problem.text, failures=problem.failures,
                tests=_read_texts(job.path, problem.attacks), diff=diff, objection=problem.objection,
            )  # fmt: skip

        reason = f"{AGENT_NAMES[builder]} says the test is wrong." if problem.objection else "It broke once too often."
        turn, settled = await self._turn(
            job, NodeStatus.TRIAGE, prompt, reason=reason, avoid=avoid, may_remove=problem.attacks,
            done=lambda turn, s: turn.ok and bool(s.sha or not problem.failures),
        )  # fmt: skip
        if settled.forbidden:
            return self._out_of_bounds(settled.forbidden)
        if not settled.sha:
            return problem if problem.failures else None
        if settled.removed:
            summary = f"{AGENT_NAMES[turn.agent]} threw out a test that asks for something {task.title} was never meant to do."
        else:
            summary = f"{AGENT_NAMES[turn.agent]} repaired the code of {task.title}."
        self._status(task, NodeStatus.TRIAGE, turn.agent, f"{summary} {_line(turn.summary)}".strip())
        return None

    async def _turn(
        self,
        job: _Job,
        status: NodeStatus,
        prompt: Callable[[], Awaitable[str]],
        *,
        done: Callable[[WorkspaceTurnResult, _Settled], bool],
        reason: str = "",
        avoid: Collection[AgentId] = (),
        may_remove: Sequence[str] = (),
    ) -> tuple[WorkspaceTurnResult, _Settled]:
        """One turn that counts. Limits are waited out or handed on and never count; a turn that brought nothing
        gets one more try, with somebody else if anybody is awake."""
        task = job.task
        failed: set[AgentId] = set()
        limits = 0
        while True:
            wanted = [task.assigned_builder, *sorted(self.agents, key=self._turns.__getitem__)]
            not_again = {*avoid, *failed}
            agent = await self._borrow(wanted, not_again if self._awake(not_again) else avoid)
            try:
                if status is not NodeStatus.TRIAGE and agent != task.assigned_builder:
                    task.assigned_builder = agent
                    self._announce_rival(task)
                    self._status(task, status, agent, reason)
                elif task.status is not status or failed or limits:
                    self._status(task, status, agent, reason)
                before = _attack_files(job.path, self.build.plan.repo.attack_glob)
                turn = await self._invoke(agent, job, await prompt())
            finally:
                self._quota.give_back(agent)
            self._quota.note(turn)
            settled = await self._settle(job, before, may_remove)
            if settled.sha and not settled.removed:
                job.authors.add(agent)
                if status is NodeStatus.TRIAGE:
                    job.referee = agent
            if turn.rate_limited or turn.auth_error:
                limits += 1
                if limits > MAX_LIMITS:
                    raise WorkshopError("Every model kept running into its limits. Try again later.")
                reason = f"{AGENT_NAMES[agent]} has to stop for now, so somebody else goes on."
                continue
            if settled.forbidden:
                self._emit(
                    "scope_violation", agent=agent, node_id=task.node_id, payload={"files": settled.forbidden},
                    summary=f"{AGENT_NAMES[agent]} changed files that belong to somebody else. That was undone.",
                )  # fmt: skip
                return turn, settled
            if done(turn, settled) or failed:
                return turn, settled
            failed.add(agent)
            reason = f"{AGENT_NAMES[agent]} brought no result, so there is a second try."

    async def _invoke(self, agent: AgentId, job: _Job, prompt: str) -> WorkspaceTurnResult:
        """Raises only when it is cancelled."""
        repo, limit = self.build.plan.repo, self.request.timeout_seconds
        commands = [c for c in (repo.test_command, repo.lint_command) if c]
        try:
            async with asyncio.timeout(limit + GRACE_SECONDS):
                turn = await self.providers[agent].invoke_workspace(
                    cwd=str(job.path), prompt=prompt, owned_globs=job.task.owned_globs, max_turns=MAX_TURNS,
                    timeout_seconds=limit, on_event=partial(self._relay, agent, job.task.node_id),
                    effort=self.request.effort, commands=commands,
                )  # fmt: skip
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            turn = WorkspaceTurnResult(agent=agent, ok=False, error_message="its call was cancelled from outside")
        except TimeoutError:
            turn = WorkspaceTurnResult(agent=agent, ok=False, error_message=f"no answer after {limit} seconds")
        except Exception as error:
            if asyncio.current_task().cancelling():  # some clients turn our cancel into an error of their own
                raise asyncio.CancelledError from error
            turn = WorkspaceTurnResult(agent=agent, ok=False, error_message=str(error) or type(error).__name__)
        state = AgentVisualState.DONE if turn.ok else AgentVisualState.ERROR
        self._emit("agent_state", agent=agent, node_id=job.task.node_id, visual_state=state, summary="" if turn.ok else _said(turn))
        return turn

    async def _settle(self, job: _Job, before: dict[str, bytes], may_remove: Sequence[str]) -> _Settled:
        """Undo what the turn was not allowed to do and commit the rest."""
        task, attack_glob = job.task, self.build.plan.repo.attack_glob
        removed, forbidden = [], []
        after = _attack_files(job.path, attack_glob)
        for name in sorted({*before, *after}):
            if before.get(name) == after.get(name):
                continue
            if name not in after and name in may_remove:
                removed.append(name)
            else:
                forbidden.append(name)
                _put_back(job.path / name, before.get(name))
        changed = await self._keeper.changed(job.name)
        outside = self._keeper.outside(changed, [*task.owned_globs, attack_glob])
        if outside:
            await _see_through(self._keeper.restore(job.name, outside))
        task.files_changed = await self._own_files(job)
        verb = "Repair" if task.bounce_count else "Build"
        sha = await _see_through(self._keeper.commit(job.name, f"{verb} {task.title}"))
        return _Settled([*forbidden, *outside], removed, task.files_changed, sha)

    # ------------------------------------------------------------ breaking it

    async def _check(self, job: _Job) -> _Problem | None:
        """Our own run of its tests, then a rival's best try."""
        _, failure = await self._checker.own_tests(job.path, self.build.plan.repo)
        if failure:
            return _broken_by("Tests fail", [self._name_the_test(job, failure)])
        if job.task.role == "contracts":
            return None
        verdict = await self._attack(job)
        self.build.verdicts.append(verdict)
        if not verdict.proven_failures:  # words alone never stop a part
            self._save()
            return None
        self._quota.credit(verdict.reviewer, kills=1)
        self._save()
        return _broken_by("A rival broke it", verdict.proven_failures)

    def _name_the_test(self, job: _Job, failure: ProofFailure) -> ProofFailure:
        """A run of all tests does not say when it was a rival's earlier test that failed again."""
        said = f"{failure.stdout_tail}\n{failure.stderr_tail}\n{failure.root_cause_summary}"
        known = [f for v in self.build.verdicts if v.node_id == job.task.node_id for f in v.proven_failures]
        known += [f for d in self.build.duels if d.node_id == job.task.node_id for f in d.open_failures]
        names = [f.reproducer_file for f in known if f.reproducer_file and PurePosixPath(f.reproducer_file).name in said]
        return failure.model_copy(update={"reproducer_file": failure.reproducer_file or next(iter(names), "")})

    async def _attack(self, job: _Job) -> GauntletVerdict:
        task, repo = job.task, self.build.plan.repo
        never = {task.assigned_builder} | ({job.referee} if job.referee else set())
        failed: set[AgentId] = set()
        limits = 0
        while limits <= MAX_LIMITS:
            avoid = never | failed
            if self._possible(avoid | job.authors):
                avoid |= job.authors
            if not self._possible(avoid):
                break
            try:
                reviewer = await self._borrow(sorted(self.agents, key=self._turns.__getitem__), avoid)
            except WorkshopError:
                break
            told: set[str] = set()
            try:
                task.assigned_reviewer = reviewer
                self._status(task, NodeStatus.GAUNTLET, reviewer, f"{AGENT_NAMES[reviewer]} is trying to break it.")
                verdict, turn = await self._checker.attack(
                    task, job.path, repo, self.providers[reviewer], attempt=job.attempt,
                    directives=self._rules(task), emit=self._listen(told),
                )  # fmt: skip
            finally:
                self._quota.give_back(reviewer)
            self._quota.note(turn)
            changed = await self._keeper.changed(job.name)
            if strays := self._keeper.outside(changed, [*task.owned_globs, repo.attack_glob]):
                await _see_through(self._keeper.restore(job.name, strays))
            await _see_through(self._keeper.commit(job.name, f"Test {task.title} against attacks"))
            if turn.ok:
                if "gauntlet_verdict" not in told:
                    self._show_verdict(verdict)
                return verdict
            if turn.rate_limited or turn.auth_error:
                limits += 1
            else:
                failed.add(reviewer)
        verdict = GauntletVerdict(
            node_id=task.node_id, builder=task.assigned_builder, reviewer=task.assigned_builder, attempt=job.attempt,
            passed=True, reviewed=False, reviewer_summary=_NOBODY,
        )  # fmt: skip
        self._show_verdict(verdict)
        return verdict

    def _show_verdict(self, verdict: GauntletVerdict) -> None:
        proven = [
            {"title": _line(f.root_cause_summary), "file": f.reproducer_file, "excerpt": f.stdout_tail or f.stderr_tail}
            for f in verdict.proven_failures
        ]
        payload = {
            "passed": not proven, "attempt": verdict.attempt, "tests_run": verdict.tests_run,
            "tests_failed": sum(f.tests_failed for f in verdict.proven_failures), "reviewed": verdict.reviewed,
            "summary": verdict.reviewer_summary, "proven": proven, "unproven": verdict.ignored_unproven_notes,
        }  # fmt: skip
        summary = proven[0]["title"] if proven else "It held." if verdict.reviewed else _NOBODY
        agent = verdict.reviewer if verdict.reviewed else None
        self._emit("gauntlet_verdict", agent=agent, node_id=verdict.node_id, summary=summary, payload=payload)

    async def _duel(self, job: _Job) -> DuelOutcome | None:
        """Several models build the same part and the best one is kept. None if there was no duel after all."""
        task = job.task
        awake = self._awake()
        families = {a.family for a in awake}
        size = len(families) if len(families) > 1 else min(3, len(awake))
        if size < 2:
            self._warn(f"{task.title} was meant to be a duel, but only one model is available. It is built normally.")
            return None
        seats: list[AgentId] = []
        told: set[str] = set()
        try:
            async with self._gathering:
                # shortcut: a seat that goes to rest while the others are collected is waited for
                for _ in range(size):
                    seats.append(await self._borrow([a for a in self.agents if a not in seats], seats))
            self._status(task, NodeStatus.DUELING, reason=f"{_listed([AGENT_NAMES[a] for a in seats])} build it against each other.")
            outcome = await self._checker.duel(
                task, self.build.plan.repo, {a: self.providers[a] for a in seats}, directives=self._rules(task),
                emit=self._listen(told),
            )  # fmt: skip
        except WorkshopError as error:
            self._warn(f"The duel over {task.title} came to nothing, so it is built normally: {error}")
            return None
        finally:
            for agent in seats:
                self._quota.give_back(agent)
        self.build.duels.append(outcome)
        self._quota.credit(outcome.winner, duels=1)
        task.assigned_builder = outcome.winner
        self._announce_rival(task)
        task.worktree_path, task.branch_name = Path(outcome.winning_worktree).as_posix(), outcome.winning_branch
        job.name, job.path = outcome.winning_branch.rpartition("/")[2], Path(outcome.winning_worktree)
        job.authors.add(outcome.winner)
        task.files_changed = await self._own_files(job)
        self._save()
        if "duel_winner" not in told:
            payload = {
                "winner": outcome.winner.value, "pass_rates": outcome.pass_rates, "latency_ms": outcome.median_latency_ms,
                "decided_by": outcome.decided_by, "archive_dir": outcome.archive_dir,
            }  # fmt: skip
            summary = f"{AGENT_NAMES[outcome.winner]} wins the duel over {task.title}."
            self._emit("duel_winner", agent=outcome.winner, node_id=task.node_id, summary=summary, payload=payload)
        return outcome

    # ------------------------------------------------------------ joining it

    async def _join(self, job: _Job) -> _Problem | None:
        """Cancelling a part that waits here is fine; once its merge has begun it is finished or undone."""
        async with self._merging:
            if self._broken:
                raise WorkshopError(self._broken)
            return await _see_through(self._merge(job), stop=lambda: self._closing)

    async def _merge(self, job: _Job) -> _Problem | None:
        task, build, keeper = job.task, self.build, self._keeper
        task.files_changed = await self._own_files(job)
        if not await _see_through(keeper.refresh(job.name)):
            return _Problem("It changes the same lines as a part that was joined before it.", clash=True)
        build.joining = task.node_id
        self._save()
        try:
            sha, insertions, deletions = await _see_through(keeper.merge(job.name, _subject(task)))
        except WorkshopError as error:
            build.joining = ""
            return _Problem(f"It could not be joined to the other parts: {error}", clash=True)
        # If the window closes from here on, `joining` tells resume to run these tests first.
        try:
            passed, failure = await self._checker.own_tests(keeper.integration, build.plan.repo)
        except Exception:
            await self._undo_merge()
            raise
        if failure:
            await self._undo_merge()
            return _broken_by("It works alone, but not together with the parts already joined", [failure])
        self._suite = passed, None
        build.joining = ""
        task.commit_sha = sha
        self._quota.credit(task.assigned_builder, tasks=1)
        self._status(task, NodeStatus.MERGED)
        payload = {
            "commit": sha, "files": len(task.files_changed), "insertions": insertions, "deletions": deletions,
            "tests_passed": passed,
        }  # fmt: skip
        tests = f"{passed} {'test passes' if passed == 1 else 'tests pass'}"
        summary = f"{task.title} is joined, {tests}."
        self._emit("node_merged", agent=task.assigned_builder, node_id=task.node_id, summary=summary, payload=payload)
        try:
            await _see_through(keeper.close(job.name))
        except WorkshopError as error:  # a folder left behind does no harm
            log.warning("could not close %s: %s", job.name, error)
        return None

    async def _undo_merge(self) -> None:
        try:
            await _see_through(self._keeper.undo_merge())
        except WorkshopError as error:
            self._broken = f"A part had to be taken out again and git refused: {error}"
            self._wake.set()
            raise
        self.build.joining = ""
        self._save()

    # ------------------------------------------------------------ the end

    async def _debrief(self) -> None:
        build, plan = self.build, self.build.plan
        joined = [t for t in plan.tasks if t.commit_sha and t.status is NodeStatus.MERGED]
        if joined and self._suite is None:
            self._suite = await self._checker.own_tests(self._keeper.integration, plan.repo)
        commits = await self._keeper.log()
        if plan.repo.is_existing_repo:  # git does not let the user check out a branch that is open elsewhere
            try:
                await _see_through(self._keeper.close("integration"))
            except WorkshopError as error:
                log.warning("could not close the integration checkout: %s", error)
        result = report.debrief(build, suite=self._suite, commits=commits, stats=self._quota.states())
        folder = default_runs_dir() / self._run_id
        try:
            result = report.write_reports(build, result, folder)
        except OSError as error:
            self._warn(f"The report could not be written ({error}).")
        self.result = result
        build.phase = "done"
        self._end("completed" if joined else "failed")
        summary = f"{len(joined)} of {sum(bool(t.owned_globs) for t in plan.tasks)} parts are joined. {report.tests_line(result)}"
        self._emit("build_completed", summary=summary, payload={"debrief": result.model_dump(mode="json")})
        payload = {"export_dir": str(folder), "duration_ms": self._stream.now_ms()}
        self._emit("run_completed", summary=f"Saved to {folder}", payload=payload)

    # ------------------------------------------------------------ seats

    async def _borrow(self, prefer: Sequence[AgentId], avoid: Collection[AgentId]) -> AgentId:
        order = [a for a in dict.fromkeys(prefer) if a in self.providers and a not in avoid]
        agent = await self._quota.borrow(order, avoid)
        self._turns[agent] += 1
        return agent

    def _awake(self, besides: Collection[AgentId] = ()) -> list[AgentId]:
        return [s.agent for s in self._quota.states() if s.status in _AWAKE and s.agent not in besides]

    def _possible(self, besides: Collection[AgentId]) -> bool:
        """Whether anybody else could ever come, now or after a rest."""
        states = self._quota.states()
        return any(s.status is not ProviderQuotaStatus.OFFLINE and s.agent not in besides for s in states)

    def _announce_rival(self, task: WorktreeTask) -> None:
        """The builder changed, so the announced attacker may have become the builder or its relative."""
        builder = task.assigned_builder
        rivals = [a for a in self.agents if a.family != builder.family] or [a for a in self.agents if a != builder]
        if rivals and task.assigned_reviewer not in rivals:
            task.assigned_reviewer = min(rivals, key=self._turns.__getitem__)

    # ------------------------------------------------------------ what goes into a prompt

    def _rules(self, task: WorktreeTask | None = None) -> list[UserDirective]:
        """Everything the user laid down that counts here, and a note that it was passed on."""
        build = self.build
        fixed = [
            UserDirective(id=0, text=text, injected_at_round=RoundKind.SYNTHESIS, timestamp_ms=0)
            for text in (*self.request.constraints, *build.constraints)
        ]
        node_id = task.node_id if task else None
        live = [d for d in self._steering.directives if build.targets.get(d.id) in (None, node_id)]
        build.delivered = sorted({*build.delivered, *(d.id for d in live)})
        return fixed + live

    def _first_prompt(self, job: _Job, begun: str) -> str:
        plan, task, rules = self.build.plan, job.task, self._rules(job.task)
        if task.node_id == FOUNDATION:
            return prompts.contracts(plan, task, rules, attempt=job.attempt, begun=begun)
        common = {"shared": self._shared(job), "attempt": job.attempt, "begun": begun}
        if task.node_id == ASSEMBLY:
            return prompts.integrate(plan, task, rules, how_to_run=self.build.how_to_run, **common)
        return prompts.build(plan, task, rules, **common)

    def _shared(self, job: _Job) -> dict[str, str]:
        if job.task.node_id == FOUNDATION:
            return {}
        names = [f for f in self.build.plan.task(FOUNDATION).files_changed if not IS_TEST.search(f)]
        texts, room = {}, SHARED_LIMIT
        for name, text in _read_texts(job.path, names).items():
            if text.strip() and len(text) <= room:
                texts[name] = text
                room -= len(text)
        return texts

    async def _own_files(self, job: _Job) -> list[str]:
        """What the part itself has written so far, without the rivals' tests."""
        changed = await self._keeper.changed(job.name)
        outside = set(self._keeper.outside(changed, job.task.owned_globs))
        return [f for f in changed if f not in outside]

    @staticmethod
    def _out_of_bounds(files: list[str], failures: Sequence[ProofFailure] = ()) -> _Problem:
        names = ", ".join(files[:5]) + (f" and {len(files) - 5} more" if len(files) > 5 else "")
        still = f" What still fails: {_line(failures[0].root_cause_summary)}" if failures else ""
        text = f"It changed files that belong to somebody else ({names}). Those changes were undone.{still}"
        return _Problem(text, list(failures))

    # ------------------------------------------------------------ events

    def _emit(self, event_type: EventType, **fields: Any) -> None:
        """Never raises: a badly made event must not cost anybody their work."""
        try:
            self._stream.emit(event_type, **fields)
        except Exception:
            log.exception("could not send a %s event", event_type)

    def _listen(self, told: set[str]) -> Emit:
        """`_emit` that remembers what was said, so that nothing is announced twice or not at all."""

        def emit(event_type: EventType, **fields: Any) -> None:
            told.add(event_type)
            self._emit(event_type, **fields)

        return emit

    async def _relay(self, agent: AgentId, node_id: str | None, event: ArenaEvent) -> None:
        """A provider's events. Starting and finishing a turn is ours to announce."""
        who = {"agent": agent, "node_id": node_id}
        if event.event_type == "model_reported":
            model = event.payload.get("model", "")
            if model and self.models.get(agent) != model:
                self.models[agent] = model
                self._emit("model_reported", agent=agent, summary=f"{AGENT_NAMES[agent]} runs {model}", payload={"model": model})
        elif event.event_type == "agent_stream_chunk":
            self._emit("agent_stream_chunk", detail=event.detail, **who)
        elif event.event_type == "node_tool_activity":
            self._emit("node_tool_activity", summary=event.summary, payload=event.payload, **who)
        elif event.event_type == "agent_state" and event.visual_state in WORKING:
            self._emit("agent_state", visual_state=event.visual_state, summary=event.summary, **who)

    def _status(self, task: WorktreeTask, status: NodeStatus, agent: AgentId | None = None, reason: str = "") -> None:
        task.status = status
        self._save()
        payload = {
            "status": status.value, "bounce": task.bounce_count, "max_bounces": task.max_bounces,
            "builder": task.assigned_builder.value, "reviewer": task.assigned_reviewer.value,
            "files": len(task.files_changed), "reason": reason,
        }  # fmt: skip
        if status in DONE_STATUSES or status is NodeStatus.PENDING:
            agent = None
        summary = f"{task.title}: {STATUS_WORDS[status]}"
        self._emit("node_status", agent=agent, node_id=task.node_id, summary=summary, payload=payload)

    def _warn(self, summary: str, agent: AgentId | None = None) -> None:
        self._emit("run_error", agent=agent, summary=summary, payload={"fatal": False})

    def _save(self) -> None:
        if self.build:
            self.build.directives = list(self._steering.directives)
            self.build.stats = self._quota.states()
            self._checkpoints.save(self.build)


# ---------------------------------------------------------------- small helpers


async def _see_through[T](work: Awaitable[T], stop: Callable[[], bool] = lambda: False) -> T:
    """Await `work` to its end even if we are cancelled, and pass the cancel on afterwards. When we are cancelled
    and `stop` says so, the work is cancelled too; what it must not leave half done it sees through itself."""
    task = asyncio.ensure_future(work)
    interrupted: asyncio.CancelledError | None = None
    while not task.done():
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError as error:
            interrupted = error
            if stop():
                task.cancel()
    if interrupted:
        if not task.cancelled():
            task.exception()  # marks it retrieved
        raise interrupted
    return task.result()


def _broken_by(what: str, failures: Sequence[ProofFailure]) -> _Problem:
    return _Problem(f"{what}: {_line(failures[0].root_cause_summary)}", list(failures))


def _subject(task: WorktreeTask) -> str:
    """The merge commit's first line, by which resume finds it again."""
    return f"Join {task.node_id}: {_line(task.title)}"


def _same(commit: str, sha: str | None) -> bool:
    short = commit.partition(" ")[0]
    return bool(sha and short) and (sha.startswith(short) or short.startswith(sha))


def _said(turn: WorkspaceTurnResult) -> str:
    lines = (turn.error_message or turn.summary or "the turn ended without a word").strip().splitlines()
    return lines[0][:300]


def _line(text: str) -> str:
    return " ".join(text.split())


def _listed(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _absolute(path: Path) -> Path:
    return path.resolve()


def _read_texts(root: Path, names: Sequence[str]) -> dict[str, str]:
    texts = {}
    for name in names:
        try:
            texts[name] = (root / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
    return texts


def _attack_files(root: Path, glob: str) -> dict[str, bytes]:
    """The rivals' tests as they are now. Nobody but a rival may write one."""
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.glob(glob) if f.is_file()}


def _put_back(path: Path, content: bytes | None) -> None:
    if content is None:
        path.unlink(missing_ok=True)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
