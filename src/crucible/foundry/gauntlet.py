"""Proof or silence: a rival attacks a part with a test, and only what our own run of it shows is believed.

A test counts when it ran and failed twice in a row and the attack file itself is sound. A file that cannot be loaded,
a typo in it, a test that fails only sometimes or never ends: all of that is a note, never a reason to send a part back.
"""
# ruff: noqa: ASYNC240  (local file operations of a few milliseconds)

from __future__ import annotations

import asyncio
import contextlib
import re
import statistics
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath

from crucible.contracts import (
    AGENT_NAMES,
    AgentId,
    AgentProvider,
    AgentVisualState,
    ArenaEvent,
    DuelCellResult,
    DuelOutcome,
    Emit,
    GauntletVerdict,
    ProofFailure,
    RepoProfile,
    UserDirective,
    WorkshopError,
    WorkspaceTurnResult,
    WorktreeTask,
)
from crucible.prompts.attack import NOTHING_FOUND, UNPROVEN, attack_prompt

from .checks import TIMED_OUT, Ran, count_tests, run_command
from .worktree_mgr import WorktreeManager

ATTACK_TURNS = 40
BUILD_TURNS = 80
TIMED_RUNS = 3
LONG_RUN_MS = 20_000  # one timed run of this length says enough
STDOUT_TAIL = 4000
EXCERPT = 600

# What runners print when a file, not a test in it, is broken.
_NOT_LOADED = re.compile(
    r"_FailedTest|Test suite failed to run|could not compile|\[(?:build|setup) failed\]|ERROR collecting|during collection"
)
_NODE_FAILURE = re.compile(r"^\s*(?:✖|not ok \d+ -) (.+?)(?: \([\d.]+ms\))?\s*$", re.M)
_NODE_TYPO = re.compile(r"ReferenceError: .+ is not defined\s+at .*?([^/\\]+?):\d+:\d+\)?")
_PYTEST_PLACE = re.compile(r"^(\S.*?):\d+: ", re.M)
_WORRY = re.compile(rf"^\W*{UNPROVEN}\W*(.+)$", re.M | re.I)


@dataclass(frozen=True)
class Failure:
    test: str
    message: str
    text: str


@dataclass(frozen=True)
class Shot:
    """One run of the tests."""

    ran: Ran
    passed: int
    failures: list[Failure]
    broken: str = ""  # why the files themselves are at fault; then the failures mean nothing
    seconds: float | None = None  # inside the tests, without starting the runner; if the runner tells


@dataclass(frozen=True)
class Finding:
    """What one attack file amounts to in one checkout."""

    proof: ProofFailure | None = None
    note: str = ""  # why it counts for nothing
    tests: int = 0


@dataclass
class Contestant:
    agent: AgentId
    provider: AgentProvider
    number: int
    name: str
    path: Path = Path()
    out: str = ""  # why it is no longer in the duel
    files: list[str] = field(default_factory=list)  # what it built
    own_failure: ProofFailure | None = None
    own_tests: int = 0
    findings: dict[str, Finding] = field(default_factory=dict)  # attack file -> how it went here
    lint_clean: bool = True
    latency_ms: float = 0.0


