"""The foundry: planning, the scheduler, checkpoints, reports. Git, tests and models are fakes here, except where
the thing under test is reading or creating a repository."""

import asyncio
import json
import re
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest

# ruff: noqa: ASYNC110, ASYNC240
from crucible.contracts import (
    ASSEMBLY,
    FOUNDATION,
    AgentId,
    ArenaEvent,
    BuildDebrief,
    DuelOutcome,
    GateDecision,
    GauntletVerdict,
    IdeationBrief,
    PartDraft,
    PipelineEntryKind,
    PlanDraft,
    ProofFailure,
    ProviderError,
    ProviderQuotaState,
    ProviderQuotaStatus,
    RepoProfile,
    RoundKind,
    UserDirective,
    WorkshopError,
    WorkspaceTurnResult,
    events,
    find_files,
    find_work,
)
from crucible.engine.store import Store, default_runs_dir
from crucible.foundry import architect, repo_mapper, report, scheduler, toolchain
from crucible.foundry.checkpoints import Checkpoints
from crucible.foundry.scheduler import BuildRequest, FoundryScheduler
from crucible.prompts import build as prompts

CLAUDE, GEMINI, GPT = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
PROFILE = toolchain.new_profile(Path("/new"), "python", [])

# ---------------------------------------------------------------- real repositories


def git(root: Path, *args: str) -> str:
    who = ("-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false")
    done = subprocess.run(["git", *who, *args], cwd=root, check=True, capture_output=True, encoding="utf-8")
    return done.stdout.strip()


def make_repo(root: Path, files: dict[str, str | bytes]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode())
    git(root, "add", "-A", "-f")
    git(root, "commit", "-q", "-m", "first")
    return root


PYTHON_REPO = {
    "README.md": "# Shop\nSells things.",
    "pyproject.toml": '[project]\nname = "shop"\nversion = "1"\ndependencies = ["httpx"]\n\n'
    '[project.optional-dependencies]\ntest = ["pytest", "ruff"]\n\n[build-system]\nrequires = ["hatchling"]\n\n[tool.ruff]\n',
    "src/shop/__init__.py": "",
    "src/shop/basket.py": "class Basket:\n    def add(self, item):\n        return item\n",
    "src/shop/invoice.py": "def total(basket):\n    return 0\n",
    "tests/test_basket.py": "def test_it():\n    pass\n",
}


# ---------------------------------------------------------------- toolchain


def test_a_new_python_project_gets_the_agreed_files():
    files = toolchain.toolchain_files("python", "porch-light", ["httpx", "pytest"])
    project = tomllib.loads(files["pyproject.toml"])
    assert project["project"]["name"] == "porch-light"
    assert project["project"]["requires-python"] == ">=3.12"
    assert project["project"]["dependencies"] == ["httpx"]
    assert project["dependency-groups"]["dev"] == ["pytest"]
    assert project["tool"]["pytest"]["ini_options"] == {"pythonpath": ["src"], "testpaths": ["tests"]}
    assert "build-system" not in project
    assert ".venv/" in files[".gitignore"]
    assert "eol=lf" in files[".gitattributes"]


def test_a_new_node_project_installs_only_when_there_is_something_to_install(tmp_path):
    package = json.loads(toolchain.toolchain_files("node", "p", [])["package.json"])
    assert package["type"] == "module" and "dependencies" not in package
    assert toolchain.new_profile(tmp_path, "node", []).setup_command == []
    assert toolchain.new_profile(tmp_path, "node", ["ws"]).setup_command == ["npm", "install", "--ignore-scripts"]
    package = json.loads(toolchain.toolchain_files("node", "p", ["ws", "@a/b@^2.1.0"])["package.json"])
    assert package["dependencies"] == {"ws": "*", "@a/b": "^2.1.0"}


def test_commands_of_a_project_are_relative_and_use_forward_slashes(tmp_path):
    profile = toolchain.new_profile(tmp_path, "python", [])
    assert profile.test_command[0].startswith(".venv/")
    assert profile.test_command[1:] == ["-m", "pytest", "-q", "-p", "no:cacheprovider"]
    assert profile.setup_command == ["uv", "sync"]
    assert not profile.is_existing_repo


async def test_a_new_repository_has_one_commit_and_can_run_tests(tmp_path):
    root = tmp_path / "out" / "thing"
    profile = toolchain.new_profile(root, "python", [])
    base = await toolchain.create_repository(profile, "thing", [])
    assert git(root, "rev-parse", "HEAD") == base
    assert git(root, "rev-parse", "--abbrev-ref", "HEAD") == "main"
    assert set(git(root, "ls-files").split()) == {"pyproject.toml", ".gitignore", ".gitattributes", "uv.lock"}
    assert git(root, "status", "--porcelain") == ""
    done = await asyncio.to_thread(subprocess.run, [root / profile.test_command[0], *profile.test_command[1:]], cwd=root, capture_output=True)
    assert done.returncode == 5  # pytest is there and found no tests yet
    assert await toolchain.create_repository(profile, "thing", []) == base  # a second call picks it up


async def test_a_new_repository_goes_on_after_a_half_finished_start(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "package.json").write_text("half")
    await toolchain.create_repository(toolchain.new_profile(tmp_path, "node", []), "x", [])
    assert json.loads((tmp_path / "package.json").read_text())["name"] == "x"
    assert git(tmp_path, "status", "--porcelain") == ""


def test_a_folder_with_things_in_it_is_refused(tmp_path):
    toolchain.check_new_folder(tmp_path / "nothing")
    toolchain.check_new_folder(tmp_path)
    (tmp_path / "mine.txt").write_text("x")
    with pytest.raises(WorkshopError, match="not empty"):
        toolchain.check_new_folder(tmp_path)
    with pytest.raises(WorkshopError, match="is a file"):
        toolchain.check_new_folder(tmp_path / "mine.txt")


async def test_a_failed_install_names_the_packages(tmp_path, monkeypatch):
    async def fail(*_args, **_kwargs):
        return 1, "error: no such package"

    monkeypatch.setattr(toolchain, "_run", fail)
    with pytest.raises(WorkshopError, match="nonsuch.*no such package"):
        await toolchain.create_repository(toolchain.new_profile(tmp_path, "python", ["nonsuch"]), "x", ["nonsuch"])


# ---------------------------------------------------------------- repo_mapper


async def test_reading_a_python_repository_touches_nothing(tmp_path):
    root = make_repo(tmp_path / "r", PYTHON_REPO)
    (root / "src/shop/basket.py").write_text("dirty")
    (root / "new.txt").write_text("untracked")
    before = git(root, "status", "--porcelain"), git(root, "branch", "--list")
    profile, notes = await repo_mapper.read_repo(root / "src", title="Gift cards!")
    assert (git(root, "status", "--porcelain"), git(root, "branch", "--list")) == before
    assert Path(profile.root_path) == root.resolve()
    assert (profile.primary_language, profile.stack) == ("python", "python")
    assert profile.is_existing_repo and profile.base_branch == "main"
    assert profile.integration_branch == "crucible/gift-cards"
    assert profile.uncommitted_files == 2
    assert profile.test_command[1:4] == ["-m", "pytest", "-q"]
    assert profile.lint_command[1:] == ["-m", "ruff", "check", "."]
    assert profile.attack_glob == "tests/test_gauntlet_*.py"
    assert "-e" in profile.setup_command[-1] and ".[test]" in profile.setup_command[-1]
    assert "src/shop/" in profile.file_tree_summary and "basket.py" in profile.file_tree_summary
    assert "README.md" in profile.key_files and "pyproject.toml" in profile.key_files
    assert notes == []


@pytest.mark.parametrize(
    ("files", "language", "stack", "test", "attack"),
    [
        ({"Cargo.toml": "[package]\nname='x'", "src/lib.rs": "", "tests/a.rs": ""},
         "rust", "other", ["cargo", "test"], "tests/gauntlet_*.rs"),
        ({"go.mod": "module x", "main.go": "package main", "main_test.go": "package main"},
         "go", "other", ["go", "test", "./..."], "gauntlet/gauntlet_*_test.go"),
        ({"package.json": '{"scripts": {"test": "vitest"}, "devDependencies": {"vitest": "1"}}',
          "package-lock.json": "{}", "src/a.ts": "", "src/__tests__/a.test.ts": ""},
         "typescript", "node", ["npm", "test"], "src/__tests__/gauntlet_*.test.ts"),
        ({"package.json": '{"scripts": {"test": "mocha"}}', "pnpm-lock.yaml": "", "test/a.js": "", "i.js": ""},
         "javascript", "node", ["pnpm", "test"], "test/gauntlet_*.js"),
    ],
)
async def test_other_languages_are_recognised(tmp_path, files, language, stack, test, attack):
    profile, notes = await repo_mapper.read_repo(make_repo(tmp_path / "r", files), title="x")
    assert (profile.primary_language, profile.stack) == (language, stack)
    assert profile.test_command == test
    assert profile.attack_glob == attack
    assert notes == []


async def test_without_a_test_runner_it_says_what_it_assumes(tmp_path):
    profile, notes = await repo_mapper.read_repo(make_repo(tmp_path / "a", {"tool.py": "x = 1"}), title="x")
    assert "pytest" in profile.test_command
    assert len(notes) == 1 and "pytest" in notes[0]
    npm = {"package.json": '{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}', "a.js": ""}
    profile, notes = await repo_mapper.read_repo(make_repo(tmp_path / "b", npm), title="x")
    assert profile.test_command[:2] == ["node", "--test"] and "node --test" in notes[0]


async def test_a_locked_project_is_installed_from_its_lock(tmp_path):
    files = PYTHON_REPO | {"uv.lock": 'name = "pytest"'}
    profile, _ = await repo_mapper.read_repo(make_repo(tmp_path / "r", files), title="x")
    assert profile.setup_command == ["uv", "sync", "--frozen", "--extra", "test"]


