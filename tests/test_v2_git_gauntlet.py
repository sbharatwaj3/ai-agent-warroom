"""The second act's git and gauntlet, against real repositories and a real pytest. No model is called."""
# ruff: noqa: ASYNC221, ASYNC230, ASYNC240  (small local files and git commands)

import asyncio
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from crucible.contracts import (
    AgentId,
    ArenaEvent,
    RepoProfile,
    RoundKind,
    UserDirective,
    WorkshopError,
    WorkspaceTurnResult,
    WorktreeTask,
    files_marker,
    find_files,
    find_work,
    work_marker,
)
from crucible.foundry import gauntlet
from crucible.foundry.checks import clean_env, count_tests, relative_command, run_command
from crucible.foundry.gauntlet import GauntletEngine
from crucible.foundry.worktree_mgr import WorktreeManager
from crucible.prompts.attack import attack_prompt

PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]


@pytest.fixture(autouse=True)
def _only_our_git_settings(tmp_path_factory, monkeypatch):
    settings = tmp_path_factory.mktemp("git") / "config"
    settings.write_text("[core]\n\tautocrlf = false\n", "utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(settings))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, "utf-8", newline="\n")


CALC = {
    "calc.py": "def add(a, b):\n    return a + b\n",
    "tests/test_calc.py": "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    "conftest.py": "",
}


_ready: list[Path] = []  # copying a repository is faster than making one


@pytest.fixture(scope="session", autouse=True)
def _one_repository_to_copy(tmp_path_factory):
    _ready.append(make_repo(tmp_path_factory.mktemp("ready") / "r", CALC))


def make_repo(root: Path, files: dict[str, str] | None = None) -> Path:
    if files is None:
        return shutil.copytree(_ready[0], root)
    write(root, files)
    git(root, "init", "-q", "-b", "main")
    with (root / ".git" / "config").open("a") as config:
        config.write("[user]\n\tname = Test\n\temail = test@example.com\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "first")
    return root


def profile_for(root: Path, **changes) -> RepoProfile:
    fields = {"is_existing_repo": True, "test_command": PYTEST, "integration_branch": "crucible/feature"}
    return RepoProfile(root_path=str(root), **{**fields, **changes})


async def manager(root: Path, **changes) -> WorktreeManager:
    keeper = keep(root, **changes)
    await keeper.prepare()
    return keeper


def keep(root: Path, run_id: str = "run-1", base: str = "HEAD", **changes) -> WorktreeManager:
    profile = profile_for(root, **changes)
    return WorktreeManager(root, run_id=run_id, integration_branch=profile.integration_branch, base=base, profile=profile)


def new(root: Path, **changes) -> WorktreeManager:
    return keep(root, is_existing_repo=False, integration_branch="main", **changes)


# --- stand-ins ----------------------------------------------------------------------------


# Starting the real pytest takes over a second on Windows. This does for the tests that are not about its reports.
STAND_IN = '''
import importlib.util, pathlib, sys, time, traceback
from xml.sax.saxutils import quoteattr
sys.path.insert(0, ".")
report = next(a.partition("=")[2] for a in sys.argv if a.startswith("--junitxml="))
cases, code = [], 0
for file in [a for a in sys.argv[1:] if a.endswith(".py")] or sorted(pathlib.Path("tests").glob("test_*.py")):
    def case(name, inside="", start=time.perf_counter()):
        cases.append(f'<testcase file={quoteattr(str(file))} name="{name}" time="{time.perf_counter() - start}">{inside}</testcase>')
    try:
        spec = importlib.util.spec_from_file_location(pathlib.Path(file).stem, file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as e:
        case("x", '<error message="collection failure">E   SyntaxError</error>')
        code = 2
        continue
    for name, test in list(vars(module).items()):
        if not name.startswith("test"):
            continue
        start = time.perf_counter()
        try:
            test()
            case(name, start=start)
        except Exception as e:
            line = traceback.extract_tb(e.__traceback__)[-1].line
            print("E  ", line)
            case(name, f"<failure message={quoteattr(line)}></failure>", start)
            code = code or 1
pathlib.Path(report).write_text("<all>" + "".join(cases) + "</all>", "utf-8")
sys.exit(code)
'''


@pytest.fixture(scope="session")
def quick(tmp_path_factory) -> list[str]:
    script = tmp_path_factory.mktemp("runner") / "pytest.py"
    script.write_text(STAND_IN, "utf-8")
    return [sys.executable, str(script)]


class Folder:
    """Stands in for the keeper where git is not the point."""

    def __init__(self, root: Path):
        self.root = root

    async def snapshot(self, path):
        return {p.relative_to(path).as_posix(): p.read_bytes() for p in path.rglob("*") if p.is_file()}

    async def put_back(self, path, before, keep=()):
        now = await self.snapshot(path)
        wrong = [f for f in {*now, *before} if f not in keep and now.get(f) != before.get(f)]
        for file in wrong:
            if file in before:
                (path / file).write_bytes(before[file])
            else:
                (path / file).unlink()
        return sorted(wrong)

    async def name_of(self, path):
        return path.name

    async def changed(self, name):
        return ["calc.py"]


class Model:
    """A provider whose turns are functions: they write into `cwd` and say how it went."""

    def __init__(self, agent: AgentId, **turns):
        self.agent_id, self.turns, self.seen = agent, turns, []

    async def invoke_workspace(self, *, cwd, prompt, owned_globs, max_turns, timeout_seconds, on_event, effort="high",
                               commands=()):
        kind, node, _ = find_work(prompt)
        self.seen.append({"kind": kind, "cwd": Path(cwd), "prompt": prompt, "commands": commands, "globs": owned_globs})
        await on_event(ArenaEvent(timestamp_ms=0, event_type="node_tool_activity", agent=self.agent_id,
                                  payload={"kind": "edit", "target": "x", "ok": True}))
        answer = self.turns[kind](Path(cwd), find_files(prompt))
        fields = answer if isinstance(answer, dict) else {"summary": answer or ""}
        return WorkspaceTurnResult(**{"agent": self.agent_id, "ok": True, **fields})


class Events(list):
    def __call__(self, event_type, **fields):
        self.append(ArenaEvent(timestamp_ms=0, event_type=event_type, **fields))

    def of(self, kind):
        return [e for e in self if e.event_type == kind]


TASK = WorktreeTask(
    node_id="calc-core", title="Calculator", blurb="Adds two numbers.", instructions="Write add(a, b) in calc.py.",
    acceptance_checks=["add(-1, 1) is 0"], owned_globs=["calc.py"], assigned_builder=AgentId.CLAUDE,
)
RULE = UserDirective(id=1, text="Whole numbers only", injected_at_round=RoundKind.SYNTHESIS, timestamp_ms=0)
HIT = '''def test_adding_a_negative_number_works():
    """add(-1, 1) is 0. It answers something else."""
    from calc import add
    assert add(-1, 1) == 0
'''


def attack_with(text: str | None, summary: str = "", **others):
    def turn(cwd, files):
        if text is not None:
            write(cwd, {files[0]: text})
        write(cwd, others.get("also", {}))
        return summary
    return turn


def workbench(tmp_path: Path, calc: str = "def add(a, b):\n    return abs(a) + b\n") -> Path:
    path = tmp_path / "part"
    write(path, {**CALC, "calc.py": calc})
    return path


def engine(keeper, **changes) -> GauntletEngine:
    def build_prompt(task, directives):
        return f"{work_marker('build', task.node_id)}\n{files_marker(task.owned_globs)}\n{task.instructions}"
    return GauntletEngine(keeper, build_prompt, **changes)


async def review(path: Path, turn, events=None, **changes):
    model = Model(AgentId.GPT, attack=turn)
    profile = profile_for(path, **{k: v for k, v in changes.items() if k in ("test_command", "attack_glob")})
    options = {k: v for k, v in changes.items() if k in ("test_timeout",)}
    verdict, result = await engine(Folder(path), **options).attack(
        TASK, path, profile, model, attempt=changes.get("attempt", 1), directives=[RULE],
        emit=Events() if events is None else events)
    return verdict, result, model


# --- duels -----------------------------------------------------------------------------------


@pytest.fixture
def _timed_once(monkeypatch):
    monkeypatch.setattr(gauntlet, "TIMED_RUNS", 1)


def builds(calc: str, **more):
    return lambda cwd, files: write(cwd, {"calc.py": calc, **more})


@pytest.mark.usefixtures("_timed_once")
async def test_a_duel(tmp_path, quick):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root, test_command=quick)
    right = "def add(a, b):\n    return b + a\n"
    slow = "import time\n\n\ndef add(a, b):\n    time.sleep(0.15)\n    return a + b\n"
    wrong = "def add(a, b):\n    return abs(a) + b\n"
    good = HIT.replace("-1, 1) == 0", "2, 3) == 5")
    models = {
        AgentId.CLAUDE: Model(AgentId.CLAUDE, build=builds(wrong), duel_attack=attack_with(good)),
        AgentId.GEMINI: Model(AgentId.GEMINI, build=builds(slow), duel_attack=attack_with(HIT, also={"calc.py": "x"})),
        AgentId.GPT: Model(AgentId.GPT, build=builds(right, **{"stray.txt": "x"}), duel_attack=attack_with("def (")),
    }
    events, turns = Events(), []
    outcome = await engine(keeper, note=turns.append).duel(TASK, keeper.profile, models, directives=[RULE], emit=events)

    assert outcome.winner == AgentId.GPT and outcome.contestants == list(models) and not outcome.open_failures
    assert outcome.winning_branch == "crucible/run-1/duel-calc-core-3"
    winner = Path(outcome.winning_worktree)
    assert winner == root / ".crucible_wt/duel-calc-core-3"
    assert not (winner / "stray.txt").exists() and (winner / "calc.py").read_text("utf-8") == right
    assert sorted(p.name for p in (winner / "tests").glob("*gauntlet*")) == [
        "test_gauntlet_calc_core_d1.py", "test_gauntlet_calc_core_d2.py"]  # what it withstood stays
    assert git(root, "show", f"{outcome.winning_branch}:calc.py") == right.strip()

    cells = {(c.attacker, c.defender): c for c in outcome.matrix}
    assert len(cells) == 9 and [k for k, c in cells.items() if not c.passed] == [(AgentId.GEMINI, AgentId.CLAUDE)]
    assert "add(-1, 1) == 0" in cells[AgentId.GEMINI, AgentId.CLAUDE].failure_excerpt
    assert cells[AgentId.GPT, AgentId.CLAUDE].tests_run == 0  # its file does not even load
    assert outcome.pass_rates["claude"] < outcome.pass_rates["gemini"] == outcome.pass_rates["gpt"] == 1
    assert outcome.median_latency_ms["gpt"] < outcome.median_latency_ms["gemini"]
    assert "GPT" in outcome.decided_by and "faster" in outcome.decided_by

    archive = root / ".crucible_duels/calc-core"
    assert outcome.archive_dir == str(archive) and sorted(p.name for p in archive.iterdir()) == ["claude.patch", "gemini.patch"]
    assert "abs(a)" in (archive / "claude.patch").read_text("utf-8")
    assert "gauntlet" not in (archive / "claude.patch").read_text("utf-8")
    assert [p.name for p in (root / ".crucible_wt").iterdir() if p.name.startswith("duel")] == [winner.name]
    assert git(root, "status", "--porcelain") == ""

    for agent, model in models.items():
        build, attack = model.seen
        assert build["cwd"].name == f"duel-calc-core-{list(models).index(agent) + 1}" and attack["cwd"] != build["cwd"]
        assert not re.search(r"claude|gemini|gpt", attack["prompt"], re.I)
    assert len(turns) == 6
    assert events[0].event_type == "duel_started" and events[0].payload == {"contestants": ["claude", "gemini", "gpt"]}
    assert len(events.of("duel_cell_result")) == 9 and events[-1].event_type == "duel_winner"
    assert events[-1].agent == AgentId.GPT and events[-1].payload.keys() == {
        "winner", "pass_rates", "latency_ms", "decided_by", "archive_dir"}
    assert all(e.node_id == "calc-core" for e in events)


@pytest.mark.usefixtures("_timed_once")
async def test_a_duel_with_one_left_standing(tmp_path, quick):
    keeper = await manager(make_repo(tmp_path / "r"), test_command=quick)
    models = {
        AgentId.CLAUDE: Model(AgentId.CLAUDE, build=lambda cwd, files: {"ok": False, "rate_limited": True}),
        AgentId.GPT: Model(AgentId.GPT, build=builds("def add(a, b):\n    return abs(a) + b\n"), duel_attack=attack_with(HIT)),
    }
    outcome = await engine(keeper).duel(TASK, keeper.profile, models, directives=[], emit=Events())
    assert outcome.winner == AgentId.GPT and "Only" in outcome.decided_by
    assert [p.reproducer_file for p in outcome.open_failures] == ["tests/test_gauntlet_calc_core_d2.py"]
    assert outcome.pass_rates == {"claude": 0.0, "gpt": 0.0}

    models = {AgentId.CLAUDE: models[AgentId.CLAUDE], AgentId.GPT: Model(AgentId.GPT, build=builds("def add(:\n"))}
    with pytest.raises(WorkshopError, match="Claude.*GPT"):
        await engine(keeper).duel(TASK, keeper.profile, models, directives=[], emit=Events())


# --- the gauntlet ----------------------------------------------------------------------------


async def test_a_failing_test_is_proof(tmp_path):
    path, events = workbench(tmp_path), Events()
    verdict, result, model = await review(path, attack_with(HIT, "Negative numbers are added wrongly."), events)
    file = "tests/test_gauntlet_calc_core_1.py"
    assert result.ok and not verdict.passed and verdict.reviewed and verdict.attack_files == [file]
    (proof,) = verdict.proven_failures
    assert proof.reproducer_file == file and proof.exit_code == 1 and proof.tests_failed == 1
    assert proof.test_command == [*PYTEST, file]
    assert "adding a negative number works" in proof.root_cause_summary and "assert 2 == 0" in proof.root_cause_summary
    assert "assert 2 == 0" in proof.stdout_tail and str(path) not in proof.stdout_tail
    assert (path / file).read_text("utf-8") == HIT  # it goes back to the builder with it
    assert (verdict.builder, verdict.reviewer, verdict.attempt) == (AgentId.CLAUDE, AgentId.GPT, 1)

    assert [e.payload["phase"] for e in events.of("gauntlet_attack")] == ["writing", "running"]
    (told,) = events.of("gauntlet_verdict")
    assert told.payload["proven"][0].keys() == {"title", "file", "excerpt"}
    assert told.payload.keys() == {"passed", "attempt", "tests_run", "tests_failed", "reviewed", "summary", "proven", "unproven"}
    assert told.payload["tests_failed"] == 1 and events.of("node_tool_activity")
    assert all(e.node_id == "calc-core" and e.agent == AgentId.GPT for e in events)

    (seen,) = model.seen
    assert seen["globs"] == [file] and seen["cwd"] == path and list(seen["commands"]) == [PYTEST]


async def test_grumbling_is_not_proof(tmp_path, quick):
    verdict, *_ = await review(workbench(tmp_path), attack_with(None, "The code is ugly and surely wrong."), test_command=quick)
    assert verdict.passed and verdict.proven_failures == [] and verdict.attack_files == []
    assert verdict.ignored_unproven_notes == ["The code is ugly and surely wrong."] and verdict.tests_run == 1


async def test_what_the_reviewer_could_not_show_is_written_down(tmp_path, quick):
    good = HIT.replace("-1, 1) == 0", "1, 1) == 2")
    said = "NOTHING FOUND\nUNPROVEN: Very large numbers may be slow.\n- UNPROVEN: Names are odd."
    verdict, *_ = await review(workbench(tmp_path), attack_with(good, said), test_command=quick)
    assert verdict.passed and verdict.attack_files == ["tests/test_gauntlet_calc_core_1.py"] and verdict.tests_run == 2
    assert verdict.ignored_unproven_notes == ["Very large numbers may be slow.", "Names are odd."]
    verdict, *_ = await review(workbench(tmp_path / "b"), attack_with(good, "NOTHING FOUND"), test_command=quick)
    assert verdict.ignored_unproven_notes == []


FLAKY = '''from pathlib import Path
def test_x():
    mark = Path(__file__).parent.parent.parent / "seen"
    first = not mark.exists()
    mark.write_text("x")
    assert not first
'''
BROKEN = {
    "syntax": "def test_x(:\n",
    "needs_a_package": "import not_installed_anywhere\ndef test_x(): assert False\n",
    "imports_too_early": "from calc import not_promised\ndef test_x(): assert False\n",
    "typo": "def test_x():\n    assert ad(1, 1) == 3\n",
    "needs_a_package_inside": "def test_x():\n    import not_installed_anywhere\n",
    "fixture_fails": "import pytest\n@pytest.fixture\ndef broken(): raise ValueError\ndef test_x(broken): pass\n",
    "no_such_fixture": "def test_x(no_such_fixture): pass\n",
    "expected_failure": "import pytest\n@pytest.mark.xfail(strict=True)\ndef test_x(): pass\n",
    "empty": "x = 1\n",
    "one_good_one_typo": HIT + "\n\ndef test_y():\n    assert nonsense\n",
}


async def test_what_is_wrong_with_the_attack_is_not_wrong_with_the_part(tmp_path):
    """The real pytest's report on all of them at once, read as if each had been alone."""
    path = workbench(tmp_path)
    good = {"finds_it": HIT, "missing_name": "def test_x():\n    from calc import promised\n"}
    write(path, {f"tests/test_{name}.py": text for name, text in {**BROKEN, **good}.items()})
    report = tmp_path / "report.xml"
    ran = await run_command([*PYTEST, "--continue-on-collection-errors", "--tb=short", "-o", "junit_family=xunit1",
                             f"--junitxml={report}"], path, 60)
    shots = {name: gauntlet._from_report(ran, gauntlet._read_report(report), {f"test_{name}.py"}, path)
             for name in [*BROKEN, *good]}
    assert ran.exit_code == 1 and [n for n, s in shots.items() if not s.broken] == list(good)
    assert all(len(shots[n].failures) == 1 for n in good)


@pytest.mark.parametrize("text", [BROKEN["syntax"], FLAKY, "import os\nos._exit(1)\n",
                                  "import time\ndef test_x(): time.sleep(60)\n"], ids=["syntax", "flaky", "exits", "hangs"])
async def test_a_broken_attack_never_counts_and_does_not_stay(tmp_path, quick, text):
    path = workbench(tmp_path)
    verdict, result, _ = await review(path, attack_with(text, "It is broken!"), test_timeout=1.5, test_command=quick)
    assert result.ok and verdict.passed and verdict.proven_failures == [] and verdict.attack_files == []
    assert verdict.ignored_unproven_notes and not list((path / "tests").glob("test_gauntlet*"))


async def test_a_reviewer_that_edits_the_code_has_its_edits_put_back(tmp_path, quick):
    path, events = workbench(tmp_path, CALC["calc.py"]), Events()
    also = {"calc.py": "def add(a, b):\n    return 99\n", "tests/helper.py": "x = 1\n"}
    verdict, *_ = await review(path, attack_with(HIT, "", also=also), events, test_command=quick)
    assert (path / "calc.py").read_text("utf-8") == CALC["calc.py"] and not (path / "tests/helper.py").exists()
    assert verdict.passed and any("calc.py" in note for note in verdict.ignored_unproven_notes)
    (told,) = events.of("scope_violation")
    assert told.payload == {"files": ["calc.py", "tests/helper.py"]} and told.agent == AgentId.GPT
    assert verdict.scope_violation_files == []  # that field is about the builder


async def test_a_reviewer_that_ran_out_says_nothing_about_the_part(tmp_path):
    path, events = workbench(tmp_path), Events()

    def turn(cwd, files):
        write(cwd, {files[0]: HIT, "calc.py": "half"})
        return {"ok": False, "rate_limited": True}

    verdict, result, _ = await review(path, turn, events)
    assert result.rate_limited and not verdict.reviewed and not verdict.proven_failures
    assert sorted(p.name for p in path.rglob("*.py")) == ["calc.py", "conftest.py", "test_calc.py"]
    assert "abs" in (path / "calc.py").read_text("utf-8") and not events.of("gauntlet_verdict")


async def test_a_cancelled_review_cleans_up(tmp_path):
    path = workbench(tmp_path)

    def turn(cwd, files):
        write(cwd, {files[0]: HIT, "calc.py": "half"})
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await review(path, turn)
    assert "abs" in (path / "calc.py").read_text("utf-8") and len(list(path.rglob("*.py"))) == 3


async def test_the_projects_own_tests_count_too(tmp_path, quick):
    path = workbench(tmp_path, "def add(a, b):\n    return 0\n")
    good = "def test_x():\n    from calc import add\n    assert add(0, 0) == 0\n"
    verdict, *_ = await review(path, attack_with(good), test_command=quick)
    assert not verdict.passed and [p.reproducer_file for p in verdict.proven_failures] == [""]
    assert "add" in verdict.proven_failures[0].root_cause_summary


async def test_an_attack_that_only_upsets_other_tests_is_thrown_out(tmp_path, quick):
    path = workbench(tmp_path, CALC["calc.py"])
    write(path, {"tests/test_z.py": "def test_z():\n    import calc\n    assert calc.add(1, 1) == 2\n"})
    spoils = "def test_x():\n    import calc\n    calc.add = lambda a, b: 7\n"
    verdict, *_ = await review(path, attack_with(spoils), attack_glob="tests/test_a_*.py", test_command=quick)
    assert verdict.passed and verdict.attack_files == [] and "other tests" in verdict.ignored_unproven_notes[0]


async def test_later_attacks_know_the_earlier_ones_and_never_overwrite(tmp_path, quick):
    path = workbench(tmp_path, CALC["calc.py"])
    write(path, {"tests/test_gauntlet_calc_core_1.py": HIT, "tests/test_gauntlet_calc_core_2.py": "# the user's\n",
                 "tests/test_gauntlet_calc_1.py": "# another part's\n"})
    verdict, _, model = await review(path, attack_with(HIT), attempt=2, test_command=quick)
    assert (path / "tests/test_gauntlet_calc_core_2.py").read_text("utf-8") == "# the user's\n"
    assert find_files(model.seen[0]["prompt"]) == ["tests/test_gauntlet_calc_core_2b.py"]
    assert "> - tests/test_gauntlet_calc_core_1.py" in model.seen[0]["prompt"]
    assert verdict.passed and verdict.attack_files == [f"tests/test_gauntlet_calc_core_{n}.py" for n in ("1", "2", "2b")]


async def test_nobody_reviews_their_own_part(tmp_path):
    path = workbench(tmp_path)
    with pytest.raises(WorkshopError, match="own"):
        await engine(Folder(path)).attack(TASK, path, profile_for(path), Model(AgentId.CLAUDE), attempt=1, directives=[],
                                          emit=Events())


async def test_own_tests(tmp_path):
    bad, none = workbench(tmp_path / "b", "def add(:\n"), tmp_path / "c"
    none.mkdir()
    checker = engine(Folder(tmp_path))
    passed, failure = await checker.own_tests(bad, profile_for(bad))
    assert passed == 0 and failure.exit_code == 2 and failure.reproducer_file == "" and failure.tests_failed == 1
    assert "SyntaxError" in failure.root_cause_summary
    assert await checker.own_tests(none, profile_for(none)) == (0, None)  # a project without tests has no broken ones


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
async def test_a_node_project_is_judged_the_same_way(tmp_path):
    path = tmp_path / "part"
    write(path, {"package.json": '{"type": "module"}', "calc.js": "export const add = (a, b) => Math.abs(a) + b;\n",
                 "tests/calc.test.js": "import test from 'node:test';\ntest('fine', () => {});\n"})
    node = {"test_command": ["node", "--test"], "attack_glob": "tests/gauntlet_*.test.js"}
    head = "import test from 'node:test';\nimport assert from 'node:assert';\n"
    body = "test('adds negatives', async () => {{ const c = await import('../calc.js'); assert.equal({}(-1, 1), 0); }});\n"
    for wrong in (head + "test('x', () => {", "import 'nowhere-to-be-found';\n", head + body.format("add")):
        verdict, *_ = await review(path, attack_with(wrong), **node)
        assert verdict.passed and verdict.attack_files == []
    verdict, *_ = await review(path, attack_with(head + body.format("c.add")), **node)
    (proof,) = verdict.proven_failures
    assert proof.reproducer_file == "tests/gauntlet_calc_core_1.test.js" and "adds negatives" in proof.root_cause_summary


def test_the_attack_prompt():
    file = "tests/test_gauntlet_calc_core_1.py"
    for duel in (False, True):
        text = attack_prompt(TASK, file=file, command=[".venv/Scripts/python.exe", "-m", "pytest", file], attempt=2,
                             directives=[RULE], built=["calc.py"], duel=duel)
        assert text.splitlines()[:2] == [work_marker("duel_attack" if duel else "attack", "calc-core", 2),
                                         files_marker([file])]
        assert find_work(text) == ("duel_attack" if duel else "attack", "calc-core", 2) and find_files(text) == [file]
        for words in ("> Write add(a, b) in calc.py.", "> - add(-1, 1) is 0", "> - Whole numbers only", "> - calc.py",
                      f"python.exe -m pytest {file}"):
            assert words in text
        assert not re.search(r"claude|gemini|gpt|codex|\bagy\b", text, re.I)
        assert "{" not in text


# --- git: the user's repository stays as it is -----------------------------------------------


def everything(root: Path) -> dict:
    """All of the user's checkout and all of git's files that are the user's business."""
    ours = (".crucible_wt", ".crucible_duels")
    files = {
        p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in root.rglob("*") if p.is_file() and p.relative_to(root).parts[0] not in (*ours, ".git")
    }
    gitdir = root / ".git"
    for name in ("index", "HEAD", "config", "refs/heads/main", "refs/stash", "logs/HEAD", "logs/refs/stash"):
        files[f"git:{name}"] = (gitdir / name).read_bytes()
    files["hooks"] = sorted(p.name for p in (gitdir / "hooks").iterdir())
    files["status"] = git(root, "status", "--porcelain=v2", "--branch", "-uall")
    files["stash"] = git(root, "stash", "list")
    return files


async def test_a_dirty_checkout_is_left_exactly_as_it_was(tmp_path):
    root = make_repo(tmp_path / "my repo", {**CALC, "notes.txt": "one\n", "gone.txt": "x\n", "win.txt": "a\n"})
    with (root / ".git" / "config").open("a") as config:
        config.write("""[core]\n\tautocrlf = true\n[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = no-such-gpg
[merge]\n\tautoStash = true\n[branch]\n\tautoSetupMerge = always
[hook "nosy"]\n\tcommand = touch config-hook-ran\n\tevent = pre-commit\n\tevent = post-checkout
\tevent = post-merge\n\tevent = reference-transaction\n""")
    write(root, {"notes.txt": "stashed\n"})
    git(root, "-c", "hook.nosy.enabled=false", "stash")
    write(root, {"notes.txt": "staged\n", "new.txt": "staged and new\n"})
    git(root, "add", "notes.txt", "new.txt")
    write(root, {"notes.txt": "staged, then changed\n", "calc.py": "broken(\n", "untracked.txt": "mine\n"})
    (root / "gone.txt").unlink()
    for hook in ("pre-commit", "commit-msg", "post-checkout", "post-merge", "reference-transaction"):
        write(root, {f".git/hooks/{hook}": "#!/bin/sh\ntouch hook-ran\nexit 1\n"})
        (root / ".git/hooks" / hook).chmod(0o755)
    before = everything(root)

    keeper = await manager(root)
    path = await keeper.open("part")
    assert (path / "calc.py").read_text("utf-8") == CALC["calc.py"]  # from the last commit, not from the checkout
    write(path, {"part.py": "x = 1\n", "junk.txt": "x"})
    await keeper.restore("part", ["junk.txt"])
    await keeper.commit("part", "Add the part")
    await keeper.refresh("part")
    await keeper.merge("part", "Join the part")
    await keeper.undo_merge()
    await keeper.merge("part", "Join the part")
    await keeper.open("part", fresh=True)
    await keeper.close("part")
    await keeper.close("integration")

    assert everything(root) == before
    assert not list(tmp_path.rglob("*hook-ran"))
    assert git(root, "show", "crucible/feature:part.py") == "x = 1"
    assert git(root, "worktree", "list").count("\n") == 0


async def test_what_we_ignore_is_written_once_and_after_what_was_there(tmp_path):
    root = make_repo(tmp_path / "r")
    exclude = root / ".git" / "info" / "exclude"
    exclude.write_bytes(b"mine/\r\n*.log")
    await manager(root)
    await manager(root)
    text = exclude.read_bytes()
    assert text.startswith(b"mine/\r\n*.log\n")
    lines = text.decode().split()
    for line in (".crucible_wt/", ".crucible_duels/", ".venv/", "node_modules/", "__pycache__/", ".pytest_cache/",
                 "pytest-cache-files-*/"):
        assert lines.count(line) == 1
    assert git(root, "status", "--porcelain") == ""


async def test_a_repository_that_is_itself_a_worktree_works(tmp_path):
    main = make_repo(tmp_path / "main")
    git(main, "worktree", "add", "-q", "-b", "side", str(tmp_path / "side"))
    keeper = await manager(tmp_path / "side")
    await keeper.open("part")
    assert git(tmp_path / "side", "status", "--porcelain") == ""


@pytest.mark.parametrize(("make", "says"), [
    (lambda p: p.mkdir(), "not a git repository"),
    (lambda p: subprocess.run(["git", "init", "-q", str(p)], check=True), "no commits"),
    (lambda p: make_repo(p) and git(p, "branch", "crucible/feature"), "already exists"),
    (lambda p: make_repo(p) and git(p, "switch", "-qc", "crucible/feature"), "already exists"),
    (lambda p: make_repo(p) and write(p, {".crucible_wt": "a file"}), "crucible_wt"),
])
async def test_what_cannot_be_built_on_is_said_in_one_sentence(tmp_path, make, says):
    make(tmp_path / "r")
    with pytest.raises(WorkshopError, match=says):
        await manager(tmp_path / "r")


async def test_a_new_repository(tmp_path):
    root = tmp_path / "deep" / "new"
    keeper = new(root)
    await keeper.prepare()
    assert keeper.integration == keeper.root == root
    assert git(root, "branch", "--show-current") == "main" and await keeper.log() == []
    assert git(root, "log", "-1", "--format=%an <%ae>") == "CRUCIBLE <crucible@localhost>"
    write(root, {"pyproject.toml": "[project]\n"})
    assert await keeper.changed("integration") == ["pyproject.toml"]
    sha = await keeper.commit("integration", "Set up the project")
    assert await keeper.log() == [f"{sha} Set up the project"]
    assert git(root, "status", "--porcelain") == ""

    again = new(root)  # a build that was interrupted goes on
    await again.prepare()
    assert await again.log() == [f"{sha} Set up the project"]


async def test_a_new_repository_never_takes_over_a_folder_in_use(tmp_path):
    write(tmp_path / "used", {"thesis.txt": "years of work"})
    with pytest.raises(WorkshopError, match="not empty"):
        await new(tmp_path / "used").prepare()
    assert [p.name for p in (tmp_path / "used").iterdir()] == ["thesis.txt"]
    other = make_repo(tmp_path / "other")
    with pytest.raises(WorkshopError, match="another"):
        await new(other).prepare()


# --- git: parts ------------------------------------------------------------------------------


async def test_changes_are_what_git_sees_whatever_state_they_are_in(tmp_path):
    root = make_repo(tmp_path / "r", {**CALC, "old.txt": "old\n", "ä b.txt": "x\n", ".gitignore": "*.log\n"})
    keeper = await manager(root)
    path = await keeper.open("part")
    assert path == root / ".crucible_wt" / "part" and keeper.branch("part") == "crucible/run-1/part"
    assert await keeper.open("part") == path and await keeper.changed("part") == []
    write(path, {"src/new.py": "1\n", "ä b.txt": "y\n", "noise.log": "x", "back.txt": "x"})
    first = await keeper.commit("part", "One")
    (path / "old.txt").unlink()
    (path / "back.txt").unlink()
    write(path, {"tests/test_new.py": "2\n"})
    git(path, "add", "tests/test_new.py")
    assert sorted(await keeper.changed("part")) == ["old.txt", "src/new.py", "tests/test_new.py", "ä b.txt"]
    text = await keeper.diff("part")
    assert "+++ b/src/new.py" in text and "--- a/old.txt" in text
    assert len(await keeper.diff("part", limit=50)) < 200
    second = await keeper.commit("part", "Two")
    assert first and second and first != second and await keeper.commit("part", "Three") is None
    assert await keeper.changed("integration") == []


async def test_out_of_scope_files_are_named_and_put_back(tmp_path):
    root = make_repo(tmp_path / "r", {**CALC, "src/keep.py": "keep\n", "dir/a.py": "a\n"})
    keeper = await manager(root)
    path = await keeper.open("part")
    write(path, {"src/part/x.py": "mine\n", "src/keep.py": "changed\n", "extra/deep/y.py": "y\n"})
    (path / "calc.py").unlink()
    (path / "dir" / "a.py").unlink()
    (path / "dir").rmdir()
    write(path, {"dir": "a file now\n"})
    await keeper.commit("part", "Already committed")
    outside = keeper.outside(await keeper.changed("part"), ["src/part/**"])
    assert sorted(outside) == ["calc.py", "dir", "dir/a.py", "extra/deep/y.py", "src/keep.py"]
    await keeper.restore("part", outside)
    assert await keeper.changed("part") == ["src/part/x.py"]
    assert (path / "calc.py").read_text("utf-8") == CALC["calc.py"] and not (path / "extra").exists()
    await keeper.commit("part", "Without them")
    await keeper.merge("part", "Join")
    assert git(root, "diff", "--name-only", "main", "crucible/feature") == "src/part/x.py"


@pytest.mark.parametrize(("file", "glob", "inside"), [
    ("src/a.py", "src/a.py", True),
    ("src/a.py", "src/*.py", True),
    ("src/x/a.py", "src/*.py", False),
    ("src/x/a.py", "src/**/*.py", True),
    ("src/a.py", "src/**/*.py", True),
    ("src/x/y/a.py", "src/**", True),
    ("src", "src/**", False),
    ("srcs/a.py", "src/**", False),
    ("src/a.py", "src/", True),
    ("src/a.py", "./src/a.py", True),
    ("app/[id]/page.tsx", "app/[id]/page.tsx", True),
    ("app/[id]/page.tsx", "app/[id]/**", True),
    ("test_b.py", "test_[ab].py", True),
    ("Src/a.py", "src/*.py", False),
    ("../a.py", "**", False),
    ("/etc/passwd", "**", False),
    ("C:/x.py", "**", False),
    ("a/.git/config", "**", False),
    (".GIT/hooks/x", "**", False),
    ("a/../b.py", "**", False),
    ("a/nul.txt", "**", False),
    ("a.py:stream", "**", False),
    ("a/b .py ", "**", False),
    ("a/\x07.py", "**", False),
])
def test_what_a_glob_covers(tmp_path, file, glob, inside):
    assert keep(tmp_path).outside([file], [glob]) == ([] if inside else [file])


ODD_NAMES = ["", "..", "../x", "a/b", "a\\b", "/x", "C:x", "nul", "-x", "A B", "x" * 101, ".git"]
ESCAPES = ["../calc.py", "/x", "C:/x", "a/../../calc.py", ".git", "x/.git/y", "..\\calc.py", ""]


async def test_odd_names_and_paths_out_of_the_worktree_are_refused(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    for name in ODD_NAMES:
        for action in (keeper.open, keeper.close, keeper.changed):
            with pytest.raises(WorkshopError, match="cannot be the name"):
                await action(name)
    await keeper.open("part")
    for file in ESCAPES:
        with pytest.raises(WorkshopError, match="not a file of this project"):
            await keeper.restore("part", ["calc.py", file])


def link(at: Path, to: Path) -> None:
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to, target_is_directory=True)


async def test_what_lies_behind_a_link_is_never_committed_or_deleted(tmp_path):
    root = make_repo(tmp_path / "r", {**CALC, "src/a.py": "a\n"})
    private = tmp_path / "private"
    write(private, {"diary.txt": "secret\n", "a.py": "the user's own\n"})
    keeper = await manager(root)
    path = await keeper.open("part")
    link(path / "peek", private)
    (path / "src" / "a.py").unlink()
    (path / "src").rmdir()
    link(path / "src", private)
    write(path, {"ok.py": "1\n"})
    changed = await keeper.changed("part")
    assert "peek" in changed and not any("diary" in f for f in changed)
    await keeper.commit("part", "Try")
    assert "diary" not in git(root, "ls-tree", "-r", "--name-only", "crucible/run-1/part")
    await keeper.restore("part", changed)
    assert (path / "src/a.py").read_text("utf-8") == "a\n" and not os.path.lexists(path / "peek")
    link(path / "again", private)
    await keeper.close("part")
    assert not path.exists()
    assert {p.name: p.read_text("utf-8") for p in private.iterdir()} == {
        "diary.txt": "secret\n", "a.py": "the user's own\n"}


async def test_a_folder_that_is_not_ours_is_never_touched(tmp_path):
    root = make_repo(tmp_path / "r")
    write(root / ".crucible_wt", {"part/mine.txt": "keep", "integration/mine.txt": "keep"})
    keeper = await manager(root)
    path = await keeper.open("part")
    assert path.name == "part-2" and keeper.integration.name == "integration-2"
    assert await keeper.open("part", fresh=True) != root / ".crucible_wt" / "part"
    await keeper.close("part")
    await keeper.close("never-opened")
    assert (root / ".crucible_wt/part/mine.txt").read_text() == "keep"

    second = await manager(root, run_id="run-2", integration_branch="crucible/other")  # another build's leftovers
    assert (await second.open("part")).parent == root / ".crucible_wt"
    assert keeper.integration.is_dir() and second.integration != keeper.integration


async def test_worktrees_never_go_through_a_link(tmp_path):
    root = make_repo(tmp_path / "r")
    (tmp_path / "elsewhere").mkdir()
    link(root / ".crucible_wt", tmp_path / "elsewhere")
    with pytest.raises(WorkshopError, match="link"):
        await manager(root)
    assert not list((tmp_path / "elsewhere").iterdir())


async def test_a_lost_git_file_does_not_lead_to_the_users_repository(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    path = await keeper.open("part")
    (path / ".git").unlink()  # plain git would now find the repository around it
    write(path, {"x.py": "1\n"})
    index = (root / ".git/index").read_bytes()
    assert await keeper.changed("part") == ["x.py"]
    await keeper.commit("part", "Still ours")
    assert (root / ".git/index").read_bytes() == index and git(root, "log", "--format=%s") == "first"


async def test_starting_over_and_coming_back(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    path = await keeper.open("part")
    write(path, {"a.py": "1\n"})
    await keeper.commit("part", "A")
    write(path, {"b.py": "2\n"})

    again = await manager(root)
    assert await again.open("part") == path and sorted(await again.changed("part")) == ["a.py", "b.py"]
    assert await again.open("part", fresh=True) == path and await again.changed("part") == []

    write(path, {"a.py": "1\n"})
    await again.commit("part", "A")
    await again.close("part")  # not joined yet, so its work must not be lost with the folder
    assert not path.exists() and await again.changed("part") == ["a.py"]
    await again.open("part")
    assert (path / "a.py").exists()
    await again.merge("part", "Join")
    await again.close("part")
    assert "part" not in git(root, "branch", "--list", "crucible/run-1/*")


async def test_a_file_in_use_delays_removal_only(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    path = await keeper.open("part")
    write(path, {"ro.txt": "x"})
    (path / "ro.txt").chmod(0o444)
    held = open(path / "calc.py")  # Windows refuses to delete it while it is open
    asyncio.get_running_loop().call_later(0.4, held.close)
    await keeper.close("part")
    assert not path.exists()


@pytest.mark.skipif(os.name != "nt", reason="only Windows has them")
async def test_windows_oddities(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    path = await keeper.open("part")
    with open("\\\\?\\" + str(path / "nul"), "w") as f:  # what `> nul` in a Unix shell leaves behind
        f.write("x")
    deep = "\\\\?\\" + str(path / ("d" * 100) / ("e" * 100) / ("f" * 60))
    os.makedirs(deep)
    with open(deep + "\\x.py", "w") as f:
        f.write("x")
    changed = await keeper.changed("part")
    assert len(changed) == 1 and changed[0].endswith("x.py")
    await keeper.commit("part", "Deep")
    await keeper.close("part")
    assert not path.exists()


# --- git: joining ----------------------------------------------------------------------------


async def test_joining_and_taking_it_back(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    one, two = await asyncio.gather(keeper.open("one"), keeper.open("two"))
    write(one, {"one.py": "1\n2\n"})
    write(two, {"two.py": "1\n", "calc.py": "def add(a, b):\n    return b + a\n"})
    sha, more, less = await keeper.merge("one", "Join one")  # what was not committed yet comes along
    assert (more, less) == (2, 0) and (keeper.integration / "one.py").exists()
    assert await keeper.refresh("two") and (two / "one.py").exists()
    assert sorted(await keeper.changed("two")) == ["calc.py", "two.py"]  # the other part's work is not its own
    sha2, *_ = await keeper.merge("two", "Join two")
    assert await keeper.log() == [f"{sha} Join one", f"{sha2} Join two"]
    await keeper.undo_merge()
    assert await keeper.log() == [f"{sha} Join one"]
    assert not (keeper.integration / "two.py").exists() and sorted(await keeper.changed("two")) == ["calc.py", "two.py"]
    with pytest.raises(WorkshopError):
        await keeper.undo_merge()  # only the last one
    await keeper.merge("two", "Join two")
    assert git(root, "log", "--format=%s", "main") == "first"


async def test_a_conflict_or_nothing_to_join_changes_nothing(tmp_path):
    keeper = await manager(make_repo(tmp_path / "r"))
    for name in ("one", "two"):
        write(await keeper.open(name), {"calc.py": f"{name}\n"})
    two = await keeper.open("two")
    sha, *_ = await keeper.merge("one", "Join one")
    assert not await keeper.refresh("two") and await keeper.changed("two") == ["calc.py"]
    with pytest.raises(WorkshopError, match="calc.py"):
        await keeper.merge("two", "Join two")
    assert (two / "calc.py").read_text("utf-8") == "two\n"
    assert await keeper.log() == [f"{sha} Join one"] and await keeper.changed("integration") == []
    assert (keeper.integration / "calc.py").read_text("utf-8") == "one\n"

    await keeper.open("two", fresh=True)
    assert await keeper.merge("two", "Join two") == (sha, 0, 0)
    with pytest.raises(WorkshopError):
        await keeper.undo_merge()  # it would take back the wrong one
    assert await keeper.log() == [f"{sha} Join one"]


async def test_a_build_that_died_inside_a_merge_can_go_on(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    write(await keeper.open("part"), {"a.py": "1\n", "b.py": "2\n", "calc.py": "new\n"})
    await keeper.commit("part", "Part")
    where, gitdir = keeper.integration, root / ".git/worktrees/integration"
    # The state a killed `git merge` leaves: some files written, the index locked, the branch not moved.
    keeper._mark(gitdir, git(root, "rev-parse", "crucible/feature"), git(root, "rev-parse", "crucible/run-1/part"))
    write(where, {"a.py": "1\n", "calc.py": "ne", "own.db": "a test left this"})
    write(gitdir, {"index.lock": ""})

    again = await manager(root)
    assert await again.changed("integration") == ["own.db"]
    await again.merge("part", "Join")
    assert (where / "calc.py").read_text("utf-8") == "new\n"


async def test_a_cancelled_merge_leaves_nothing_behind(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    write(await keeper.open("part"), {"a.py": "1\n"})
    before = git(root, "rev-parse", "crucible/feature")
    for delay in (0.0, 0.6):
        task = asyncio.create_task(keeper.merge("part", "Join"))
        await asyncio.sleep(delay)
        if task.done():
            break
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert git(root, "rev-parse", "crucible/feature") == before
        assert await keeper.changed("integration") == [] and await keeper.changed("part") == ["a.py"]


# --- git: setting up -------------------------------------------------------------------------


async def test_setting_up_happens_once_is_nobodys_change_and_is_tried_again_after_a_failure(tmp_path):
    root = make_repo(tmp_path / "r", {**CALC, "locked.txt": "1\n"})
    code = ("from pathlib import Path; p = Path('setup.lock'); "
            "p.write_text(p.read_text() + 'x' if p.exists() else 'x'); Path('locked.txt').write_text('2')")
    keeper = await manager(root, setup_command=[sys.executable, "-c", code])
    path = await keeper.open("part")
    await keeper.open("part")
    assert (path / "setup.lock").read_text() == "x" and (keeper.integration / "setup.lock").exists()
    assert await keeper.changed("part") == [] and await keeper.commit("part", "Nothing") is None
    write(path, {"setup.lock": "changed by the builder"})
    assert await keeper.changed("part") == ["setup.lock"]

    keeper.profile.setup_command = [sys.executable, "-c", "import sys; sys.exit('no network')"]
    with pytest.raises(WorkshopError, match="no network"):
        await keeper.open("other")
    keeper.profile.setup_command = [sys.executable, "-c", ""]
    assert (await keeper.open("other")).is_dir()


# --- running things --------------------------------------------------------------------------


@pytest.mark.parametrize(("output", "counts"), [
    ("..F\n=== short test summary info ===\nFAILED a.py::t\n1 failed, 2 passed in 0.12s", (2, 1)),
    ("\x1b[32m=== \x1b[1m12 passed\x1b[0m, 1 skipped, 2 xfailed in 62.10s (0:01:02) ===\x1b[0m", (12, 0)),
    ("ERROR tests/x.py\n!!! Interrupted: 1 error during collection !!!\n1 error in 0.10s", (0, 1)),
    ("no tests ran in 0.01s", (0, 0)),
    ("the user says 5 passed in the text", (0, 0)),
    ("ℹ tests 3\nℹ pass 2\nℹ fail 1", (2, 1)),
    ("# tests 3\n# pass 3\n# fail 0", (3, 0)),
    ("test result: ok. 3 passed; 0 failed; 0 ignored\ntest result: FAILED. 1 passed; 2 failed; 0 ignored", (4, 2)),
    ("--- PASS: TestA (0.00s)\n    --- PASS: TestA/sub (0.00s)\n--- FAIL: TestB (0.00s)\nFAIL", (1, 1)),
    ("ok  \texample.com/a\t0.2s\nok  \texample.com/b\t(cached)", (2, 0)),
    ("Tests:       1 failed, 2 skipped, 7 passed, 10 total", (7, 1)),
    ("      Tests  1 failed | 4 passed (5)", (4, 1)),
    ("  5 passing (20ms)\n  2 failing", (5, 2)),
    ("Ran 6 tests in 0.01s\n\nFAILED (failures=1, errors=2)", (3, 3)),
    ("Ran 6 tests in 0.01s\n\nOK", (6, 0)),
])
def test_counts_what_each_runner_prints(output, counts):
    assert count_tests(output) == counts


async def test_a_command_gives_back_its_exit_code_and_words(tmp_path):
    code = "import sys, os; print('hi'); print('oops', file=sys.stderr); print(os.getcwd()); sys.exit(3)"
    ran = await run_command([sys.executable, "-c", code], tmp_path, 30)
    assert ran.exit_code == 3 and ran.stdout.startswith("hi\n") and "oops" in ran.stderr
    assert Path(ran.stdout.splitlines()[1]).samefile(tmp_path) and ran.duration_ms > 0


async def test_a_command_that_hangs_is_stopped_and_says_so(tmp_path):
    ran = await run_command([sys.executable, "-uc", "print('started'); import time; time.sleep(60)"], tmp_path, 1)
    assert ran.exit_code == 124 and "started" in ran.stdout and "did not finish" in ran.stderr


async def test_a_missing_program_is_said_plainly(tmp_path):
    with pytest.raises(WorkshopError, match="no-such-program"):
        await run_command(["no-such-program", "x"], tmp_path, 5)
    with pytest.raises(WorkshopError, match=r"\.venv/bin/nothing"):
        await run_command([".venv/bin/nothing"], tmp_path, 5)


def test_tests_never_see_a_secret(monkeypatch):
    secrets = ["ANTHROPIC_API_KEY", "GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY", "DB_PASSWORD", "MYSQL_PWD", "OPENAI_APIKEY"]
    for name in secrets:
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("DATABASE_URL", "postgres://me:hunter2@db/x")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("ORDINARY", "fine")
    env = clean_env()
    assert not {*secrets, "DATABASE_URL", "CLAUDECODE"} & set(env)
    assert env["ORDINARY"] == "fine" and any(name.upper() == "PATH" for name in env)


def test_the_worktrees_own_python_is_found(tmp_path):
    python = tmp_path / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")
    profile = RepoProfile(root_path=".", test_command=[".venv/Scripts/python.exe", "-m", "pytest"])
    assert relative_command(profile, tmp_path) == [str(python), "-m", "pytest"]


# --- where the pieces meet ---------------------------------------------------------------------------


async def test_a_repository_somebody_else_created_is_gone_on_with(tmp_path):
    from crucible.foundry.toolchain import create_repository, new_profile

    profile = new_profile(tmp_path / "lamp", "node", [])
    base = await create_repository(profile, "lamp", [])
    keeper = WorktreeManager(tmp_path / "lamp", run_id="r1", integration_branch="main", base=base, profile=profile)
    await keeper.prepare()
    path = await keeper.open("part", fresh=True)
    (path / "a.txt").write_text("a", encoding="utf-8")
    sha, *_ = await keeper.merge("part", "Join part: Part")
    assert await keeper.log() == [f"{sha} Join part: Part"]


async def test_a_merge_can_be_taken_back_after_a_restart(tmp_path):
    from crucible.foundry.toolchain import create_repository, new_profile

    profile = new_profile(tmp_path / "lamp", "node", [])
    base = await create_repository(profile, "lamp", [])

    async def keeper():
        k = WorktreeManager(tmp_path / "lamp", run_id="r1", integration_branch="main", base=base, profile=profile)
        await k.prepare()
        return k

    first = await keeper()
    path = await first.open("part", fresh=True)
    (path / "a.txt").write_text("a", encoding="utf-8")
    await first.merge("part", "Join part: Part")

    second = await keeper()
    await second.undo_merge()
    assert await second.log() == [] and not (tmp_path / "lamp" / "a.txt").exists()
    with pytest.raises(WorkshopError):
        await second.undo_merge()  # the commit that set the project up is not a merge