class GauntletEngine:
    """Implements contracts.Checker.

    `build_prompt` writes the prompt for a builder's turn inside a duel. `note` hears how every turn of a duel ended,
    because `duel` has no other way to say that somebody ran into a limit.
    """

    def __init__(
        self,
        keeper: WorktreeManager,
        build_prompt: Callable[[WorktreeTask, Sequence[UserDirective]], str],
        *,
        effort: str = "high",
        turn_timeout: int = 1200,
        test_timeout: float = 300,
        note: Callable[[WorkspaceTurnResult], object] = lambda result: None,
    ) -> None:
        self._keeper = keeper
        self._build_prompt = build_prompt
        self._effort = effort
        self._turn_timeout = turn_timeout
        self._test_timeout = test_timeout
        self._note = note

    # --- the contract ------------------------------------------------------------------------

    async def own_tests(self, path: Path, profile: RepoProfile) -> tuple[int, ProofFailure | None]:
        shot = await self._shoot(path, profile, [])
        if shot.ran.exit_code == 0 or (shot.ran.exit_code == 5 and _is_pytest(profile.test_command)):
            return shot.passed, None  # 5: pytest found no tests
        return shot.passed, self._proof("", profile.test_command, shot, path)

    async def attack(
        self,
        task: WorktreeTask,
        path: Path,
        profile: RepoProfile,
        reviewer: AgentProvider,
        *,
        attempt: int,
        directives: Sequence[UserDirective],
        emit: Emit,
    ) -> tuple[GauntletVerdict, WorkspaceTurnResult]:
        agent = reviewer.agent_id
        if agent == task.assigned_builder:
            raise WorkshopError(f"{AGENT_NAMES[agent]} cannot review its own part.")
        path = Path(path)
        file = _free_name(path, profile, task.node_id, str(attempt))
        built = await self._keeper.changed(await self._keeper.name_of(path))
        turn, meddled = await self._write_attack(task, path, profile, reviewer, file, attempt, directives, emit, built)
        verdict = GauntletVerdict(node_id=task.node_id, builder=task.assigned_builder, reviewer=agent, attempt=attempt,
                                  passed=False, reviewer_summary=turn.summary)
        if not turn.ok:
            return verdict.model_copy(update={"reviewed": False}), turn

        notes = [f"Changed {', '.join(meddled)} instead of only writing a test. That was put back."] if meddled else []
        proven: list[ProofFailure] = []
        tests = 0
        attack_file = path / file
        try:
            if attack_file.is_file():
                emit("gauntlet_attack", agent=agent, node_id=task.node_id, summary=f"The attack on {task.title} is running",
                     payload={"phase": "running", "file": file, "title": _first_title(attack_file) or task.title})
                found = await self._judge(path, profile, file)
                if found.proof:
                    proven.append(found.proof)
                    with _aside(attack_file):
                        suite = await self._settled(path, profile, notes)
                    tests = found.tests
                else:
                    if found.note:
                        notes.append(found.note)
                        attack_file.unlink()
                    suite = await self._settled(path, profile, notes)
                    if suite[1] and attack_file.is_file():
                        with _aside(attack_file):
                            alone = await self._settled(path, profile, notes)
                        if not alone[1]:
                            notes.append("The attack passes by itself and makes other tests fail, so it was thrown out.")
                            attack_file.unlink()
                            suite = alone
            else:
                suite = await self._settled(path, profile, notes)
        except BaseException:  # stopped or failed before it was judged, so nobody may take it for a proof later
            attack_file.unlink(missing_ok=True)
            raise
        passed, failure = suite
        if failure:
            proven.append(failure)
        tests += passed + (failure.tests_failed if failure else 0)

        worries = [w.strip() for w in _WORRY.findall(turn.summary)]
        if not worries and not proven and turn.summary.strip() and NOTHING_FOUND.lower() not in turn.summary.lower():
            worries = [_clip(turn.summary.strip(), 300)]
        verdict = verdict.model_copy(update={
            "passed": not proven, "proven_failures": proven, "ignored_unproven_notes": [*notes, *worries],
            "tests_run": tests, "attack_files": _attack_files(path, profile, task.node_id),
        })
        failed = sum(p.tests_failed for p in proven)
        summary = proven[0].root_cause_summary if proven else f"{task.title} held against {tests} tests"
        emit("gauntlet_verdict", agent=agent, node_id=task.node_id, summary=summary, payload={
            "passed": verdict.passed, "attempt": attempt, "tests_run": tests, "tests_failed": failed, "reviewed": True,
            "summary": turn.summary,
            "proven": [{"title": p.root_cause_summary, "file": p.reproducer_file, "excerpt": _excerpt(p)} for p in proven],
            "unproven": verdict.ignored_unproven_notes,
        })
        return verdict, turn

    async def duel(
        self,
        task: WorktreeTask,
        profile: RepoProfile,
        contestants: Mapping[AgentId, AgentProvider],
        *,
        directives: Sequence[UserDirective],
        emit: Emit,
    ) -> DuelOutcome:
        # The folders carry no model names: whoever attacks one sees where it is.
        everyone = [Contestant(agent, provider, n, f"duel-{task.node_id}-{n}")
                    for n, (agent, provider) in enumerate(contestants.items(), 1)]
        emit("duel_started", node_id=task.node_id, summary=f"{len(everyone)} models build {task.title} side by side",
             payload={"contestants": [c.agent.value for c in everyone]})
        async with _side_by_side() as group:
            for c in everyone:
                group.create_task(self._build(c, task, profile, directives, emit))
        for c in everyone:
            if c.out:
                emit("agent_state", agent=c.agent, node_id=task.node_id, visual_state=AgentVisualState.ERROR,
                     summary=_clip(f"{AGENT_NAMES[c.agent]} is out of the duel: {c.out}", 300))
        standing = [c for c in everyone if not c.out]
        if not standing:
            raise WorkshopError(f"Nobody in the duel for {task.title} built anything that runs. "
                                + " ".join(f"{AGENT_NAMES[c.agent]}: {c.out}" for c in everyone))

        suites = await self._write_suites(standing, task, profile, directives, emit)
        matrix = await self._run_matrix(standing, suites, task, profile, emit)
        rates = {c.agent.value: _share(matrix, c.agent) for c in everyone}
        sound = [file for file in suites if any(not c.findings[file].note for c in standing)]
        for c in standing:  # one after the other, so that they do not slow each other down
            await self._measure(c, sound, suites, profile)
        ranked = sorted(standing, key=lambda c: (-rates[c.agent.value], not c.lint_clean, c.latency_ms))
        winner = ranked[0]

        archive = ""
        for c in everyone:
            if c is winner or c.path == Path():
                continue
            if c.files:
                patch = await self._keeper.save_diff(c.name, task.node_id, f"{c.agent.value}.patch")
                archive = str(patch.parent)
            await self._keeper.close(c.name)
        for file, (_, text) in suites.items():
            if not winner.findings[file].note:  # what it withstood guards it from now on; what broke it is to be fixed
                _place(winner.path / file, text)
        await self._keeper.commit(winner.name, f"Build {task.title}")

        outcome = DuelOutcome(
            node_id=task.node_id, contestants=[c.agent for c in everyone], matrix=matrix, pass_rates=rates,
            median_latency_ms={c.agent.value: c.latency_ms for c in standing}, winner=winner.agent,
            winning_branch=self._keeper.branch(winner.name), winning_worktree=str(winner.path), archive_dir=archive,
            decided_by=_why(ranked, rates),
            open_failures=[p for p in (winner.own_failure, *(f.proof for f in winner.findings.values())) if p],
        )
        emit("duel_winner", agent=winner.agent, node_id=task.node_id, summary=outcome.decided_by, payload={
            "winner": winner.agent.value, "pass_rates": rates, "latency_ms": outcome.median_latency_ms,
            "decided_by": outcome.decided_by, "archive_dir": archive,
        })
        return outcome

    # --- turns -------------------------------------------------------------------------------

    async def _turn(
        self, provider: AgentProvider, task: WorktreeTask, path: Path, prompt: str, files: list[str], max_turns: int,
        profile: RepoProfile, emit: Emit,
    ) -> WorkspaceTurnResult:
        async def on_event(event: ArenaEvent) -> None:
            emit(event.event_type, agent=event.agent or provider.agent_id, node_id=task.node_id, summary=event.summary,
                 detail=event.detail, url_or_query=event.url_or_query, visual_state=event.visual_state,
                 payload=event.payload)

        return await provider.invoke_workspace(
            cwd=str(path), prompt=prompt, owned_globs=files, max_turns=max_turns, timeout_seconds=self._turn_timeout,
            on_event=on_event, effort=self._effort, commands=[c for c in (profile.test_command, profile.lint_command) if c],
        )

    async def _write_attack(
        self, task: WorktreeTask, path: Path, profile: RepoProfile, reviewer: AgentProvider, file: str, attempt: int,
        directives: Sequence[UserDirective], emit: Emit, built: Sequence[str], duel: bool = False,
    ) -> tuple[WorkspaceTurnResult, list[str]]:
        """The reviewer's turn. Afterwards the checkout differs by the attack file at most, however the turn ended.
        Also returns the files that had to be put back."""
        earlier = _attack_files(path, profile, task.node_id)
        prompt = attack_prompt(
            task, file=file, command=_focused(profile.test_command, [file]), attempt=attempt, directives=directives,
            built=[f for f in built if f not in earlier], earlier=earlier, duel=duel,
        )
        emit("gauntlet_attack", agent=reviewer.agent_id, node_id=task.node_id,
             summary=f"{AGENT_NAMES[reviewer.agent_id]} is looking for a way to break {task.title}",
             payload={"phase": "writing", "file": file, "title": task.title})
        before = await self._keeper.snapshot(path)
        turn = None
        try:
            turn = await self._turn(reviewer, task, path, prompt, [file], ATTACK_TURNS, profile, emit)
        finally:
            meddled = await self._keeper.put_back(path, before, keep=[file] if turn and turn.ok else [])
        if not turn.ok:
            return turn, []
        if meddled:
            emit("scope_violation", agent=reviewer.agent_id, node_id=task.node_id, payload={"files": meddled},
                 summary=f"{AGENT_NAMES[reviewer.agent_id]} changed files instead of writing a test; they were put back")
        return turn, meddled

    # --- running tests -----------------------------------------------------------------------

    async def _shoot(self, path: Path, profile: RepoProfile, files: Sequence[str]) -> Shot:
        """Run these test files, or everything."""
        command = _focused(profile.test_command, files)
        with tempfile.TemporaryDirectory(prefix="crucible-", ignore_cleanup_errors=True) as tmp:
            report = Path(tmp) / "report.xml"
            if _is_pytest(command):
                command = [*command, "--tb=short", "-o", "junit_family=xunit1", f"--junitxml={report}"]
            ran = await run_command(command, path, self._test_timeout)
            cases = _read_report(report)
        names = {PurePosixPath(f).name for f in files}
        if cases is None:
            return _from_output(ran, names)
        return _from_report(ran, cases, names, path)

    async def _judge(self, path: Path, profile: RepoProfile, file: str) -> Finding:
        shot = await self._shoot(path, profile, [file])
        tests = shot.passed + len(shot.failures)
        if shot.broken:
            return Finding(note=f"The attack does not count: {shot.broken}.")
        if not shot.failures:
            return Finding(tests=tests)
        again = await self._shoot(path, profile, [file])
        names = {f.test for f in again.failures}
        both = [f for f in shot.failures if f.test in names]
        if again.broken or not both:
            return Finding(note="The attack does not count: it failed once and then passed.")
        command = _focused(profile.test_command, [file])
        return Finding(proof=self._proof(file, command, replace(shot, failures=both), path), tests=tests)

    async def _settled(self, path: Path, profile: RepoProfile, notes: list[str]) -> tuple[int, ProofFailure | None]:
        """The whole suite; a failure has to happen twice."""
        first = await self.own_tests(path, profile)
        if not first[1]:
            return first
        second = await self.own_tests(path, profile)
        if not second[1]:
            notes.append(f"The project's own tests failed once and then passed: {first[1].root_cause_summary}")
        return second

    def _proof(self, file: str, command: Sequence[str], shot: Shot, path: Path) -> ProofFailure:
        def local(text: str) -> str:
            return text.replace(str(path), ".").replace(path.as_posix(), ".")

        if shot.ran.exit_code == TIMED_OUT:
            cause = f"The tests did not finish in {self._test_timeout:g} seconds"
        elif shot.failures:
            first = shot.failures[0]
            said = (first.message.strip().splitlines() or [""])[0]
            # A test is named after what it found. A bare comparison adds values and paths, but no sense.
            bare = re.match(r"(?:AssertionError: )?assert\b|AssertionError$", said)
            cause = _in_words(first.test) if bare or not said else f"{_in_words(first.test)}: {said}"
        else:
            errors = re.findall(r"^E? *(\w*(?:Error|Exception)\b.*)$", shot.ran.output, re.M)
            lines = shot.ran.output.strip().splitlines()
            cause = (errors or lines or [f"exit code {shot.ran.exit_code}"])[-1]
        return ProofFailure(
            reproducer_file=file, test_command=list(command), exit_code=shot.ran.exit_code,
            stdout_tail=local(shot.ran.stdout)[-STDOUT_TAIL:], stderr_tail=local(shot.ran.stderr)[-STDOUT_TAIL:],
            root_cause_summary=_clip(local(cause).strip(), 200),
            tests_failed=len(shot.failures) or count_tests(shot.ran.output)[1],
        )

    # --- duels -------------------------------------------------------------------------------

    async def _build(
        self, c: Contestant, task: WorktreeTask, profile: RepoProfile, directives: Sequence[UserDirective], emit: Emit
    ) -> None:
        try:
            c.path = await self._keeper.open(c.name, fresh=True)
            own = task.model_copy(update={"assigned_builder": c.agent, "branch_name": self._keeper.branch(c.name),
                                          "worktree_path": str(c.path)})
            turn = await self._turn(c.provider, own, c.path, self._build_prompt(own, directives), own.owned_globs,
                                    BUILD_TURNS, profile, emit)
            self._note(turn)
            if not turn.ok:
                c.out = turn.error_message or "its turn failed."
                return
            changed = await self._keeper.changed(c.name)
            if stray := self._keeper.outside(changed, task.owned_globs):
                emit("scope_violation", agent=c.agent, node_id=task.node_id, payload={"files": stray},
                     summary=f"{AGENT_NAMES[c.agent]} changed files outside its part; they were put back")
                await self._keeper.restore(c.name, stray)
            c.files = [f for f in changed if f not in stray]
            if not c.files:
                c.out = "it wrote nothing."
                return
            c.own_tests, c.own_failure = await self.own_tests(c.path, profile)
            if c.own_failure and not c.own_tests:
                c.out = f"{c.own_failure.root_cause_summary}."
            elif profile.lint_command:
                lint = await run_command(profile.lint_command, c.path, self._test_timeout)
                c.lint_clean = lint.exit_code == 0
        except WorkshopError as e:
            c.out = str(e)

    async def _write_suites(
        self, standing: list[Contestant], task: WorktreeTask, profile: RepoProfile, directives: Sequence[UserDirective],
        emit: Emit,
    ) -> dict[str, tuple[AgentId, bytes]]:
        """attack file -> (who wrote it, its text). Everybody works in a rival's checkout, one to each."""
        suites: dict[str, tuple[AgentId, bytes]] = {}

        async def write(c: Contestant, rival: Contestant) -> None:
            file = _free_name(rival.path, profile, task.node_id, f"d{c.number}")
            turn, _ = await self._write_attack(task, rival.path, profile, c.provider, file, 1, directives, emit,
                                               rival.files, duel=True)
            self._note(turn)
            if (rival.path / file).is_file():
                suites[file] = (c.agent, (rival.path / file).read_bytes())
                (rival.path / file).unlink()

        async with _side_by_side() as group:
            for n, c in enumerate(standing):
                group.create_task(write(c, standing[(n + 1) % len(standing)]))
        return dict(sorted(suites.items()))

    async def _run_matrix(
        self, standing: list[Contestant], suites: dict[str, tuple[AgentId, bytes]], task: WorktreeTask,
        profile: RepoProfile, emit: Emit,
    ) -> list[DuelCellResult]:
        """Every suite against every version. Whoever's own tests fail loses the cell against themselves."""
        written = {agent: file for file, (agent, _) in suites.items()}
        matrix: list[DuelCellResult] = []

        async def defend(c: Contestant) -> None:
            for attacker in standing:
                file = written.get(attacker.agent)
                finding = Finding(note="No attack came from this side.")
                if file:
                    emit("gauntlet_attack", agent=attacker.agent, node_id=task.node_id,
                         summary=f"{AGENT_NAMES[attacker.agent]}'s attack runs against {AGENT_NAMES[c.agent]}'s version",
                         payload={"phase": "running", "file": file, "title": task.title})
                    with _placed(c.path / file, suites[file][1]):
                        finding = c.findings[file] = await self._judge(c.path, profile, file)
                own = c.own_failure if attacker is c else None
                proofs = [p for p in (finding.proof, own) if p]
                failed = sum(p.tests_failed for p in proofs)
                cell = DuelCellResult(
                    attacker=attacker.agent, defender=c.agent, passed=not proofs, tests_failed=failed,
                    tests_run=finding.tests + (own.tests_failed if own else 0),
                    failure_excerpt=_excerpt(proofs[0]) if proofs else finding.note,
                )
                matrix.append(cell)
                emit("duel_cell_result", agent=attacker.agent, node_id=task.node_id,
                     summary=proofs[0].root_cause_summary if proofs else "", payload={
                         "attacker": cell.attacker.value, "defender": cell.defender.value, "passed": cell.passed,
                         "tests_run": cell.tests_run, "tests_failed": failed, "excerpt": cell.failure_excerpt})

        async with _side_by_side() as group:
            for c in standing:
                group.create_task(defend(c))
        order = [c.agent for c in standing]
        return sorted(matrix, key=lambda cell: (order.index(cell.attacker), order.index(cell.defender)))

    async def _measure(
        self, c: Contestant, files: list[str], suites: dict[str, tuple[AgentId, bytes]], profile: RepoProfile
    ) -> None:
        """The same attacks for everybody, timed; without any, the project's own tests."""
        with contextlib.ExitStack() as stack:
            for file in files:
                stack.enter_context(_placed(c.path / file, suites[file][1]))
            times: list[float] = []
            while len(times) < TIMED_RUNS:
                shot = await self._shoot(c.path, profile, files)
                times.append(shot.ran.duration_ms if shot.seconds is None else shot.seconds * 1000)
                if shot.ran.duration_ms > LONG_RUN_MS:
                    break
        c.latency_ms = round(statistics.median(times), 2)