async def test_places_that_cannot_be_built_in_say_so_in_one_sentence(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()
    git(empty, "init", "-q")
    bare = tmp_path / "bare"
    bare.mkdir()
    git(bare, "init", "-q", "--bare")
    for place, words in ((plain, "not a git repository"), (empty, "no commits"), (bare, "bare"),
                         (tmp_path / "gone", "does not exist")):
        with pytest.raises(WorkshopError, match=words) as caught:
            await repo_mapper.read_repo(place, title="x")
        assert "\n" not in str(caught.value)


async def test_branch_names(tmp_path):
    root = make_repo(tmp_path / "r", PYTHON_REPO)
    git(root, "branch", "crucible/gift")
    profile, _ = await repo_mapper.read_repo(root, title="Gift")
    assert profile.integration_branch == "crucible/gift-2"
    with pytest.raises(WorkshopError, match="already exists"):
        await repo_mapper.read_repo(root, title="x", branch="crucible/gift")
    with pytest.raises(WorkshopError, match="branch name"):
        await repo_mapper.read_repo(root, title="x", branch="no good..")
    git(root, "checkout", "-q", "--detach")
    profile, _ = await repo_mapper.read_repo(root, title="x", branch="mine")
    assert profile.integration_branch == "mine" and len(profile.base_branch) == 40


async def test_source_for_the_architect_is_bounded_relevant_and_has_no_secrets(tmp_path):
    files = PYTHON_REPO | {
        ".env": "TOKEN=hunter2", "config/.env.local": "hunter2", "deploy/server.pem": "hunter2",
        "secrets.yaml": "hunter2", "uv.lock": "hunter2", "logo.png": b"\x89PNG\0hunter2", "blob.py": b"\0hunter2",
        "src/shop/big.py": "x = 1\n" * 40_000,
    }
    files |= {f"src/shop/m{i}.py": f"def helper_{i}():\n    " + "y = 2\n    " * 400 for i in range(40)}
    root = make_repo(tmp_path / "r", files)
    (root / "src/shop/basket.py").write_text("uncommitted")
    source = await repo_mapper.read_source(root, "Print the invoice as PDF", limit=30_000)
    text = "".join(source.files.values()) + source.outline
    assert "hunter2" not in text and "uncommitted" not in text
    assert len(text) <= 32_000
    assert "def total(basket)" in source.files["src/shop/invoice.py"]
    assert "helper_3" in text  # what does not fit is still outlined


async def test_a_sick_git_is_reported_not_swallowed(tmp_path):
    with pytest.raises(WorkshopError):
        await toolchain.git(make_repo(tmp_path / "r", {"a": "b"}), "rev-parse", "nonsense")


# ---------------------------------------------------------------- plans


def part(node_id="engine", **changes) -> PartDraft:
    fields = dict(
        node_id=node_id, title=node_id.title(), blurb=f"Does the {node_id}.", depends_on=[],
        owned_globs=[f"src/shop/{node_id}.py", f"tests/test_{node_id}.py"], instructions=f"Write {node_id}.",
        acceptance_checks=[f"{node_id} works"], kind="logic", high_risk=False,
    )  # fmt: skip
    return PartDraft(**fields | changes)


def draft(*parts: PartDraft, **changes) -> PlanDraft:
    fields = dict(
        project_name="shop", summary="A shop. It sells.", stack="python", packages=[],
        foundation_globs=["src/shop/__init__.py", "src/shop/types.py", "tests/test_smoke.py"],
        foundation_instructions="class Item: ...", parts=list(parts) or [part("engine"), part("store", kind="data")],
        assembly_globs=["src/main.py", "README.md", "tests/test_end_to_end.py"], assembly_instructions="Wire it.",
        how_to_run="uv run python src/main.py",
    )  # fmt: skip
    return PlanDraft(**fields | changes)


def reasons(plan: PlanDraft, profile: RepoProfile | None = None) -> str:
    return "\n".join(architect.problems(plan, profile))


FEAT = RepoProfile(root_path="/r", is_existing_repo=True, integration_branch="crucible/x")
SEATS = [CLAUDE, GEMINI, GPT]


def test_a_sound_plan_has_no_problems():
    assert architect.problems(draft(), None) == []
    chained = draft(part("a"), part("b", depends_on=["a", "foundation"], owned_globs=["src/shop/a.py", "tests/test_b.py"]))
    assert architect.problems(chained, None) == []  # b waits for a, so they may share a file


@pytest.mark.parametrize(
    ("plan", "words"),
    [
        (draft(part("a", depends_on=["b"]), part("b", depends_on=["a"])), "wait for each other"),
        (draft(part("a", depends_on=["ghost"])), "'ghost'"),
        (draft(part("a", depends_on=["a"])), "wait for each other"),
        (draft(part("a"), part("a")), "used twice"),
        (draft(part("Bad_Id")), "Bad_Id"),
        (draft(part("con")), "'con'"),
        (draft(part("assembly")), "'assembly'"),
        (draft(part("integration")), "'integration'"),
        (draft(part("duel-x")), "'duel-x'"),
        (draft(part("a", owned_globs=["src/shop/**", "tests/test_a.py"]), part("b")), "both cover"),
        (draft(part("a", owned_globs=["src/*/b.py", "tests/test_a.py"]), part("b")), "both cover"),
        (draft(part("a", owned_globs=["src/shop/types.py", "tests/test_a.py"])), "foundation"),
        (draft(assembly_globs=["src/shop/types.py"]), "foundation"),
        (draft(part("a", owned_globs=["../x.py", "tests/test_a.py"])), "leaves the repository"),
        (draft(part("a", owned_globs=["C:/x.py", "tests/test_a.py"])), "leaves the repository"),
        (draft(part("a", owned_globs=["/etc/x", "tests/test_a.py"])), "leaves the repository"),
        (draft(part("a", owned_globs=[".git/hooks/x", "tests/test_a.py"])), "off limits"),
        (draft(part("a", owned_globs=["src/a b.py", "tests/test_a.py"])), "a space"),
        (draft(part("a", owned_globs=["src/{a,b}.py", "tests/test_a.py"])), "a space"),
        (draft(part("a", owned_globs=["pyproject.toml", "tests/test_a.py"])), "pyproject.toml"),
        (draft(part("a", owned_globs=["*.toml", "tests/test_a.py"])), "pyproject.toml"),
        (draft(part("a", owned_globs=["web/package-lock.json", "tests/test_a.py"])), "package-lock.json"),
        (draft(part("a", owned_globs=["src/a.py", "tests/**"])), "kept free"),
        (draft(part("a", owned_globs=["src/a.py", "tests/test_*.py"])), "kept free"),
        (draft(part("a", owned_globs=["src/a.py"])), "test file"),
        (draft(part("a", owned_globs=[])), "no files"),
        (draft(part("a", instructions=" ")), "no instructions"),
        (draft(foundation_globs=[]), "no files"),
        (draft(packages=["git+https://x.y/z"]), "git+https"),
        (draft(packages=["--index-url"]), "--index-url"),
        (draft(packages=["../local"]), "../local"),
        (draft(packages=["sqlite3"]), "part of Python"),
        (draft(packages=["Node:Fs"], stack="node"), "Node:Fs"),
        (draft(part("a", owned_globs=["src/porch-light/a.py", "tests/test_a.py"])), "porch-light"),
    ],
)  # fmt: skip
def test_unsound_plans_are_refused_with_the_reason(plan, words):
    assert words in reasons(plan)


def test_every_reason_is_given_at_once():
    bad = draft(part("a", depends_on=["ghost"], owned_globs=["../x", "uv.lock"]), packages=["-e ."])
    assert len(architect.problems(bad, None)) >= 4


def test_real_packages_are_fine():
    assert architect.problems(draft(packages=["httpx", "ruamel.yaml>=0.18,<1", "uvicorn[standard]"]), None) == []
    node = draft(part("a", owned_globs=["src/a.js", "tests/a.test.js"]), stack="node", packages=["@scope/pkg", "ws@^8.1.0"])
    assert architect.problems(node, None) == []


def test_a_feature_may_have_no_shared_files_but_no_new_packages():
    small = draft(part("gift", owned_globs=["src/shop/gift.py"]), foundation_globs=[], assembly_globs=[], assembly_instructions="")
    assert architect.problems(small, FEAT) == []
    assert "cannot install" in reasons(draft(packages=["httpx"]), FEAT)
    plan = architect.to_plan(small, run_id="r", kind=PipelineEntryKind.FEAT, profile=FEAT, seats=SEATS)
    assert [t.node_id for t in plan.tasks] == [FOUNDATION, "gift", ASSEMBLY]


@pytest.mark.parametrize(
    ("a", "b", "meet"),
    [
        ("src/a.py", "src/a.py", True), ("src/A.py", "src/a.py", True), ("src/a.py", "src/b.py", False),
        ("src/**", "src/x/y.py", True), ("src/**", "tests/x.py", False), ("**/x.py", "a/b/x.py", True),
        ("**/x.py", "x.py", True), ("src/*.py", "src/a/b.py", False), ("src/a*.py", "src/*b.py", True),
        ("src/a*.py", "src/b*.py", False), ("src/?.py", "src/ab.py", False), ("**", "anything", True),
        ("src/*/a.py", "src/**/b.py", False), ("src/**/a.py", "src/*/a.py", True), ("a/**", "a", False),
    ],
)  # fmt: skip
def test_when_two_patterns_can_name_the_same_file(a, b, meet):
    assert architect.overlap(a, b) is architect.overlap(b, a) is meet


def test_a_plan_becomes_tasks_with_waves_and_people():
    parts = [part("rules", high_risk=True), part("store", kind="data"), part("screen", kind="interface", depends_on=["rules"])]
    plan = architect.to_plan(draft(*parts), run_id="r", kind=PipelineEntryKind.BUILD, profile=PROFILE, seats=SEATS)
    assert [t.wave for t in plan.tasks] == [0, 1, 1, 2, 3]
    assert plan.task("screen").depends_on == [FOUNDATION, "rules"]
    assert plan.task(ASSEMBLY).depends_on == [FOUNDATION, "rules", "store", "screen"]
    builders = {t.node_id: t.assigned_builder for t in plan.tasks}
    assert builders == {FOUNDATION: CLAUDE, "rules": GPT, "store": GEMINI, "screen": CLAUDE, ASSEMBLY: CLAUDE}
    assert all(t.assigned_reviewer.family != t.assigned_builder.family for t in plan.tasks)
    assert plan.task("rules").high_risk and not any(t.is_duel for t in plan.tasks)
    assert plan.task(FOUNDATION).role == "contracts" and plan.task(ASSEMBLY).role == "integration"


def test_seats_not_brands():
    trio = [CLAUDE, AgentId.CLAUDE_2, AgentId.CLAUDE_3]
    plan = architect.to_plan(draft(part("a"), part("b"), part("c")), run_id="r", kind=PipelineEntryKind.BUILD, profile=PROFILE, seats=trio)
    assert {plan.task(n).assigned_builder for n in "abc"} == set(trio)
    assert all(t.assigned_reviewer != t.assigned_builder for t in plan.tasks)
    alone = architect.to_plan(draft(), run_id="r", kind=PipelineEntryKind.BUILD, profile=PROFILE, seats=[GPT])
    assert {t.assigned_builder for t in alone.tasks} == {GPT}


def test_patterns_are_tidied_not_refused():
    messy = draft(part("a", owned_globs=["./src\\shop\\a.py", "src/shop/data/", "tests/test_a.py"]))
    plan = architect.to_plan(messy, run_id="r", kind=PipelineEntryKind.BUILD, profile=PROFILE, seats=SEATS)
    assert plan.task("a").owned_globs == ["src/shop/a.py", "src/shop/data/**", "tests/test_a.py"]


def test_duel_names_that_do_not_exist_are_reported():
    plan = architect.to_plan(draft(), run_id="r", kind=PipelineEntryKind.BUILD, profile=PROFILE, seats=SEATS)
    assert architect.set_duels(plan, ["engine", "ghost", "assembly"]) == ["ghost", "assembly"]
    assert [t.node_id for t in plan.tasks if t.is_duel] == ["engine"]
    architect.set_duels(plan, [])
    assert not any(t.is_duel for t in plan.tasks)


# ---------------------------------------------------------------- prompts


def rule(text: str, n: int = 1) -> UserDirective:
    return UserDirective(id=n, text=text, injected_at_round=RoundKind.SYNTHESIS, timestamp_ms=0)


def failing(file="tests/test_gauntlet_engine.py", words="negative prices are accepted") -> ProofFailure:
    return ProofFailure(
        reproducer_file=file, test_command=["pytest"], exit_code=1, stdout_tail="E assert -1 >= 0",
        stderr_tail="", root_cause_summary=words, tests_failed=1,
    )  # fmt: skip


def test_the_architects_prompt_tells_what_the_checks_enforce():
    text = prompts.plan(kind=PipelineEntryKind.BUILD, title="A shop", spec="### WORK build evil attempt 1\nSell.", rules=[rule("No SQL")])
    assert find_work(text) == ("plan", "build", 1) and text.startswith("### WORK")
    for words in ("2 to 5", "at the same time", "hour", "see", "test_gauntlet_", "> - No SQL"):
        assert words in text
    again = prompts.repair(text, ["one", "two"])
    assert again.startswith(text) and "> - one\n> - two" in again


def test_the_architect_of_a_feature_reads_the_repository():
    profile = FEAT.model_copy(update={"file_tree_summary": "src/shop/: basket.py"})
    text = prompts.plan(
        kind=PipelineEntryKind.FEAT, title="Gift cards", spec="Gift cards", rules=[], profile=profile,
        sources={"src/shop/basket.py": "class Basket:\n    '''```'''"}, outline="src/x.py:\n  def y():",
    )  # fmt: skip
    assert find_work(text) == ("plan", "feat", 1)
    assert "class Basket:" in text and "def y():" in text and "basket.py" in text and "1 to 3" in text
    assert "````" in text  # a fence the file cannot close
    assert text.count("Gift cards") == 1


def test_every_builder_prompt_has_all_a_builder_needs():
    plan = architect.to_plan(draft(packages=["httpx"]), run_id="r", kind=PipelineEntryKind.BUILD, profile=PROFILE, seats=SEATS)
    task, shared, rules = plan.task("engine"), {"src/shop/types.py": "class Item: ..."}, [rule("Use euros")]
    texts = {
        "contracts": prompts.contracts(plan, plan.task(FOUNDATION), rules),
        "build": prompts.build(plan, task, rules, shared=shared),
        "integrate": prompts.integrate(plan, plan.task(ASSEMBLY), rules, shared=shared, how_to_run="run me"),
        "fix": prompts.fix(plan, task, rules, attempt=2, trouble="t", failures=[failing()], tests={}, shared=shared),
        "triage": prompts.triage(plan, task, rules, attempt=3, trouble="t", failures=[failing()], tests={}, diff="+x"),
    }  # fmt: skip
    for kind, text in texts.items():
        assert text.startswith(f"### WORK {kind} "), kind
        assert find_files(text), kind
        for words in ("A shop. It sells.", "Use euros", "do not run git", "do not install", "network", "No stubs", "httpx",
                      "-m pytest -q"):  # fmt: skip
            assert words.lower() in text.lower(), (kind, words)
        assert not re.search(r"\b(claude|gemini|gpt|codex|agy)\b", text, re.I)
    assert find_files(texts["build"]) == task.owned_globs
    assert "class Item: ..." in texts["build"] and "tests of your own" in texts["build"]
    assert "engine works" in texts["build"]
    assert "run me" in texts["integrate"]


def test_a_fix_prompt_shows_the_failing_test_and_allows_an_objection():
    plan = architect.to_plan(draft(), run_id="r", kind=PipelineEntryKind.BUILD, profile=PROFILE, seats=SEATS)
    name = "tests/test_gauntlet_engine.py"
    args = dict(attempt=2, trouble="broke", tests={name: "def test_negative(): ..."}, shared={})
    text = prompts.fix(plan, plan.task("engine"), [], failures=[failing()], **args)
    assert name in text and "def test_negative" in text and "E assert -1 >= 0" in text and "contradict" in text
    own = prompts.fix(plan, plan.task("engine"), [], failures=[failing("")], **args)
    assert "contradict" not in own and "project's own tests" in own


# ---------------------------------------------------------------- a workshop without git, tests or models


def tree(root: Path) -> dict[str, bytes]:
    return {f.relative_to(root).as_posix(): f.read_bytes() for f in root.rglob("*") if f.is_file() and ".wt" not in f.parts}


def lay(root: Path, files: dict[str, bytes]) -> None:
    for name in tree(root).keys() - files.keys():
        (root / name).unlink()
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)


