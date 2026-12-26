"""The four ways into the second act, from end to end: scripted models, but real git, real worktrees and real pytest."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import pytest
from crucible.foundry.scheduler import BuildRequest
from typer.testing import CliRunner

from crucible import runtime
from crucible.cli import app
from crucible.contracts import AgentId, ArenaMode, GateDecision, NodeStatus, PipelineEntryKind
from crucible.engine.replay import ReplaySession
from crucible.engine.store import Store
from crucible.tui.build_state import BuildState

C, G, P = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
LIMIT = 110  # seconds; a build that hangs must fail, not stall the suite


def git(where: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=where, capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def python_repo(folder: Path) -> Path:
    """Somebody's project, with work they have not committed yet."""
    (folder / "src" / "bakery").mkdir(parents=True)
    (folder / "tests").mkdir()
    (folder / "pyproject.toml").write_text(
        '[project]\nname = "bakery"\nversion = "1.0"\nrequires-python = ">=3.12"\n\n[dependency-groups]\ndev = ["pytest"]\n\n'
        '[tool.pytest.ini_options]\npythonpath = ["src", "."]\n', encoding="utf-8")  # fmt: skip
    (folder / "src" / "bakery" / "__init__.py").write_text("", encoding="utf-8")
    (folder / "src" / "bakery" / "prices.py").write_text("def total(prices):\n    return sum(prices)\n", encoding="utf-8")
    (folder / "tests" / "test_prices.py").write_text(
        "from bakery.prices import total\n\n\ndef test_total():\n    assert total([1, 2]) == 3\n", encoding="utf-8")  # fmt: skip
    git(folder, "init", "-q", "-b", "main")
    git(folder, "config", "user.name", "Baker")
    git(folder, "config", "user.email", "baker@example.com")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", "the shop opens")
    (folder / "src" / "bakery" / "prices.py").write_text("def total(prices):\n    return sum(prices)  # not finished\n", encoding="utf-8")
    (folder / "notes.txt").write_text("buy flour", encoding="utf-8")
    return folder


class Watcher:
    """Keeps every event and answers the gate."""

    def __init__(self, session, decision: GateDecision | None = None, stop_when=None):
        self.session, self.decision, self.stop_when = session, decision, stop_when
        self.events, self.stopped = [], asyncio.Event()

    async def __call__(self, event):
        self.events.append(event)
        if event.event_type == "launch_gate_ready" and self.decision:
            await self.session.decide(self.decision)
        if self.stop_when and self.stop_when(event):
            self.stopped.set()

    def of(self, kind: str) -> list:
        return [e for e in self.events if e.event_type == kind]

    async def watch(self) -> Watcher:
        async with asyncio.timeout(LIMIT):
            await self.session.run(self)
        fatal = [e.summary for e in self.of("run_error") if e.payload.get("fatal")]
        assert not fatal, fatal
        return self