# --- files -----------------------------------------------------------------------------------


def _pattern(profile: RepoProfile) -> str:
    glob = profile.attack_glob.replace("**/", "")
    if "*" in glob:
        return glob
    path = PurePosixPath(glob)
    return str(path.with_name(f"{path.stem}_*{path.suffix}"))


def _free_name(path: Path, profile: RepoProfile, node_id: str, label: str) -> str:
    """tests/test_gauntlet_<node>_<label>.py, and never the name of a file that is there already."""
    for more in ("", *"bcdefghijklmnopqrstuvwxyz"):
        file = _pattern(profile).replace("*", f"{node_id.replace('-', '_')}_{label}{more}")
        if not (path / file).exists():
            return file
    raise WorkshopError(f"There are too many attack files for {node_id}. Delete some and resume the build.")


def _attack_files(path: Path, profile: RepoProfile, node_id: str) -> list[str]:
    pattern = _pattern(profile)
    start, _, end = PurePosixPath(pattern).name.partition("*")
    name = re.compile(rf"{re.escape(start)}{re.escape(node_id.replace('-', '_'))}_d?\d+[a-z]?{re.escape(end)}")
    folder = PurePosixPath(pattern).parent
    if not (path / folder).is_dir():
        return []
    return sorted((folder / p.name).as_posix() for p in (path / folder).iterdir() if name.fullmatch(p.name))


