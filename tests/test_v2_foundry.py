"""The foundry: planning, the scheduler, checkpoints, reports. Git, tests and models are fakes here, except where
the thing under test is reading or creating a repository."""

import asyncio
import json
import subprocess
import tomllib
from pathlib import Path

import pytest

from crucible.contracts import RepoProfile, WorkshopError
from crucible.foundry import repo_mapper, toolchain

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


_ = (asyncio, RepoProfile)