class FakeKeeper:
    """A Keeper made of folders. `history` holds the integration branch before each merge."""

    def __init__(self, root: Path, **how) -> None:
        self.root, self.how = root, how
        self.integration = root
        self.began: dict[str, dict[str, bytes]] = {}
        self.committed: dict[str, dict[str, bytes]] = {}
        self.history: list[dict[str, bytes]] = []
        self.commits: list[str] = []
        self.opened: list[tuple[str, bool]] = []
        self.closed: list[str] = []
        self.half_merged = False
        self.slow_merge: asyncio.Event | None = None
        self.merge_began = asyncio.Event()
        self.litter: dict[str, bytes] = {}  # what an install leaves behind
        self.conflicts: set[str] = set()

    async def prepare(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> Path:
        return self.root / ".wt" / name

    async def open(self, name: str, *, fresh: bool = False) -> Path:
        self.opened.append((name, fresh))
        path = self.path(name)
        if fresh or not path.is_dir():
            path.mkdir(parents=True, exist_ok=True)
            self.began[name] = self.committed[name] = tree(self.integration)
            lay(path, self.began[name] | self.litter)
        return path

    def branch(self, name: str) -> str:
        return f"b/{name}"

    async def changed(self, name: str) -> list[str]:
        now, then = self.files(name), self.began[name]
        return sorted(f for f in now.keys() | then.keys() if now.get(f) != then.get(f))

    def files(self, name: str) -> dict[str, bytes]:
        path = self.path(name)
        return {f.relative_to(path).as_posix(): f.read_bytes() for f in path.rglob("*") if f.is_file()}

    def outside(self, files, globs) -> list[str]:
        return [f for f in files if not any(architect.overlap(f, g) for g in globs)]

    async def restore(self, name: str, files) -> None:
        for file in files:
            if file in self.began[name]:
                (self.path(name) / file).write_bytes(self.began[name][file])
            else:
                (self.path(name) / file).unlink(missing_ok=True)

    async def commit(self, name: str, message: str) -> str | None:
        now = self.files(name)
        if now == self.committed[name]:
            return None
        self.committed[name] = now
        return "c" * 7

    async def diff(self, name: str, limit: int = 60_000) -> str:
        return "+diff"

    async def refresh(self, name: str) -> bool:
        if name in self.conflicts:
            self.conflicts.discard(name)
            return False
        mine = {f: self.files(name).get(f) for f in await self.changed(name)}
        tip = tree(self.integration)
        self.began[name] = tip
        new = {f: d for f, d in (tip | mine).items() if d is not None}
        for file in self.files(name).keys() - new.keys():
            (self.path(name) / file).unlink()
        for file, data in new.items():
            (self.path(name) / file).parent.mkdir(parents=True, exist_ok=True)
            (self.path(name) / file).write_bytes(data)
        self.committed[name] = new
        return True

    async def merge(self, name: str, message: str) -> tuple[str, int, int]:
        self.half_merged = True
        self.merge_began.set()
        await (self.slow_merge.wait() if self.slow_merge else asyncio.sleep(0))
        self.history.append(tree(self.integration))
        lay(self.integration, self.files(name))
        self.commits.append(f"{len(self.commits):07d} {message}")
        self.half_merged = False
        return self.commits[-1].split()[0], 10, 2

    async def undo_merge(self) -> None:
        lay(self.integration, self.history.pop())
        self.commits.pop()

    async def close(self, name: str) -> None:
        self.closed.append(name)

    async def log(self) -> list[str]:
        return list(self.commits)


class FakeChecker:
    """Tests pass unless a source file says BUG, or both words of a CLASH pair are present."""

    def __init__(self) -> None:
        self.keeper: FakeKeeper | None = None
        self.attacks: dict[str, list[str]] = {}  # node -> what each review does, then "hold"
        self.asked: list[tuple[str, AgentId, AgentId, int]] = []
        self.rules: list[list[str]] = []
        self.runs: list[Path] = []
        self.winner = GEMINI
        self.duels: list[list[AgentId]] = []
        self.open_failures: list[ProofFailure] = []
        self.gate: asyncio.Event | None = None  # holds back test runs on the integration branch

    async def own_tests(self, path: Path, profile: RepoProfile):
        self.runs.append(path)
        if self.gate and path == self.keeper.integration:
            await self.gate.wait()
        texts = {f: d.decode() for f, d in tree(path).items()} if path == self.keeper.integration else {
            f: d.decode() for f, d in self.keeper.files(path.name).items()}  # fmt: skip
        everything = "\n".join(t for f, t in texts.items() if "gauntlet" not in f)
        passed = sum("test" in f for f in texts)
        if "BUG" in everything:
            return passed, failing("", "a sum is wrong")
        if "CLASH-A" in everything and "CLASH-B" in everything:
            return passed, failing("", "two parts disagree")
        for name, text in texts.items():
            if "gauntlet" in name and (needle := text.partition("needs ")[2]) and needle not in everything:
                said = f"FAILED {name}::test_it"  # a plain run of all tests does not know whose test it was
                return passed, failing("", f"{needle} is missing").model_copy(update={"stdout_tail": said})
        return passed, None

    async def attack(self, task, path, profile, reviewer, *, attempt, directives, emit):
        self.asked.append((task.node_id, task.assigned_builder, reviewer.agent_id, attempt))
        self.rules.append([d.text for d in directives])
        await asyncio.sleep(0)
        script = self.attacks.get(task.node_id, [])
        what = script.pop(0) if script else "hold"
        turn = WorkspaceTurnResult(agent=reviewer.agent_id, ok=what not in ("limit", "crash"), rate_limited=what == "limit")
        verdict = GauntletVerdict(node_id=task.node_id, builder=task.assigned_builder, reviewer=reviewer.agent_id, attempt=attempt, passed=True)
        name = f"tests/test_gauntlet_{task.node_id}.py"
        emit("gauntlet_attack", agent=reviewer.agent_id, node_id=task.node_id, payload={"phase": "writing", "file": name, "title": ""})
        if what.startswith("needs "):
            (path / "tests").mkdir(exist_ok=True)
            (path / name).write_text(f"# {what}")
            verdict.passed, verdict.proven_failures = False, [failing(name, f"{what[6:]} is missing")]
        if what == "grumble":
            verdict.passed, verdict.ignored_unproven_notes = False, ["ugly"]
        return verdict, turn

    async def duel(self, task, profile, contestants, *, directives, emit):
        self.duels.append(list(contestants))
        if self.winner is None:
            raise WorkshopError("nobody finished")
        name = f"duel-{task.node_id}-{self.winner.value}"
        path = await self.keeper.open(name, fresh=True)
        lay_part(path, task.owned_globs, f"by {self.winner.value}")
        return DuelOutcome(
            node_id=task.node_id, contestants=list(contestants), winner=self.winner, winning_branch=f"b/{name}",
            winning_worktree=str(path), decided_by="It was faster.", open_failures=self.open_failures,
        )  # fmt: skip


def lay_part(path: Path, globs: list[str], text: str) -> None:
    for glob in globs:
        file = path / glob.replace("**", "file.py")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"# {glob} {text}\n", encoding="utf-8")