def _place(file: Path, text: bytes) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text)


@contextlib.contextmanager
def _placed(file: Path, text: bytes) -> Iterator[None]:
    _place(file, text)
    try:
        yield
    finally:
        file.unlink(missing_ok=True)


@contextlib.contextmanager
def _aside(file: Path) -> Iterator[None]:
    text = file.read_bytes()
    file.unlink()
    try:
        yield
    finally:
        _place(file, text)


# --- reading results -------------------------------------------------------------------------


def _is_pytest(command: Sequence[str]) -> bool:
    return any(PurePosixPath(part.replace("\\", "/")).stem in ("pytest", "py.test") for part in command)


def _focused(command: Sequence[str], files: Sequence[str]) -> list[str]:
    """The same command for these files only, where the runner can do that; else all of it."""
    if not files:
        return list(command)
    words = [PurePosixPath(part.replace("\\", "/")).stem for part in command]
    if _is_pytest(command) or "jest" in words or "vitest" in words or (words[0] == "node" and "--test" in command):
        return [*command, *files]
    if words[0] in ("npm", "pnpm"):
        return [*command, *([] if "--" in command else ["--"]), *files]
    if words[0] == "cargo" and all(PurePosixPath(f).parent == PurePosixPath("tests") for f in files):
        return [*command, *(x for f in files for x in ("--test", PurePosixPath(f).stem))]
    return list(command)


