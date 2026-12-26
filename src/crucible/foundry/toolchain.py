"""What we write and run ourselves: the project files of a new repository, its first commit, its installs."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Literal

from crucible.contracts import RepoProfile, WorkshopError
from crucible.providers.base import SpawnError, StreamTimeout, child_env, resolve_command, run_streaming

# Written by us or by a package manager. No part of a plan may own one of these.
TOOLCHAIN_FILES = (
    "pyproject.toml", "setup.py", "setup.cfg", "package.json", ".gitignore", ".gitattributes",
    "cargo.toml", "go.mod",
)  # fmt: skip
LOCK_FILES = (
    "uv.lock", "poetry.lock", "pdm.lock", "pipfile.lock", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml",
    "yarn.lock", "bun.lock", "bun.lockb", "cargo.lock", "go.sum",
)  # fmt: skip
PYTHON = ".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python"
PYTEST = [PYTHON, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
NODE_TEST = ["node", "--test", "tests/**/*.test.js"]  # node expands the pattern itself
SETUP_SECONDS = 600

_IDENTITY = ("-c", "user.name=CRUCIBLE", "-c", "user.email=crucible@localhost")
_GIT = ("-c", "core.quotepath=false", "-c", "core.longpaths=true")
_GITIGNORE = {
    "python": ".venv/\n__pycache__/\n*.pyc\n.pytest_cache/\ndist/\n.env\n",
    "node": "node_modules/\ndist/\n.env\n",
}
_SECRET = re.compile(r"key|token|secret|passw|credential", re.I)


def new_profile(root: Path, stack: Literal["python", "node"], packages: list[str]) -> RepoProfile:
    """How to work in a repository that `create_repository` makes."""
    python = stack == "python"
    return RepoProfile(
        root_path=root.as_posix(),
        primary_language="python" if python else "javascript",
        stack=stack,
        test_command=PYTEST if python else NODE_TEST,
        setup_command=["uv", "sync"] if python else ["npm", "install", "--ignore-scripts"] if packages else [],
        attack_glob="tests/test_gauntlet_*.py" if python else "tests/gauntlet_*.test.js",
    )


def toolchain_files(stack: str, name: str, packages: list[str]) -> dict[str, str]:
    files = {".gitignore": _GITIGNORE[stack], ".gitattributes": "* text=auto eol=lf\n"}
    if stack == "node":
        package = {"name": name, "version": "0.1.0", "private": True, "type": "module"}
        package["scripts"] = {"test": f'node --test "{NODE_TEST[-1]}"'}
        if packages:
            split = [re.fullmatch(r"(@?[^@]+)(?:@(.+))?", p).groups() for p in packages]
            package["dependencies"] = {n: version or "*" for n, version in split}
        return files | {"package.json": json.dumps(package, indent=2) + "\n"}
    wanted = [p for p in packages if p.lower() != "pytest"]
    files["pyproject.toml"] = f"""\
[project]
name = {json.dumps(name)}
version = "0.1.0"
requires-python = ">=3.12"
dependencies = {json.dumps(wanted)}

[dependency-groups]
dev = ["pytest"]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
"""
    return files


def check_new_folder(root: Path) -> None:
    if root.is_file():
        raise WorkshopError(f"{root} is a file. Choose a new folder with --out.")
    if root.is_dir() and any(root.iterdir()):
        raise WorkshopError(f"The folder {root} is not empty. Choose another one with --out.")


async def create_repository(profile: RepoProfile, name: str, packages: list[str]) -> str:
    """git, the project files, the installs and the first commit, whose sha is returned. If an earlier try was
    cut off this goes on with it, so call `check_new_folder` before the first one."""
    root = Path(profile.root_path)
    if _write(root, {}):
        await git(root, "init", "-q", "-b", profile.integration_branch)
    if await git(root, "rev-parse", "-q", "--verify", "HEAD", ok=(0, 1)):
        return await git(root, "rev-parse", "HEAD")
    files = toolchain_files(profile.stack, name, packages)
    _write(root, files)
    if profile.setup_command:
        code, output = await _run(profile.setup_command, root)
        if code:
            lines = [line.strip() for line in output.splitlines() if line.strip()]
            what = ", ".join(packages) or "the test runner"
            raise WorkshopError(f"Installing {what} failed: {' '.join(lines[-3:])[-400:] or f'exit code {code}'}")
    names = [n for n in (*files, *LOCK_FILES) if (root / n).is_file()]
    await git(root, "add", "--", *names)
    identity = () if await git(root, "config", "user.email", ok=(0, 1)) else _IDENTITY
    quiet = ("-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null")
    await git(root, *identity, *quiet, "commit", "-q", "-m", "Set up the project")
    return await git(root, "rev-parse", "HEAD")


def _write(root: Path, files: dict[str, str]) -> bool:
    """Whether the folder still has to become a repository."""
    try:
        root.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (root / name).write_text(text, encoding="utf-8", newline="\n")
        return not (root / ".git").exists()
    except OSError as error:
        raise WorkshopError(f"The new repository could not be written: {error}") from error


async def git(root: Path, *args: str, ok: tuple[int, ...] = (0,)) -> str:
    """One short git command. Raises WorkshopError with git's own first line."""
    return (await git_bytes(root, *args, ok=ok)).decode("utf-8", errors="replace").strip()


async def git_bytes(root: Path, *args: str, stdin: bytes = b"", ok: tuple[int, ...] = (0,)) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env |= {"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}

    def work() -> subprocess.CompletedProcess:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        command = ["git", *_GIT, *args]
        return subprocess.run(command, cwd=root, env=env, input=stdin, capture_output=True, creationflags=flags)

    try:
        done = await asyncio.to_thread(work)
    except FileNotFoundError as error:
        raise WorkshopError("git was not found. Install it from https://git-scm.com and try again.") from error
    if done.returncode not in ok:
        said = done.stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise WorkshopError(said[0] if said else f"git {args[0]} failed with exit code {done.returncode}")
    return done.stdout


async def _run(command: list[str], cwd: Path) -> tuple[int, str]:
    """One install command, with the environment of a test run: nothing in it that looks like a secret."""
    found = resolve_command(command[0]) or ([path] if (path := shutil.which(command[0])) else None)
    if not found:
        raise WorkshopError(f"`{command[0]}` was not found. Install it and try again.")
    env = {k: v for k, v in child_env().items() if not _SECRET.search(k) and k != "VIRTUAL_ENV"}
    lines: list[str] = []

    async def keep(line: str) -> None:
        lines.append(line)

    try:
        done = await run_streaming(
            [*found, *command[1:]], stdin="", env=env, cwd=cwd, timeout=SETUP_SECONDS, on_line=keep
        )
    except StreamTimeout as error:
        raise WorkshopError(f"`{' '.join(command)}` took more than {SETUP_SECONDS // 60} minutes.") from error
    except SpawnError as error:
        raise WorkshopError(f"`{' '.join(command)}` could not start: {error}") from error
    return done.returncode, "\n".join(lines) + "\n" + done.stderr_tail