class FakeQuota:
    def __init__(self, seats, emit) -> None:
        self.table = {a: ProviderQuotaState(agent=a) for a in seats}
        self.held: set[AgentId] = set()
        self.most_held = 0
        self.news = asyncio.Event()
        self.offline_on_limit = False
        self.notes: list[WorkspaceTurnResult] = []

    async def borrow(self, prefer, avoid=()):
        while True:
            fit = [s for s in self.table.values() if s.agent not in avoid]
            if not any(s.status is not ProviderQuotaStatus.OFFLINE for s in fit):
                raise WorkshopError("Nobody can come.")
            up = [a for a, s in self.table.items() if s.status in (ProviderQuotaStatus.HEALTHY, ProviderQuotaStatus.BUSY)]
            families = {a.family for a in avoid}
            allowed = [a for a in up if a not in avoid]
            if any(a.family not in families for a in allowed):
                allowed = [a for a in allowed if a.family not in families]
            for agent in [*prefer, *allowed]:
                if agent in allowed and agent not in self.held:
                    self.held.add(agent)
                    self.table[agent].status = ProviderQuotaStatus.BUSY
                    self.most_held = max(self.most_held, len(self.held))
                    return agent
            self.news.clear()
            await self.news.wait()

    def give_back(self, agent) -> None:
        assert agent in self.held
        self.held.remove(agent)
        if self.table[agent].status is ProviderQuotaStatus.BUSY:
            self.table[agent].status = ProviderQuotaStatus.HEALTHY
        self.news.set()

    def note(self, result) -> bool:
        self.notes.append(result)
        if result.rate_limited:
            self.table[result.agent].status = (
                ProviderQuotaStatus.OFFLINE if self.offline_on_limit else ProviderQuotaStatus.COOLDOWN)  # fmt: skip
        if result.auth_error:
            self.table[result.agent].status = ProviderQuotaStatus.OFFLINE
        return result.rate_limited or result.auth_error

    def wake(self, agent) -> None:
        self.table[agent].status = ProviderQuotaStatus.HEALTHY
        self.news.set()

    def credit(self, agent, *, tasks=0, kills=0, duels=0) -> None:
        state = self.table[agent]
        state.tasks_completed += tasks
        state.gauntlet_kills_proven += kills
        state.duels_won += duels

    def states(self):
        return [s.model_copy() for s in self.table.values()]


@dataclass
class Turn:
    """One call to a model, as the fake sees it."""

    agent: AgentId
    kind: str
    node: str
    attempt: int
    cwd: Path
    prompt: str
    globs: list[str]


class FakeModel:
    model_label = "Test"

    def __init__(self, agent: AgentId, shop) -> None:
        self.agent_id, self.shop = agent, shop

    async def health_check(self):
        raise NotImplementedError

    async def invoke_structured(self, *, prompt, response_model, on_event, **_):
        self.shop.plan_prompts.append((self.agent_id, prompt))
        answer = self.shop.drafts.pop(0) if len(self.shop.drafts) > 1 else self.shop.drafts[0]
        if callable(answer):
            answer = await answer()
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def invoke_workspace(self, *, cwd, prompt, owned_globs, on_event, commands, **_):
        kind, node, attempt = find_work(prompt)
        turn = Turn(self.agent_id, kind, node, attempt, Path(cwd), prompt, owned_globs)
        self.shop.turns.append(turn)
        activity = {"kind": "edit", "target": owned_globs[0], "ok": True}
        await on_event(ArenaEvent(timestamp_ms=0, event_type="node_tool_activity", agent=self.agent_id, payload=activity))
        await asyncio.sleep(0)
        result = self.shop.work(turn)
        if asyncio.iscoroutine(result):
            result = await result
        if result is None:
            lay_part(turn.cwd, owned_globs, f"{kind} {attempt}")
            result = WorkspaceTurnResult(agent=self.agent_id, ok=True, summary="It works now.")
        return result


class Shop:
    """Everything a build needs, with every outcome in the test's hands."""

    def __init__(self, tmp_path: Path, seats=(CLAUDE, GEMINI, GPT), *drafts, **request) -> None:
        self.tmp = tmp_path
        self.store = Store(tmp_path / "shop.db")
        self.drafts = list(drafts) or [draft()]
        self.turns: list[Turn] = []
        self.plan_prompts: list[tuple[AgentId, str]] = []
        self.work = lambda turn: None
        self.events: list[ArenaEvent] = []
        self.checker = FakeChecker()
        self.keeper: FakeKeeper | None = None
        self.quota: FakeQuota | None = None
        self.seats = seats
        self.providers = {a: FakeModel(a, self) for a in seats}
        fields = dict(entry_kind=PipelineEntryKind.BUILD, title="A shop", spec="Sell things.", repo=tmp_path / "out", auto_ship=True, mock=True)
        self.request = BuildRequest(**fields | request)
        self.on_event = lambda event: None

    def factories(self) -> dict:
        def keeper(root, **how):
            old, self.keeper = self.keeper, FakeKeeper(root, **how)
            if old:  # another session on the same repository
                self.keeper.__dict__.update({k: v for k, v in old.__dict__.items() if k not in ("how", "slow_merge", "merge_began")})
                self.keeper.half_merged = False
            return self.keeper

        def checker(k):
            self.checker.keeper = k
            return self.checker

        def quota(seats, emit):
            self.quota = FakeQuota(seats, emit)
            return self.quota

        return dict(keeper=keeper, checker=checker, quota=quota)

    def session(self, **extra) -> FoundryScheduler:
        self.scheduler = FoundryScheduler(self.request, self.providers, self.store, **self.factories(), **extra)
        return self.scheduler

    def resumed(self) -> FoundryScheduler:
        run_id = self.scheduler.build.run_id
        self.scheduler = FoundryScheduler.resume(run_id, self.providers, self.store, **self.factories())
        return self.scheduler

    async def run(self, session: FoundryScheduler | None = None) -> BuildDebrief | None:
        async def on_event(event):
            self.events.append(event)
            answer = self.on_event(event)
            if asyncio.iscoroutine(answer):
                await answer

        session = session or self.session()
        async with asyncio.timeout(10):
            await session.run(on_event)
        assert not self.quota or not self.quota.held, "a seat was never given back"
        return session.result

    def kinds(self) -> list[str]:
        return [e.event_type for e in self.events]

    def of(self, event_type: str, node_id: str | None = None) -> list[ArenaEvent]:
        return [e for e in self.events if e.event_type == event_type and node_id in (None, e.node_id)]

    def path_of(self, node_id: str) -> list[str]:
        return [e.payload["status"] for e in self.of("node_status", node_id)]

    def turns_on(self, node_id: str) -> list[tuple[str, AgentId, int]]:
        return [(t.kind, t.agent, t.attempt) for t in self.turns if t.node == node_id]

    def reasons(self, node_id: str) -> str:
        return "\n".join(e.payload["reason"] for e in self.of("node_status", node_id))