def _read_report(report: Path) -> list[ET.Element] | None:
    try:
        return list(ET.parse(report).iter("testcase"))
    except (OSError, ET.ParseError):
        return None


def _from_report(ran: Ran, cases: list[ET.Element], names: set[str], path: Path) -> Shot:
    """From pytest's own report. `names` are the attack files; without any, everything counts."""
    passed, failures, faults, seconds, seen = 0, [], [], 0.0, 0
    for case in cases:
        if names and not {name.rpartition(".")[0] for name in names} & set(
            re.split(r"[\\/. ]", f"{case.get('file', '')} {case.get('classname', '')} {case.get('name', '')}")
        ):
            continue
        seen += 1
        seconds += float(case.get("time") or 0)
        failure, error = case.find("failure"), case.find("error")
        if failure is not None:
            one = Failure(case.get("name", ""), failure.get("message", ""), failure.text or "")
            failures.append(one)
            if fault := _own_fault(one, names, path):
                faults.append(fault)
        elif error is not None:
            said = re.findall(r"^E +(\S.*)$", error.text or "", re.M) or [error.get("message") or "no details"]
            faults.append(f"it stops with an error outside its tests ({_clip(said[-1], 100)})")
            test = case.get("name", "")
            if error.get("message") == "collection failure":
                test = f"{test.replace('.', '/')}.py cannot be loaded"
            if not names:
                failures.append(Failure(test, said[-1], error.text or ""))
        elif case.find("skipped") is None:
            passed += 1
    if names and not faults:
        if ran.exit_code == TIMED_OUT:
            faults.append("it did not finish")
        elif not seen:
            faults.append("there is no test in it that runs")
        elif failures and ran.exit_code != 1:
            faults.append(f"the test runner itself failed (exit code {ran.exit_code})")
    return Shot(ran, passed, failures, faults[0] if names and faults else "", seconds)