def assert_a_working_repo(repo: Path, branch: str = "main") -> None:
    assert git(repo, "status", "--porcelain") == ""
    assert git(repo, "branch", "--show-current") == branch
    assert git(repo, "worktree", "list").count("\n") == 0  # nothing left lying around
    python = next(p for p in (repo / ".venv/Scripts/python.exe", repo / ".venv/bin/python") if p.exists())
    run = subprocess.run([python, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=repo, capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout


async def test_ship_debates_builds_breaks_repairs_and_delivers(tmp_path):
    session = runtime.build_ship(runtime.demo_brief(ArenaMode.WARROOM), parent=tmp_path, auto_ship=True, mock=True, speed=0)
    seen = await Watcher(session).watch()

    done = session.result
    assert done.all_tests_passed and not done.escalated_nodes and done.total_tests_passed > 20
    assert len(done.merged_nodes) == 6
    broken = [e for e in seen.of("gauntlet_verdict") if not e.payload["passed"]]
    assert broken and all(e.payload["proven"] for e in broken)  # a real test really failed ...
    back = [e.node_id for e in seen.of("node_status") if e.payload["status"] == NodeStatus.BOUNCED.value]
    assert broken[0].node_id in back and broken[0].node_id in done.merged_nodes  # ... and the part came back and held

    repo = Path(done.output_repo_path)
    assert repo.parent == tmp_path
    assert_a_working_repo(repo)
    assert "porch" in repo.name
    assert list((repo / "tests").glob("test_gauntlet_*.py"))  # the attacks stay as tests

    # Both acts are one recording: one run, in order, and the end comes once.
    assert [e.seq for e in seen.events] == sorted({e.seq for e in seen.events})
    assert len(seen.of("run_started")) == len(seen.of("build_started")) == len(seen.of("run_completed")) == 1
    store = Store()
    runs = store.list_runs()
    assert len(runs) == 1 and runs[0].status == "completed" and runs[0].champion
    again = []

    async def keep(event):
        again.append(event)

    async def now(_seconds):
        return None

    await ReplaySession(store, runs[0].run_id, sleep=now).run(keep)
    state = BuildState()
    for event in again:
        state.apply(event, event.timestamp_ms / 1000)
    assert state.debrief == done


async def test_nobody_reviews_their_own_work(tmp_path):
    session = runtime.build_ship(runtime.demo_brief(ArenaMode.STUDIO), parent=tmp_path, auto_ship=True, mock=True, speed=0)
    await Watcher(session).watch()
    verdicts = session.result.gauntlet_verdicts
    assert verdicts and all(v.reviewer.family is not v.builder.family for v in verdicts)


async def test_a_build_with_a_duel_keeps_only_the_best_version(tmp_path):
    request = BuildRequest(entry_kind=PipelineEntryKind.BUILD, title="Porch Light", spec="# Porch Light\nA lamp.", repo=tmp_path / "lamp",
                           duels=["overlap"], auto_ship=True, mock=True)  # fmt: skip
    session = runtime.build_foundry(request, speed=0)
    seen = await Watcher(session).watch()
    cells = {(e.payload["attacker"], e.payload["defender"]): e.payload["passed"] for e in seen.of("duel_cell_result")}
    assert len(cells) == 9 and not all(cells.values())
    [duel] = session.result.duel_outcomes
    assert duel.winner is P  # right and fast; one rival is wrong, the other slow
    assert duel.median_latency_ms[P] < duel.median_latency_ms[G]
    assert "overlap" in session.result.merged_nodes and session.result.all_tests_passed
    assert_a_working_repo(tmp_path / "lamp")
    archive = Path(duel.archive_dir)
    archive = archive if archive.is_absolute() else tmp_path / "lamp" / archive
    assert len(list(archive.iterdir())) == 2


async def test_a_feature_never_touches_what_the_user_is_working_on(tmp_path):
    repo = python_repo(tmp_path / "bakery")
    before = {p.relative_to(repo).as_posix(): p.read_bytes() for p in repo.rglob("*") if p.is_file() and ".git" not in p.parts}
    head, status, config = git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain"), (repo / ".git/config").read_bytes()

    request = BuildRequest(entry_kind=PipelineEntryKind.FEAT, title="Quiet hours", spec="Quiet hours for the shop", repo=repo, new=False,
                           auto_ship=True, mock=True)  # fmt: skip
    session = runtime.build_foundry(request, speed=0)
    seen = await Watcher(session).watch()

    after = {p.relative_to(repo).as_posix(): p.read_bytes() for p in repo.rglob("*")
             if p.is_file() and not {".git", ".crucible_wt", ".crucible_duels"} & set(p.parts)}  # fmt: skip
    assert after == before
    assert git(repo, "rev-parse", "HEAD") == head and git(repo, "status", "--porcelain") == status
    assert git(repo, "branch", "--show-current") == "main" and (repo / ".git/config").read_bytes() == config
    done = session.result
    assert done.final_branch.startswith("crucible/") and done.all_tests_passed
    assert seen.of("launch_gate_ready")[0].payload["uncommitted_files"] == 2
    changed = git(repo, "diff", "--name-only", f"main...{done.final_branch}").splitlines()
    assert any(name.startswith("quiet_hours/") for name in changed) and "src/bakery/prices.py" not in changed
    summary = Path(done.pr_summary_path).read_text(encoding="utf-8")
    assert "git merge" in summary and done.final_branch in summary
    assert not any(repo in p.parents for p in [Path(done.pr_summary_path)])
    git(repo, "stash", "-u")
    git(repo, "merge", "-q", done.final_branch)  # and it does go in


async def test_resume_goes_on_where_it_was_cut_off(tmp_path):
    request = BuildRequest(entry_kind=PipelineEntryKind.BUILD, title="Porch Light", spec="# Porch Light", repo=tmp_path / "lamp",
                           auto_ship=True, mock=True)  # fmt: skip
    first = runtime.build_foundry(request, speed=0)
    seen = Watcher(first, stop_when=lambda e: e.event_type == "node_merged" and e.node_id != "foundation")
    task = asyncio.create_task(first.run(seen))
    await asyncio.wait_for(seen.stopped.wait(), LIMIT)
    task.cancel()  # the window is closed in the middle of everything
    await asyncio.gather(task, return_exceptions=True)
    joined = {e.node_id: e.payload["commit"] for e in seen.of("node_merged")}
    assert 2 <= len(joined) < 6

    second = runtime.resume_foundry("latest", picks=lambda: pytest.fail("a demo needs no models"), speed=0)
    rest = await Watcher(second).watch()
    assert not joined.keys() & {e.node_id for e in rest.of("node_merged")}  # nothing is done twice
    assert second.result.all_tests_passed and len(second.result.merged_nodes) == 6
    assert rest.of("build_started")[0].payload["resumed"]
    history = git(tmp_path / "lamp", "log", "--format=%H").splitlines()
    assert all(any(h.startswith(sha) for h in history) for sha in joined.values())
    assert_a_working_repo(tmp_path / "lamp")
    with pytest.raises(LookupError):
        runtime.resume_foundry("latest", picks=lambda: [], speed=0)


async def test_no_at_the_gate_leaves_nothing_behind(tmp_path):
    request = BuildRequest(entry_kind=PipelineEntryKind.BUILD, title="Porch Light", spec="# Porch Light", repo=tmp_path / "lamp", mock=True)
    session = runtime.build_foundry(request, speed=0)
    seen = await Watcher(session, GateDecision(approved=False)).watch()
    assert not seen.of("node_merged") and not (tmp_path / "lamp" / "src").exists()
    assert len(seen.of("run_completed")) == 1


async def test_rules_and_duels_from_the_gate_count(tmp_path):
    request = BuildRequest(entry_kind=PipelineEntryKind.BUILD, title="Porch Light", spec="# Porch Light", repo=tmp_path / "lamp", mock=True)
    session = runtime.build_foundry(request, speed=0)
    await Watcher(session, GateDecision(approved=True, duels=["switch"], constraints=["No accounts"])).watch()
    assert [d.node_id for d in session.result.duel_outcomes] == ["switch"]
    assert any("No accounts" in rule for rule in session.result.directives_honored)


async def test_one_model_with_copies_of_itself_can_build(tmp_path):
    from crucible.providers.registry import parse_picks

    request = BuildRequest(entry_kind=PipelineEntryKind.BUILD, title="Porch Light", spec="# Porch Light", repo=tmp_path / "lamp",
                           auto_ship=True, mock=True)  # fmt: skip
    session = runtime.build_foundry(request, picks=parse_picks("claude=opus"), speed=0)
    await Watcher(session).watch()
    assert session.result.all_tests_passed
    assert all(v.reviewer is not v.builder for v in session.result.gauntlet_verdicts)


# --- the commands ------------------------------------------------------------------------------------


def test_the_ship_command_runs_from_end_to_end(tmp_path):
    result = CliRunner().invoke(app, ["ship", "demo tool", "--mock", "--auto-ship", "--headless", "--out", str(tmp_path / "out")])
    assert result.exit_code == 0, result.output
    assert "tests pass" in result.output and "Start it with" in result.output
    assert (tmp_path / "out" / ".git").is_dir()


def test_ship_without_a_window_wants_a_yes_in_advance():
    result = CliRunner().invoke(app, ["ship", "demo tool", "--mock", "--headless"])
    assert result.exit_code == 2 and "--auto-ship" in result.output


def test_feat_outside_a_repository_says_so(tmp_path):
    result = CliRunner().invoke(app, ["feat", "Something new", "--repo", str(tmp_path), "--mock", "--headless"])
    assert result.exit_code == 1 and "git" in result.output.lower()
    assert list(tmp_path.iterdir()) == [] or not (tmp_path / ".git").exists()


def test_build_refuses_an_empty_plan(tmp_path):
    (tmp_path / "plan.md").write_text("  \n", encoding="utf-8")
    result = CliRunner().invoke(app, ["build", str(tmp_path / "plan.md"), "--mock", "--headless"])
    assert result.exit_code == 2 and "empty" in result.output


def test_a_plan_is_named_by_its_heading():
    assert runtime.title_of("# The **Lamp**\ntext") == "The Lamp"
    assert runtime.title_of("a program that sorts my photos by the weather of that day") == "a program that sorts my photos by the"
    assert runtime.title_of("") == "a new program"


def test_a_folder_that_is_taken_is_never_reused(tmp_path):
    (tmp_path / "lamp").mkdir()
    assert runtime.free_folder(tmp_path, "Lamp").name == "lamp"  # empty is fine
    (tmp_path / "lamp" / "x").write_text("mine")
    assert runtime.free_folder(tmp_path, "Lamp").name == "lamp-2"