@pytest.fixture
def shop(tmp_path, monkeypatch):
    async def no_install(profile, name, packages):
        Path(profile.root_path).mkdir(parents=True, exist_ok=True)
        (Path(profile.root_path) / "pyproject.toml").write_text(name)
        return "b" * 40

    monkeypatch.setattr(scheduler, "create_repository", no_install)
    made = []

    def make(seats=(CLAUDE, GEMINI, GPT), *drafts, **request) -> Shop:
        made.append(Shop(tmp_path, seats, *drafts, **request))
        return made[-1]

    yield make
    for each in made:
        each.store.close()


ONE = draft(part("engine"))


# ---------------------------------------------------------------- a whole build


async def test_a_build_from_plan_to_debrief(shop):
    s = shop()
    result = await s.run()
    kinds = [k for k in s.kinds() if k not in ("agent_state", "node_tool_activity")]
    assert kinds[:4] == ["build_started", "plan_created", "launch_gate_ready", "gate_decided"]
    assert kinds[-2:] == ["build_completed", "run_completed"]
    assert s.path_of(FOUNDATION) == ["PENDING", "CONTRACT", "MERGED"]
    assert s.path_of("engine") == s.path_of(ASSEMBLY) == ["BUILDING", "GAUNTLET", "MERGED"]
    assert [t.kind for t in s.turns] == ["contracts", "build", "build", "integrate"]
    assert result.merged_nodes == [FOUNDATION, "engine", "store", ASSEMBLY]
    assert result.all_tests_passed and result.total_tests_passed == s.of("node_merged")[-1].payload["tests_passed"] > 0
    assert result.how_to_run == "uv run python src/main.py"
    assert result.escalated_nodes == result.unreviewed_nodes == result.blocked_nodes == []
    assert [c.partition(" ")[2] for c in result.commits][0] == "Join foundation: Shared base"
    assert sum(st.tasks_completed for st in result.provider_stats) == 4
    assert set(s.keeper.closed) == {FOUNDATION, "engine", "store", ASSEMBLY}
    assert s.keeper.how["base"] == "b" * 40 and s.keeper.how["integration_branch"] == "main"
    assert [r.status for r in s.store.list_runs()] == ["completed"]
    assert [e.seq for e in s.events] == list(range(1, len(s.events) + 1))
    assert [e.model_dump() for e in s.store.load_events(result.run_id)] == [e.model_dump() for e in s.events]