def _own_fault(failure: Failure, names: set[str], path: Path) -> str:
    """Whether a failing test shows a mistake of its own instead of one in the part."""
    message = failure.message
    if "[XPASS(strict)]" in message + failure.text:
        return "it expects a failure that does not happen"
    places = _PYTEST_PLACE.findall(failure.text)
    at_home = bool(places) and PurePosixPath(places[-1].replace("\\", "/")).name in names
    if at_home and re.match(r"(?:NameError|UnboundLocalError)\b", message):
        return f"there is a typo in it ({_clip(message, 100)})"
    if missing := re.match(r"ModuleNotFoundError: No module named '([^'.]+)", message):
        places = [path / folder / f"{missing[1]}{end}" for folder in ("", "src", "lib") for end in ("", ".py")]
        if not any(p.exists() for p in places):
            return f"it needs {missing[1]}, which this project does not have"
    return ""


def _from_output(ran: Ran, names: set[str]) -> Shot:
    """From what any other runner prints."""
    passed, failed = count_tests(ran.output)
    found = [m for m in dict.fromkeys(_NODE_FAILURE.findall(ran.output)) if m != "failing tests:"]
    failures = [Failure(test, _message_after(ran.output, test), "") for test in found[:failed]]
    failures += [Failure("", "", "")] * (failed - len(failures))
    broken = ""
    if names:
        if ran.exit_code == TIMED_OUT:
            broken = "it did not finish"
        elif _NOT_LOADED.search(ran.output) or any(PurePosixPath(t.replace("\\", "/")).name in names for t in found):
            broken = "the file cannot be loaded"
        elif any(typo in names for typo in _NODE_TYPO.findall(ran.output)):
            broken = "there is a typo in it"
        elif ran.exit_code and not failed:
            broken = "no test in it ran"
        elif not ran.exit_code and not passed:
            broken = "there is no test in it that runs"
        elif not ran.exit_code:
            failures = []
    return Shot(ran, passed, failures, broken)


