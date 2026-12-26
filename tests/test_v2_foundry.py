"""The foundry: planning, the scheduler, checkpoints, reports. Git, tests and models are fakes here, except where
the thing under test is reading or creating a repository."""

import asyncio
import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

from crucible.contracts import (
    ASSEMBLY,
    FOUNDATION,
    AgentId,
    PartDraft,
    PipelineEntryKind,
    PlanDraft,
    ProofFailure,
    RepoProfile,
    RoundKind,
    UserDirective,
    WorkshopError,
    find_files,
    find_work,
)
from crucible.foundry import architect, repo_mapper, toolchain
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
    assert toolchain.new_profile(tmp_path, "node", ["ws"]).setup_command == ["npm", "install"]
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