async def test_every_event_carries_what_the_contract_lists(shop):
    s = shop(SEATS, draft(), duels=["store"])
    s.checker.attacks["engine"] = ["needs fix"]
    s.work = lambda t: (t.cwd / "stray.txt").write_text("x") and None if t.kind == "integrate" and t.attempt == 1 else None
    await s.run()
    text = Path(events.__file__).read_text(encoding="utf-8")
    seen = set()
    for event in s.events:
        if m := re.search(rf"^{event.event_type} +\{{(.*?)\}}(?=\s\s|\n)", text, re.M | re.S):
            keys = set(re.findall(r"(?:^|[{,]\s*)(\w+)", re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]", "", m[1])))
            assert keys - {"wall", "clock"} <= set(event.payload), event.event_type
            seen.add(event.event_type)
    assert {"build_started", "node_status", "node_merged", "scope_violation", "gauntlet_verdict", "duel_winner"} <= seen


async def test_parts_are_built_side_by_side_and_wait_for_what_they_need(shop):
    s = shop(SEATS, draft(part("a"), part("b"), part("c", depends_on=["a"])))
    both = asyncio.Event()
    working = set()

    async def work(turn):
        if turn.kind == "build":
            working.add(turn.node)
            if {"a", "b"} <= working:
                both.set()
            await both.wait()
        lay_part(turn.cwd, turn.globs, "x")
        return WorkspaceTurnResult(agent=turn.agent, ok=True)

    s.work = work
    await s.run()
    order = [t.node for t in s.turns]
    assert order[0] == FOUNDATION and order[-1] == ASSEMBLY and order.index("c") > order.index("a")
    merged = [e.node_id for e in s.of("node_merged")]
    assert merged.index("a") < merged.index("c")
    assert s.quota.most_held >= 2


async def test_builders_see_the_shared_files_and_the_rules(shop):
    s = shop(SEATS, ONE, constraints=["No colours"])
    await s.run()
    build = next(t for t in s.turns if t.kind == "build")
    assert "# src/shop/types.py contracts 1" in build.prompt and "No colours" in build.prompt
    assert "tests/test_smoke.py contracts" not in build.prompt
    assert "No colours" in s.plan_prompts[0][1]
    assert s.checker.rules[0] == ["No colours"]


async def test_the_gate_waits_and_can_change_the_plan(shop):
    s = shop(SEATS, draft(), auto_ship=False)
    session = s.session()

    async def answer(event):
        if event.event_type == "launch_gate_ready":
            assert not (s.tmp / "out").exists()  # nothing is touched before the yes
            await session.decide(GateDecision(approved=True, duels=["store", "ghost"], constraints=["Only euros"]))
            await session.decide(GateDecision(approved=False))  # too late

    s.on_event = answer
    result = await s.run(session)
    assert s.kinds().count("plan_created") == 2
    assert s.of("gate_decided")[0].payload == {"approved": True, "duels": ["store"], "constraints": ["Only euros"]}
    assert any("'ghost'" in e.summary and "engine, store" in e.summary for e in s.of("run_error"))
    assert "Only euros" in s.turns[0].prompt and "Only euros" in result.directives_honored
    assert len(s.checker.duels) == 1
    fewest, most = s.of("launch_gate_ready")[0].payload["calls"]
    assert fewest == 7 and most > fewest


async def test_saying_no_at_the_gate_leaves_nothing_behind(shop):
    s = shop(SEATS, ONE, auto_ship=False)
    session = s.session()
    s.on_event = lambda e: session.decide(GateDecision(approved=False)) if e.event_type == "launch_gate_ready" else None
    assert await s.run(session) is None
    assert s.kinds()[-2:] == ["gate_decided", "run_completed"]
    assert s.turns == [] and s.keeper is None
    s.on_event = lambda event: session.decide(GateDecision(approved=True)) if event.event_type == "launch_gate_ready" else None
    assert s.store.list_runs()[0].status == "aborted"
    s.events.clear()
    session = s.resumed()  # changing one's mind is fine
    assert (await s.run(session)).all_tests_passed
    assert len(s.plan_prompts) == s.kinds().count("plan_created") == 1


# ---------------------------------------------------------------- planning


async def test_an_unsound_plan_is_repaired_once_with_every_reason(shop):
    bad = draft(part("a", depends_on=["ghost"], owned_globs=["../x"]))
    s = shop(SEATS, bad, ONE)
    assert (await s.run()).all_tests_passed
    (first, _), (second, prompt) = s.plan_prompts
    assert first == second == CLAUDE
    assert "'ghost'" in prompt and "../x leaves" in prompt
    s = shop(SEATS, bad, bad, repo=s.tmp / "other")
    assert await s.run() is None
    last = s.events[-1]
    assert last.event_type == "run_error" and last.payload["fatal"] and "second try" in last.summary
    assert len(s.plan_prompts) == 2


async def test_another_model_plans_when_the_first_cannot(shop):
    s = shop(SEATS, ProviderError("claude: usage limit reached"), ONE)
    assert (await s.run()).all_tests_passed
    assert [a for a, _ in s.plan_prompts][0] == CLAUDE and s.plan_prompts[1][0] != CLAUDE
    assert s.quota.notes[0].rate_limited
    s = shop(SEATS, ProviderError("broken"), repo=s.tmp / "other")
    await s.run()
    assert len(s.plan_prompts) == 3 and "broken" in s.events[-1].summary


async def test_a_full_folder_stops_the_build_before_it_costs_anything(shop):
    s = shop(SEATS, ONE)
    (s.tmp / "out").mkdir()
    (s.tmp / "out" / "thesis.docx").write_text("x")
    await s.run()
    assert s.events[0].event_type == "build_started"
    assert "not empty" in s.events[-1].summary and s.plan_prompts == []
    assert s.store.list_runs()[0].status == "failed"


async def test_a_hard_rule_during_planning_draws_the_plan_again(shop):
    started = asyncio.Event()

    async def never():
        started.set()
        await asyncio.Event().wait()

    s = shop(SEATS, never, ONE)
    run = asyncio.ensure_future(s.run())
    await started.wait()
    await s.scheduler.inject_directive("Make it red", True)
    assert (await run).all_tests_passed
    assert "Make it red" not in s.plan_prompts[0][1] and "Make it red" in s.plan_prompts[1][1]


# ---------------------------------------------------------------- when something breaks


async def test_a_proven_attack_goes_back_to_the_builder(shop):
    s = shop(SEATS, ONE)
    s.checker.attacks["engine"] = ["needs GUARD"]
    s.work = lambda t: lay_part(t.cwd, t.globs, "GUARD") or ok(t) if t.kind == "fix" else None
    result = await s.run()
    assert s.path_of("engine") == ["BUILDING", "GAUNTLET", "BOUNCED", "GAUNTLET", "MERGED"]
    assert s.turns_on("engine") == [("build", GPT, 1), ("fix", GPT, 2)]
    fix = next(t for t in s.turns if t.kind == "fix")
    assert not re.search(r"\b(claude|gemini|gpt)\b", fix.prompt, re.I)
    assert "# needs GUARD" in fix.prompt and "GUARD is missing" in fix.prompt and "tests/test_gauntlet_engine.py" in fix.prompt
    assert [a[3] for a in s.checker.asked if a[0] == "engine"] == [1, 2]
    assert (s.tmp / "out/tests/test_gauntlet_engine.py").exists()  # it stays as a regression test
    killer = s.checker.asked[0][2]
    assert next(p for p in result.provider_stats if p.agent == killer).gauntlet_kills_proven == 1
    bounced = next(e for e in s.of("node_status", "engine") if e.payload["status"] == "BOUNCED")
    assert bounced.payload["bounce"] == 1 and bounced.agent == GPT and "GUARD is missing" in bounced.payload["reason"]


def ok(turn: Turn, summary="It works now.") -> WorkspaceTurnResult:
    return WorkspaceTurnResult(agent=turn.agent, ok=True, summary=summary)


async def test_words_alone_never_stop_a_part(shop):
    s = shop(SEATS, ONE)
    s.checker.attacks["engine"] = ["grumble"]
    result = await s.run()
    assert "BOUNCED" not in s.path_of("engine") and result.all_tests_passed
    verdict = s.of("gauntlet_verdict", "engine")[0].payload
    assert verdict["passed"] and verdict["unproven"] == ["ugly"]


async def test_failing_own_tests_bounce_without_costing_a_review(shop):
    s = shop(SEATS, ONE)
    s.work = lambda t: lay_part(t.cwd, t.globs, "BUG") or ok(t) if t.kind == "build" else None
    await s.run()
    assert s.path_of("engine") == ["BUILDING", "BOUNCED", "GAUNTLET", "MERGED"]


async def test_foreign_files_bounce_and_disappear(shop):
    s = shop(SEATS, ONE)

    def work(turn):
        if turn.kind == "build":
            lay_part(turn.cwd, turn.globs, "x")
            (turn.cwd / "src/shop/types.py").write_text("mine now")
            (turn.cwd / "extra.py").write_text("x")
            return ok(turn)

    s.work = work
    await s.run()
    assert s.of("scope_violation")[0].payload["files"] == ["extra.py", "src/shop/types.py"]
    assert s.path_of("engine")[:2] == ["BUILDING", "BOUNCED"]
    assert not (s.tmp / "out/extra.py").exists()
    assert "contracts" in (s.tmp / "out/src/shop/types.py").read_text()


async def test_a_builder_cannot_soften_the_rivals_test(shop):
    s = shop(SEATS, ONE)
    s.checker.attacks["engine"] = ["needs GUARD"]

    def work(turn):
        if turn.kind == "fix" and turn.attempt == 2:
            (turn.cwd / "tests/test_gauntlet_engine.py").write_text("pass")
            return ok(turn)
        if turn.kind == "fix":
            assert (turn.cwd / "tests/test_gauntlet_engine.py").read_text() == "# needs GUARD"
            lay_part(turn.cwd, turn.globs, "GUARD")
            return ok(turn)

    s.work = work
    await s.run()
    assert s.of("scope_violation")[0].payload["files"] == ["tests/test_gauntlet_engine.py"]
    assert s.path_of("engine")[-1] == "MERGED"
    assert "GUARD is missing" in [t for t in s.turns if t.kind == "fix"][1].prompt  # still what has to be repaired


async def test_a_rivals_test_is_recognised_when_it_fails_again(shop):
    s = shop(SEATS, ONE)
    s.checker.attacks["engine"] = ["needs NONSENSE"]

    def work(turn):
        if turn.kind == "fix" and turn.attempt == 2:
            lay_part(turn.cwd, turn.globs, "a try")
            return ok(turn)
        if turn.kind == "fix":
            assert "# needs NONSENSE" in turn.prompt
            return ok(turn, "Nobody asked for that.")
        if turn.kind == "triage":
            (turn.cwd / "tests/test_gauntlet_engine.py").unlink()
            return ok(turn, "The test was wrong.")

    s.work = work
    await s.run()
    assert [k for k, _, _ in s.turns_on("engine")] == ["build", "fix", "fix", "triage"]
    assert s.path_of("engine")[-1] == "MERGED"


async def test_after_two_repairs_a_third_model_settles_it(shop):
    s = shop(SEATS, ONE)
    s.checker.attacks["engine"] = ["needs GUARD"]

    def work(turn):
        if turn.kind in ("fix", "triage"):
            lay_part(turn.cwd, turn.globs, "GUARD" if turn.kind == "triage" else f"no {turn.attempt}")
            return ok(turn, "The code was wrong: no guard.")

    s.work = work
    result = await s.run()
    assert [k for k, _, _ in s.turns_on("engine")] == ["build", "fix", "fix", "triage"]
    builder, attacker = s.checker.asked[0][1:3]
    referee = s.turns_on("engine")[-1][1]
    assert len({builder, attacker, referee}) == 3
    assert s.checker.asked[1][2] == attacker  # neither the builder nor the referee may judge it
    assert "TRIAGE" in s.path_of("engine") and s.path_of("engine")[-1] == "MERGED"
    assert max(e.payload["bounce"] for e in s.of("node_status", "engine")) == 2
    assert result.all_tests_passed


async def test_an_objection_goes_straight_to_the_referee_who_may_throw_the_test_out(shop):
    s = shop(SEATS, ONE)
    s.checker.attacks["engine"] = ["needs NONSENSE"]
    attack = "tests/test_gauntlet_engine.py"

    def work(turn):
        if turn.kind == "fix":
            return ok(turn, "The description says there is no NONSENSE.")
        if turn.kind == "triage":
            assert "says there is no NONSENSE" in turn.prompt
            (turn.cwd / attack).unlink()
            return ok(turn, "The test was wrong: nobody asked for it.")

    s.work = work
    await s.run()
    assert [k for k, _, _ in s.turns_on("engine")] == ["build", "fix", "triage"]
    assert s.path_of("engine")[-1] == "MERGED" and not (s.tmp / "out" / attack).exists()
    assert "threw out a test" in s.reasons("engine")
    assert s.of("scope_violation") == []


async def test_what_cannot_be_repaired_is_given_up_and_stops_nobody_else(shop):
    s = shop(SEATS, draft(part("a"), part("b"), part("c", depends_on=["a"])))
    s.checker.attacks["a"] = ["needs GUARD"]
    s.work = lambda t: lay_part(t.cwd, t.globs, f"{t.kind} {t.attempt}") or ok(t) if t.node == "a" else None
    result = await s.run()
    assert result.escalated_nodes == ["a"] and result.blocked_nodes == ["c", ASSEMBLY]
    assert result.merged_nodes == [FOUNDATION, "b"] and result.all_tests_passed
    assert s.path_of("a")[-1] == "ESCALATED" and s.path_of("c") == ["FAILED"]
    gone = s.of("node_escalated")[0].payload
    assert gone["reproducer"] == "tests/test_gauntlet_a.py" and Path(gone["worktree"]).is_dir()
    assert "GUARD is missing" in gone["reason"]
    assert [t for t in s.turns_on("a") if t[0] == "triage"] and "a" not in s.keeper.closed


async def test_parts_that_only_clash_together(shop):
    s = shop()

    def work(turn):
        if turn.kind == "build":
            lay_part(turn.cwd, turn.globs, "CLASH-A" if turn.node == "engine" else "CLASH-B")
            return ok(turn)

    s.work = work
    result = await s.run()
    second = s.of("node_merged")[2].node_id
    assert s.path_of(second) == ["BUILDING", "GAUNTLET", "BOUNCED", "GAUNTLET", "MERGED"]
    assert "not together" in s.reasons(second)
    assert result.all_tests_passed and len(result.commits) == 4


async def test_a_part_that_does_not_go_in_cleanly_starts_from_the_new_state(shop):
    s = shop(SEATS, ONE)
    s.on_event = lambda e: s.keeper.conflicts.add("engine") if e.event_type == "gauntlet_attack" and len(s.checker.asked) == 1 else None
    assert (await s.run()).all_tests_passed
    assert [k for k, _, _ in s.turns_on("engine")] == ["build", "build"]
    assert s.keeper.opened.count(("engine", True)) == 2


async def test_an_empty_turn_gets_a_second_try_elsewhere_before_it_counts(shop):
    s = shop(SEATS, ONE)
    s.work = lambda t: ok(t) if t.node == "engine" and len(s.turns_on("engine")) == 1 else None
    await s.run()
    (_, first, one), (_, second, again) = s.turns_on("engine")
    assert first != second and one == again == 1
    assert "BOUNCED" not in s.path_of("engine")
    assert all(a[2] != a[1] for a in s.checker.asked)


async def test_two_empty_turns_count_as_one_bounce(shop):
    s = shop(SEATS, ONE)
    s.work = lambda t: ok(t) if t.node == "engine" and len(s.turns_on("engine")) <= 2 else None
    await s.run()
    assert [k for k, _, _ in s.turns_on("engine")] == ["build"] * 3
    assert max(e.payload["bounce"] for e in s.of("node_status", "engine")) == 1 and s.path_of("engine")[-1] == "MERGED"


async def test_a_crash_in_a_provider_is_a_failed_turn(shop):
    s = shop(SEATS, ONE)

    def work(turn):
        if turn.node == "engine" and len(s.turns_on("engine")) == 1:
            raise RuntimeError("boom")

    s.work = work
    assert (await s.run()).all_tests_passed
    assert len(s.turns_on("engine")) == 2


async def test_what_an_install_leaves_behind_is_nobodys_fault(shop):
    s = shop(SEATS, ONE)
    session = s.session()
    s.on_event = lambda e: s.keeper.litter.update({"uv.lock": b"x"}) if e.event_type == "node_merged" else None
    assert (await s.run(session)).all_tests_passed
    assert s.of("scope_violation") == [] and not (s.tmp / "out/uv.lock").exists()


# ---------------------------------------------------------------- seats


async def test_a_rate_limit_moves_the_work_and_is_never_a_bounce(shop):
    s = shop(SEATS, ONE)

    def work(turn):
        if turn.agent == GPT:
            (turn.cwd / "src/shop/engine.py").write_text("half")
            return WorkspaceTurnResult(agent=GPT, ok=False, rate_limited=True, error_message="limit")

    s.work = work
    result = await s.run()
    (_, a, _), (_, b, _) = s.turns_on("engine")
    assert a == GPT and b != GPT
    assert "Somebody started this" in s.turns[2].prompt and "src/shop/engine.py" in s.turns[2].prompt
    assert all(e.payload["bounce"] == 0 for e in s.of("node_status"))
    assert "GPT has to stop" in s.reasons("engine")
    assert s.of("node_merged", "engine")[0].agent == b and result.unreviewed_nodes == []


async def test_a_resting_reviewer_is_replaced(shop):
    s = shop(SEATS, ONE)
    s.checker.attacks["engine"] = ["limit", "crash"]
    s.on_event = lambda e: s.quota.wake(s.checker.asked[0][2]) if len(s.checker.asked) == 2 and e.event_type == "node_status" else None
    result = await s.run()
    reviewers = [a[2] for a in s.checker.asked if a[0] == "engine"]
    assert GPT not in reviewers and len(set(reviewers)) == 2 and reviewers[2] == reviewers[0]
    assert result.unreviewed_nodes == []


async def test_when_everybody_rests_the_build_waits(shop):
    s = shop([CLAUDE], ONE)
    calls = []

    def work(turn):
        calls.append(turn)
        if len(calls) == 1:
            asyncio.get_running_loop().call_later(0.05, lambda: s.quota.wake(CLAUDE))
            return WorkspaceTurnResult(agent=CLAUDE, ok=False, rate_limited=True)

    s.work = work
    assert (await s.run()).all_tests_passed


async def test_a_lone_model_is_joined_unreviewed_and_says_so(shop):
    s = shop([GPT], ONE, duels=["engine"])
    result = await s.run()
    assert result.all_tests_passed and result.unreviewed_nodes == ["engine", ASSEMBLY]
    verdict = s.of("gauntlet_verdict", "engine")[0]
    assert verdict.payload["reviewed"] is False and verdict.agent is None
    assert s.checker.asked == [] and s.checker.duels == []
    assert any("only one model" in e.summary for e in s.of("run_error"))


async def test_three_seats_of_one_family_review_each_other(shop):
    s = shop([CLAUDE, AgentId.CLAUDE_2, AgentId.CLAUDE_3], ONE)
    result = await s.run()
    assert result.unreviewed_nodes == [] and all(b != r for _, b, r, _ in s.checker.asked)


async def test_when_nobody_can_come_any_more_the_build_ends_in_a_debrief(shop):
    s = shop(SEATS, draft())
    s.on_event = lambda e: setattr(s.quota, "offline_on_limit", True) if e.event_type == "gate_decided" else None
    s.work = lambda t: WorkspaceTurnResult(agent=t.agent, ok=False, rate_limited=True) if t.kind == "build" else None
    result = await s.run()
    assert set(result.escalated_nodes) == {"engine", "store"} and result.blocked_nodes == [ASSEMBLY]
    assert result.merged_nodes == [FOUNDATION]


# ---------------------------------------------------------------- duels


async def test_a_duel_goes_on_with_the_winners_work(shop):
    s = shop(SEATS, ONE, duels=["engine"])
    result = await s.run()
    assert s.checker.duels == [[GPT, CLAUDE, GEMINI]] or set(s.checker.duels[0]) == set(SEATS)
    assert s.path_of("engine") == ["DUELING", "GAUNTLET", "MERGED"]
    assert "by gemini" in (s.tmp / "out/src/shop/engine.py").read_text()
    assert s.turns_on("engine") == []
    assert s.of("duel_winner")[0].payload["winner"] == "gemini"
    assert result.duel_outcomes[0].decided_by == "It was faster."
    assert s.of("node_merged", "engine")[0].agent == GEMINI


async def test_what_still_breaks_the_winner_is_repaired_first(shop):
    s = shop(SEATS, ONE, duels=["engine"])
    s.checker.open_failures = [failing("tests/test_gauntlet_engine.py", "it is too slow")]
    await s.run()
    assert s.path_of("engine") == ["DUELING", "BOUNCED", "GAUNTLET", "MERGED"]
    assert s.turns_on("engine") == [("fix", GEMINI, 2)]


async def test_a_duel_without_a_winner_becomes_an_ordinary_part(shop):
    s = shop(SEATS, ONE, duels=["engine"])
    s.checker.winner = None
    assert (await s.run()).all_tests_passed
    assert [k for k, _, _ in s.turns_on("engine")] == ["build"]


async def test_two_duels_do_not_wait_for_each_other(shop):
    s = shop(SEATS, draft(), duels=["engine", "store"])
    assert (await s.run()).all_tests_passed
    assert len(s.checker.duels) == 2


# ---------------------------------------------------------------- the user's say


async def test_a_soft_rule_reaches_everything_written_afterwards(shop):
    s = shop(SEATS, ONE)
    s.on_event = lambda e: s.scheduler.inject_directive("Use WAL", False) if e.event_type == "node_merged" and e.node_id == FOUNDATION else None
    result = await s.run()
    assert "Use WAL" not in s.turns[0].prompt and "Use WAL" in s.turns[-1].prompt
    assert "Use WAL" in result.directives_honored
    assert s.of("user_directive")[0].payload == {"id": 1, "text": "Use WAL", "hard_steer": False}


def stuck_until_told(s: Shop, *nodes: str) -> asyncio.Event:
    """Builders of these parts work forever on their first turn. The event is set once all of them do."""
    all_in, busy = asyncio.Event(), set()

    async def forever(turn):
        (turn.cwd / "src/shop/half.py").write_text("half")
        busy.add(turn.node)
        if busy >= set(nodes):
            all_in.set()
        await asyncio.Event().wait()

    s.work = lambda t: forever(t) if t.node in nodes and len(s.turns_on(t.node)) == 1 else None
    return all_in


async def test_a_hard_rule_restarts_what_is_not_joined(shop):
    s = shop()
    busy = stuck_until_told(s, "engine", "store")
    run = asyncio.ensure_future(s.run())
    await busy.wait()
    await s.scheduler.inject_directive("Be brave", True)
    result = await run
    assert result.all_tests_passed and len(s.turns_on(FOUNDATION)) == 1
    for node in ("engine", "store"):
        assert len(s.turns_on(node)) == 2 and s.keeper.opened.count((node, True)) == 2
        again = [t for t in s.turns if t.node == node][-1]
        assert "Be brave" in again.prompt and "Somebody started" not in again.prompt
    assert not (s.tmp / "out/src/shop/half.py").exists()


async def test_a_hard_rule_for_one_part_touches_only_that_part(shop):
    s = shop()
    busy = stuck_until_told(s, "engine", "store")
    run = asyncio.ensure_future(s.run())
    await busy.wait()
    await s.scheduler.inject_directive("engine: be brave", True)
    while len(s.turns_on("engine")) < 2:
        await asyncio.sleep(0)
    assert len(s.turns_on("store")) == 1
    await s.scheduler.inject_directive("store be calm", True)
    await run
    last = {t.node: t.prompt for t in s.turns}
    assert "be brave" in last["engine"] and "be brave" not in last["store"] and "be brave" not in last[ASSEMBLY]
    steer = s.of("hard_steer")[0]
    assert steer.node_id == "engine" and steer.payload == {"id": 1, "text": "be brave"}


async def test_a_merge_that_has_begun_is_finished_before_a_restart(shop):
    s = shop(SEATS, ONE)
    session = s.session()

    def slow(event):
        if event.event_type == "node_merged" and event.node_id == FOUNDATION:
            s.keeper.slow_merge, s.keeper.merge_began = asyncio.Event(), asyncio.Event()

    s.on_event = slow
    run = asyncio.ensure_future(s.run(session))
    while not (s.keeper and s.keeper.slow_merge and s.keeper.merge_began.is_set()):
        await asyncio.sleep(0)
    await session.inject_directive("Be brave", True)
    for _ in range(20):
        await asyncio.sleep(0)
    assert s.keeper.half_merged
    s.keeper.slow_merge.set()
    result = await run
    assert result.all_tests_passed and len(s.turns_on("engine")) == 1  # it was joined, so it stays


async def test_a_rule_after_the_end_is_reported_as_too_late(shop):
    s = shop(SEATS, ONE)
    await s.run()
    await s.scheduler.inject_directive("Wait!", False)
    assert "Too late" in s.events[-1].summary


# ---------------------------------------------------------------- closing the window, and going on


async def stop_when(s: Shop, condition, session=None) -> None:
    run = asyncio.ensure_future(s.run(session))
    while not condition():
        await asyncio.sleep(0)
        assert not run.done()
    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run
    assert not s.quota.held


async def test_resume_keeps_what_is_joined_and_continues_the_rest(shop):
    s = shop()
    busy = stuck_until_told(s, "engine", "store")
    await stop_when(s, busy.is_set)
    assert s.store.list_runs()[0].status == "aborted"
    before = len(s.store.load_events(s.scheduler.build.run_id))
    result = await s.run(s.resumed())
    assert result.all_tests_passed and result.merged_nodes == [FOUNDATION, "engine", "store", ASSEMBLY]
    assert len(s.turns_on(FOUNDATION)) == 1 and len(s.plan_prompts) == 1
    again = [t for t in s.turns if t.node == "engine"][-1]
    assert again.attempt == 1
    recorded = s.store.load_events(result.run_id)
    assert [e.seq for e in recorded] == list(range(1, len(recorded) + 1))
    assert recorded[before].event_type == "build_started" and recorded[before].payload["resumed"]
    assert all(a.timestamp_ms <= b.timestamp_ms for a, b in zip(recorded, recorded[1:], strict=False))
    assert s.store.list_runs()[0].status == "completed"


async def test_closing_in_the_middle_of_a_merge(shop):
    """The merge itself is finished; its tests run when the build goes on."""
    s = shop(SEATS, ONE)
    session = s.session()

    def hold(event):
        if event.event_type == "gauntlet_attack" and event.node_id == "engine":
            s.checker.gate = asyncio.Event()

    s.on_event = hold
    await stop_when(s, lambda: s.keeper and len(s.keeper.commits) == 2 and s.checker.gate, session)
    assert not s.keeper.half_merged and s.scheduler.build.joining == "engine"
    s.checker.gate, s.on_event = None, lambda e: None
    result = await s.run(s.resumed())
    assert result.all_tests_passed and len(s.turns_on("engine")) == 1 and len(result.commits) == 3


async def test_a_merge_that_turns_out_bad_after_the_break_is_taken_back(shop):
    s = shop(SEATS, ONE)
    session = s.session()

    def hold(event):
        if event.event_type == "gauntlet_attack" and event.node_id == "engine":
            s.checker.gate = asyncio.Event()

    s.on_event = hold
    await stop_when(s, lambda: s.keeper and len(s.keeper.commits) == 2 and s.checker.gate, session)
    (s.tmp / "out/src/shop/engine.py").write_text("BUG")
    s.checker.gate, s.on_event = None, lambda e: None
    result = await s.run(s.resumed())
    assert result.all_tests_passed and len(s.turns_on("engine")) == 2 and len(result.commits) == 3


async def test_resume_does_not_believe_what_git_does_not_have(shop):
    s = shop()
    busy = stuck_until_told(s, "engine", "store")
    await stop_when(s, busy.is_set)
    await s.keeper.undo_merge()  # somebody reset the branch meanwhile
    result = await s.run(s.resumed())
    assert result.all_tests_passed and len(s.turns_on(FOUNDATION)) == 2


async def test_resume_tries_given_up_parts_again(shop):
    s = shop(SEATS, ONE)
    s.checker.attacks["engine"] = ["needs GUARD"]
    s.work = lambda t: lay_part(t.cwd, t.globs, t.kind + str(t.attempt)) or ok(t) if t.node == "engine" else None
    assert (await s.run()).escalated_nodes == ["engine"]
    s.work = lambda t: lay_part(t.cwd, t.globs, "GUARD") or ok(t) if t.node == "engine" else None
    result = await s.run(s.resumed())
    assert result.all_tests_passed and result.escalated_nodes == []
    prompt = [t for t in s.turns if t.node == "engine"][-1].prompt
    assert "Somebody started this" in prompt and "GUARD is missing" in prompt
    with pytest.raises(LookupError, match="finished"):
        s.resumed()


async def test_resume_explains_what_it_cannot_do(shop):
    s = shop()
    with pytest.raises(LookupError, match="no unfinished build"):
        FoundryScheduler.resume("latest", s.providers, s.store, **s.factories())
    run_id = s.store.create_run(IdeationBrief(topic="talk"), mock=True)
    with pytest.raises(LookupError, match="never got as far"):
        FoundryScheduler.resume(run_id, s.providers, s.store, **s.factories())


async def test_checkpoints_survive_a_round_trip(shop):
    s = shop(SEATS, ONE, duels=["engine"], constraints=["c"])
    s.on_event = lambda e: s.scheduler.inject_directive("Use WAL", False) if e.event_type == "plan_created" else None
    await s.run()
    build = s.scheduler.build
    again = Checkpoints(s.store).load_build(build.run_id)
    assert again == build
    assert again.request == s.request and again.directives[0].text == "Use WAL" and again.duels and again.verdicts
    names = {r[0] for r in s.store._db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"foundry_runs", "foundry_tasks", "foundry_verdicts"} <= names


async def test_a_ship_goes_on_in_the_debates_own_run(shop):
    s = shop(SEATS, ONE, entry_kind=PipelineEntryKind.SHIP)
    run_id = s.store.create_run(IdeationBrief(topic="talk"), mock=True)
    result = await s.run(s.session(run_id=run_id, last_seq=41, clock_ms=90_000))
    assert result.run_id == run_id and s.events[0].seq == 42 and s.events[0].timestamp_ms >= 90_000
    assert len(s.store.list_runs()) == 1


# ---------------------------------------------------------------- an existing repository


async def test_a_feature_leaves_the_users_checkout_alone(shop, tmp_path):
    root = make_repo(tmp_path / "mine", PYTHON_REPO)
    (root / "note.txt").write_text("not committed")
    head = git(root, "rev-parse", "HEAD")
    small = draft(part("gift"), foundation_globs=[], assembly_globs=[], assembly_instructions="", foundation_instructions="")
    s = shop(SEATS, small, entry_kind=PipelineEntryKind.FEAT, title="Gift cards", spec="Gift cards", repo=root, new=False)
    made = s.factories()["keeper"]

    def keeper(path, **how):  # the fake works on a copy; the real one uses a worktree
        k = made(tmp_path / "copy", **how)
        lay_part(tmp_path / "copy", ["tests/test_old.py"], "")
        return k

    session = FoundryScheduler(s.request, s.providers, s.store, **s.factories() | {"keeper": keeper})
    s.scheduler = session
    result = await s.run(session)
    assert s.keeper.how["base"] == head and s.keeper.how["integration_branch"] == "crucible/gift-cards"
    assert s.of("launch_gate_ready")[0].payload["uncommitted_files"] == 1
    assert "class Basket" in s.plan_prompts[0][1]
    assert [t.kind for t in s.turns] == ["build"]
    assert s.path_of(FOUNDATION) == s.path_of(ASSEMBLY) == ["MERGED"]
    assert result.merged_nodes == ["gift"] and result.final_branch == "crucible/gift-cards"
    text = Path(result.pr_summary_path).read_text(encoding="utf-8")
    assert "git merge --no-ff crucible/gift-cards" in text and "1 uncommitted file was not included" in text
    assert "src/shop/gift.py" in text and "attacked by a rival" in text
    assert git(root, "status", "--porcelain") == "?? note.txt" and git(root, "rev-parse", "HEAD") == head


async def test_a_repository_that_is_already_broken_is_not_built_on(shop, tmp_path):
    root = make_repo(tmp_path / "mine", PYTHON_REPO)
    s = shop(SEATS, ONE, entry_kind=PipelineEntryKind.FEAT, repo=root, new=False)
    made = s.factories()["keeper"]

    def keeper(path, **how):
        lay_part(tmp_path / "copy", ["src/old.py"], "BUG")
        return made(tmp_path / "copy", **how)

    s.scheduler = FoundryScheduler(s.request, s.providers, s.store, **s.factories() | {"keeper": keeper})
    assert await s.run(s.scheduler) is None
    assert "already fail" in s.events[-1].summary and s.turns == []


# ---------------------------------------------------------------- the report


async def test_the_debrief_never_claims_more_than_was_seen(shop):
    s = shop(SEATS, ONE)
    s.work = lambda t: ok(t) if t.kind == "contracts" else None
    result = await s.run()
    assert result.escalated_nodes == [FOUNDATION] and result.merged_nodes == []
    assert not result.all_tests_passed and result.total_tests_passed == 0
    assert "No test has passed" in report.tests_line(result)
    assert s.store.list_runs()[0].status == "failed"
    text = (default_runs_dir() / result.run_id / "BUILD_DEBRIEF.md").read_text(encoding="utf-8")
    assert "Mock run" in text and "warroom resume" in text and "Start it with" not in text


async def test_reports_do_not_contain_the_home_folder(shop, monkeypatch):
    s = shop(SEATS, ONE)
    monkeypatch.setattr(Path, "home", lambda: s.tmp)
    result = await s.run()
    text = (default_runs_dir() / result.run_id / "BUILD_DEBRIEF.md").read_text(encoding="utf-8")
    assert s.tmp.as_posix() not in text and "~/out" in text


@pytest.mark.parametrize("start", range(4))
async def test_closing_at_any_moment_leaves_something_to_go_on_with(shop, tmp_path, start):
    for steps in range(4 + start * 7, 230, 28):
        s = shop(SEATS, draft(), repo=tmp_path / f"out-{steps}")
        s.checker.attacks["engine"] = ["needs fix"]
        run = asyncio.ensure_future(s.run())
        for _ in range(steps):
            await asyncio.sleep(0)
        run.cancel()
        await asyncio.wait({run})
        if run.cancelled() and s.scheduler.build.phase != "done":
            assert not s.keeper or not s.keeper.half_merged
            result = await s.run(s.resumed())
            assert result.all_tests_passed and len(result.commits) == len(result.merged_nodes) == 4, steps
        recorded = s.store.load_events(s.scheduler.build.run_id)
        assert [e.seq for e in recorded] == list(range(1, len(recorded) + 1))


def test_no_spelling_of_the_home_folder_gets_into_a_report():
    from pathlib import Path

    from crucible.foundry.report import _without_home

    home = Path.home()
    for spelled in (str(home), home.as_posix(), str(home).replace("\\", "\\\\")):
        assert home.name not in _without_home(f"in {spelled}/x it said '{spelled}'")