def _message_after(output: str, test: str) -> str:
    """Node prints a failing test a second time, with the error below it."""
    after = output.rpartition(test)[2].splitlines()[1:]
    return next((line.strip() for line in after if line.strip()), "")


def _first_title(file: Path) -> str:
    text = file.read_text("utf-8", "replace")
    found = re.search(r"^\s*(?:async )?def (test\w+)|\b(?:test|it)\(\s*(['\"`])(.+?)\2", text, re.M)
    return _in_words(found[1] or found[3]) if found else ""


def _in_words(test: str) -> str:
    """test_a_refund_of_zero_is_refused[usd] -> a refund of zero is refused [usd]"""
    name, bracket, case = test.partition("[")
    if " " not in name:
        name = name.removeprefix("test").replace("_", " ").strip() or name
    return f"{name} {bracket}{case}".strip() or "a test"


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[: limit - 1].rstrip()}…"


def _excerpt(proof: ProofFailure) -> str:
    lines = proof.stdout_tail.splitlines()
    errors = [line for line in lines if line.startswith("E ")]
    return _clip("\n".join(errors) or proof.stdout_tail.strip()[-EXCERPT:] or proof.stderr_tail.strip()[-EXCERPT:], EXCERPT)


@contextlib.asynccontextmanager
async def _side_by_side():
    """A task group whose first error comes out as itself, so that callers can catch a WorkshopError."""
    try:
        async with asyncio.TaskGroup() as group:
            yield group
    except BaseExceptionGroup as errors:
        raise errors.exceptions[0] from errors


