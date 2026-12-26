"""The second act's git and gauntlet, against real repositories and a real pytest. No model is called."""
# ruff: noqa: ASYNC221, ASYNC230, ASYNC240  (small local files and git commands)

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

from crucible.contracts import RepoProfile, WorkshopError
from crucible.foundry.checks import clean_env, count_tests, relative_command, run_command
from crucible.foundry.worktree_mgr import WorktreeManager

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


def make_repo(root: Path, files: dict[str, str] | None = None) -> Path:
    write(root, files or CALC)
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
    ran = await run_command([sys.executable, "-uc", "print('started'); import time; time.sleep(60)"], tmp_path, 1.5)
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
    git(root, "config", "core.autocrlf", "true")
    git(root, "config", "commit.gpgsign", "true")
    git(root, "config", "gpg.program", "no-such-gpg")
    git(root, "config", "merge.autoStash", "true")
    git(root, "config", "branch.autoSetupMerge", "always")
    git(root, "config", "hook.nosy.command", "touch config-hook-ran")
    for event in ("pre-commit", "post-checkout", "post-merge", "reference-transaction"):
        git(root, "config", "--add", "hook.nosy.event", event)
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


async def test_odd_part_names_are_refused(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    for name in ODD_NAMES:
        for action in (keeper.open, keeper.close, keeper.changed):
            with pytest.raises(WorkshopError, match="cannot be the name"):
                await action(name)


async def test_nothing_outside_the_worktree_is_ever_put_back(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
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


async def test_nothing_to_join_is_not_a_merge(tmp_path):
    keeper = await manager(make_repo(tmp_path / "r"))
    write(await keeper.open("one"), {"one.py": "1\n"})
    await keeper.open("two")
    sha, *_ = await keeper.merge("one", "Join one")
    assert await keeper.merge("two", "Join two") == (sha, 0, 0)
    with pytest.raises(WorkshopError):
        await keeper.undo_merge()
    assert await keeper.log() == [f"{sha} Join one"]


async def test_a_conflict_changes_nothing(tmp_path):
    keeper = await manager(make_repo(tmp_path / "r"))
    for name in ("one", "two"):
        write(await keeper.open(name), {"calc.py": f"{name}\n"})
        await keeper.commit(name, name)
    await keeper.merge("one", "Join one")
    before = await keeper.log()
    assert not await keeper.refresh("two")
    assert (await keeper.open("two") / "calc.py").read_text("utf-8") == "two\n"
    with pytest.raises(WorkshopError, match="calc.py"):
        await keeper.merge("two", "Join two")
    assert await keeper.log() == before and await keeper.changed("integration") == []
    assert (keeper.integration / "calc.py").read_text("utf-8") == "one\n"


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


async def test_setting_up_happens_once_and_is_nobodys_change(tmp_path):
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


async def test_a_failed_setup_is_said_and_tried_again(tmp_path):
    root = make_repo(tmp_path / "r")
    keeper = await manager(root)
    keeper.profile.setup_command = [sys.executable, "-c", "import sys; sys.exit('no network')"]
    with pytest.raises(WorkshopError, match="no network"):
        await keeper.open("part")
    keeper.profile.setup_command = [sys.executable, "-c", ""]
    assert (await keeper.open("part")).is_dir()