# --- who wins --------------------------------------------------------------------------------


def _share(matrix: list[DuelCellResult], agent: AgentId) -> float:
    cells = [cell.passed for cell in matrix if cell.defender == agent]
    return round(sum(cells) / len(cells), 3) if cells else 0.0


def _why(ranked: list[Contestant], rates: dict[str, float]) -> str:
    winner, *rest = ranked
    name = AGENT_NAMES[winner.agent]
    if not rest:
        return f"Only {name}'s version ran at all."
    second = rest[0]
    share, next_share = rates[winner.agent.value], rates[second.agent.value]
    if share > next_share:
        held = "every attack" if share == 1 else f"{share:.0%} of the attacks"
        return f"{name}'s version held against {held}; the next best, {AGENT_NAMES[second.agent]}'s, against {next_share:.0%}."
    if winner.lint_clean and not second.lint_clean:
        return f"{name}'s version held as well as {AGENT_NAMES[second.agent]}'s, and its code is cleaner."
    if winner.latency_ms == second.latency_ms:
        return f"{name}'s and {AGENT_NAMES[second.agent]}'s versions held equally well and are equally fast; the first was taken."
    return (f"{name}'s version held as well as {AGENT_NAMES[second.agent]}'s and was faster: "
            f"{winner.latency_ms:.0f} ms against {second.latency_ms:.0f} ms.")
