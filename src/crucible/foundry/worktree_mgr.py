"""The only place that runs git: one worktree per part, one branch to join them on.

What a part changed is always worked out from trees: the checkout as it is now, committed or not, against the commit
its branch began at. Nothing here trusts a file a model could have written: worktrees are named to git by their own
git directory, so that one without its `.git` file does not turn into the repository around it.
"""
# ruff: noqa: ASYNC240  (local file operations of a few milliseconds; the slow ones run in a thread)

from __future__ import annotations

import asyncio
import contextlib
import functools
import itertools
import json
import os
import re
import shutil
import stat
import subprocess
import uuid
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from crucible.contracts import RepoProfile, WorkshopError
from crucible.providers.base import child_env, resolve_command

from .checks import run_command

HOME = ".crucible_wt"
DUELS = ".crucible_duels"
INTEGRATION = "integration"
IGNORED = (f"{HOME}/", f"{DUELS}/", ".venv/", "node_modules/", "__pycache__/", ".pytest_cache/", "pytest-cache-files-*/")
GIT_SECONDS = 600
SETUP_SECONDS = 900
PATIENCE = (0.0, 0.1, 0.2, 0.4, 0.8, 1.5, 3.0)  # waits between tries while Windows holds a file

# On every command, because the user's own configuration stays as it is.
SETTINGS = {
    "core.longpaths": "true",
    "core.quotepath": "false",
    "core.hooksPath": "/dev/null",
    "core.fsmonitor": "false",
    "core.safecrlf": "false",
    "commit.gpgsign": "false",
    "merge.verifySignatures": "false",
    "merge.autoStash": "false",  # it would end up in the user's stash
    "rerere.enabled": "false",
    "submodule.recurse": "false",
    "log.showSignature": "false",
    "gc.auto": "0",
    "maintenance.auto": "false",
    "color.ui": "false",
}
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,99}")
_RUN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*")
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", re.I)
_BUSY = re.compile(r"\.lock'|cannot lock|could not lock|permission denied|unable to (?:create|unlink)|access is denied", re.I)


@dataclass(frozen=True)
class Checkout:
    path: Path
    gitdir: Path
    branch: str


@dataclass(frozen=True)
class Snapshot:
    tree: str
    links: frozenset[str]  # what leads out of the checkout; never part of the tree


@dataclass(frozen=True)
class Change:
    status: str  # A, M, D or T
    oid: str
    mode: str


def _whole(method):
    """One at a time, and to the end: a cancelled build must not leave git half-way."""

    @functools.wraps(method)
    async def run(self, *args, **kwargs):
        async with self._lock:
            return await _to_the_end(method(self, *args, **kwargs))

    return run


async def _to_the_end(work):
    task = asyncio.ensure_future(work)
    cancelled = False
    while not task.done():
        try:
            await asyncio.wait([task])
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        task.exception()  # seen; being cancelled matters more
        raise asyncio.CancelledError
    return task.result()


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _long(path: Path) -> str:
    return f"\\\\?\\{path}" if os.name == "nt" else str(path)


def _escapes(file: str) -> bool:
    """Whether a path could mean something outside the checkout, or git's own files."""
    parts = file.replace("\\", "/").split("/")
    return ":" in parts[0] or any(p in ("", ".", "..") or p.rstrip(". ").lower() in ("", ".git", "git~1") for p in parts)


def _is_odd(file: str) -> bool:
    """Names that do not work, or mean something else, on some system."""
    return _escapes(file) or any(
        re.search(r'[\x00-\x1f\x7f\ufffd\\:*?"<>|]|[. ]$', part) or _RESERVED.fullmatch(part) for part in file.split("/")
    )


def _covers(pattern: list[str], parts: list[str]) -> bool:
    if not pattern:
        return not parts
    if pattern[0] == "**":
        if len(pattern) == 1:
            return bool(parts)
        return any(_covers(pattern[1:], parts[n:]) for n in range(len(parts) + 1))
    # A folder may really be called [id].
    return bool(parts) and (parts[0] == pattern[0] or fnmatchcase(parts[0], pattern[0])) and _covers(pattern[1:], parts[1:])


async def _insist(action: Callable[[], object]) -> bool:
    """Do it as soon as Windows lets us. False if it never did."""
    for wait in PATIENCE:
        await asyncio.sleep(wait)
        try:
            await asyncio.to_thread(action)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            continue
    return False


def _remove_tree(path: Path) -> None:
    """Links inside are removed, never followed."""

    def unlock(remove, name, error):
        if isinstance(error, FileNotFoundError):
            return
        os.chmod(name, stat.S_IWRITE | stat.S_IREAD | (stat.S_IEXEC if os.name != "nt" else 0))
        remove(name)

    shutil.rmtree(_long(path), onexc=unlock)


def _remove_file(path: Path) -> None:
    if path.is_junction():
        os.rmdir(path)
        return
    try:
        os.unlink(_long(path))
    except PermissionError:
        os.chmod(_long(path), stat.S_IWRITE | stat.S_IREAD)
        os.unlink(_long(path))


class WorktreeManager:
    """Implements contracts.Keeper for one build.

    `base` is what the integration branch starts from in an existing repository: a commit, a branch or "HEAD". For a
    new one it is the full sha of the commit that whoever created it stopped at; anything else means nobody has yet.
    "integration" is a valid name for `changed`, `commit`, `diff`, `restore`, `branch` and `close`; closing it at the
    end lets the user check the branch out.
    """

    def __init__(self, root: Path, *, run_id: str, integration_branch: str, base: str, profile: RepoProfile) -> None:
        self.root = Path(root).resolve()
        self.profile = profile
        self.integration = self.root / HOME / INTEGRATION if profile.is_existing_repo else self.root
        self._home = self.root / HOME
        self._run_id = run_id
        self._line = integration_branch
        self._base = base
        self._start = ""  # the commit the integration branch began at
        self._common = self.root / ".git"
        self._program: list[str] | None = None  # looking for it takes as long as running it
        self._settings = dict(SETTINGS)
        self._known: dict[str, Checkout] = {}
        self._merged: tuple[str, str] | None = None  # the integration branch before and after the last merge
        self._untouched = True  # no merge was tried yet, so the newest one was made before the window closed
        self._lock = asyncio.Lock()

    # --- the contract ------------------------------------------------------------------------

    async def prepare(self) -> None:
        if not _RUN.fullmatch(self._run_id):
            raise WorkshopError(f"{self._run_id!r} cannot be the name of a build.")
        await self._prepare()
        if self.profile.is_existing_repo:  # a new one has nothing to set up yet
            await self._set_up(self._known[INTEGRATION])

    async def open(self, name: str, *, fresh: bool = False) -> Path:
        self._check_name(name)
        if name == INTEGRATION:
            raise WorkshopError("The integration checkout is not a part.")
        here = await self._find(name)
        if here and (fresh or not here.path.is_dir() or self._ready(here) is None):
            if not await self._empty(here):
                raise WorkshopError(f"{here.path} is in use by another program. Close that program, then resume the build.")
            await self._forget(name, here)
            here = None
        if not here:
            here = await self._add(name, fresh)
        await self._set_up(here)
        return here.path

    def branch(self, name: str) -> str:
        return self._line if name == INTEGRATION else f"crucible/{self._run_id}/{name}"

    async def changed(self, name: str) -> list[str]:
        start, now = await self._span(name)
        return sorted({*await self._delta(start, now.tree), *now.links})

    def outside(self, files: Sequence[str], globs: Sequence[str]) -> list[str]:
        """Odd names and paths that leave the project are outside whatever the globs say."""
        patterns = [(g.removeprefix("./") + ("**" if g.endswith("/") else "")).split("/") for g in globs]
        return [f for f in files if _is_odd(f) or not any(_covers(p, f.split("/")) for p in patterns)]

    async def restore(self, name: str, files: Sequence[str]) -> None:
        for file in files:
            if _escapes(file):
                raise WorkshopError(f"{file!r} is not a file of this project.")
        start, now = await self._span(name)
        await self._put_back(await self._checkout(name), start, await self._delta(start, now.tree), now.links, only=files)

    @_whole
    async def commit(self, name: str, message: str) -> str | None:
        return await self._commit(await self._checkout(name), message)

    async def diff(self, name: str, limit: int = 60_000) -> str:
        start, now = await self._span(name)
        text = await self._git("diff-tree", "-r", "-p", "--no-ext-diff", "--no-textconv", start, now.tree)
        return text if len(text) <= limit else f"{text[:limit]}\n[cut here: {len(text) - limit} more characters]"

    @_whole
    async def refresh(self, name: str) -> bool:
        here = await self._checkout(name)
        await self._sync(here)
        try:
            await self._git("merge", "-q", "--no-edit", "-m", f"Bring {name} up to date", self._line, at=here)
        except WorkshopError:
            await self._try("merge", "--abort", at=here)
            return False
        return True

    async def merge(self, name: str, message: str) -> tuple[str, int, int]:
        """Work that was not committed yet comes along. Cancelling this means that it did not happen."""
        before = self._merged
        try:
            return await self._merge(name, message)
        except asyncio.CancelledError:
            if self._merged not in (None, before):
                await self.undo_merge()
            raise

    @_whole
    async def undo_merge(self) -> None:
        here, tip = self._known[INTEGRATION], await self._tip(self._line)
        if not self._merged and self._untouched:
            parents = (await self._git("rev-list", "--parents", "-n", "1", tip)).split()[1:]
            if len(parents) == 2 and tip != self._start:
                self._merged = parents[0], tip
        self._untouched = False
        if not self._merged or tip != self._merged[1]:
            raise WorkshopError("There is no merge to take back.")
        before, after = self._merged
        self._mark(here.gitdir, before, after)
        # In a new repository the checkout is the user's folder: what they changed there by hand is not thrown away.
        await self._git("reset", "-q", "--hard" if self.profile.is_existing_repo else "--keep", before, at=here)
        self._unmark(here.gitdir)
        self._merged = None

    async def close(self, name: str) -> None:
        """The branch goes too once it is joined; before that it keeps the committed work. A folder that Windows will
        not let go of stays behind, ignored by git."""
        self._check_name(name)
        here = await self._find(name)
        if not here or here.path == self.root:
            return
        await self._empty(here)
        await self._forget(name, here)

    async def log(self) -> list[str]:
        out = await self._git("log", "--first-parent", "--reverse", "--format=%H %s", f"{self._start}..refs/heads/{self._line}")
        return [f"{line[:10]}{line[line.index(' '):]}" for line in out.splitlines()]

    # --- for the gauntlet --------------------------------------------------------------------

    async def snapshot(self, path: Path) -> Snapshot:
        """The checkout at `path` as it is now, without touching it."""
        return await self._see(await self._at(path))

    async def put_back(self, path: Path, before: Snapshot, keep: Collection[str] = ()) -> list[str]:
        """Undo everything since `before` except in the files of `keep`. Returns what had to be undone."""
        here = await self._at(path)
        now = await self._see(here)
        if now == before:
            return []
        links = now.links - before.links
        delta = await self._delta(before.tree, now.tree)
        files = [f for f in {*delta, *links} if f not in keep]
        await self._put_back(here, before.tree, delta, links, only=files)
        return sorted(files)

    async def name_of(self, path: Path) -> str:
        branch = (await self._at(path)).branch
        return INTEGRATION if branch == self._line else branch.rpartition("/")[2]

    async def save_diff(self, name: str, folder: str, file: str) -> Path:
        """What a part changed, as a patch that `git apply` takes, in .crucible_duels/<folder>/."""
        self._check_name(folder)
        place = self.root / DUELS
        for step in (place, place / folder):
            if _is_link(step):
                raise WorkshopError(f"{step.name} is a link to somewhere else. Remove it and try again.")
            step.mkdir(exist_ok=True)
        start, now = await self._span(name)
        await self._git("diff-tree", "-r", "-p", "--binary", "--no-ext-diff", "--no-textconv",
                        f"--output={place / folder / file}", start, now.tree)
        return place / folder / file

    # --- getting ready -----------------------------------------------------------------------

    @_whole
    async def _prepare(self) -> None:
        resumed = await (self._open_repository() if self.profile.is_existing_repo else self._new_repository())
        if not self._common.is_dir():  # the root is a worktree or a submodule itself
            self._common = (self.root / await self._git("rev-parse", "--git-common-dir")).resolve()
        self._exclude()
        if _is_link(self._home) or (self._home.exists() and not self._home.is_dir()):
            raise WorkshopError(f"{HOME} is a link or a file. Remove it and try again.")
        self._home.mkdir(exist_ok=True)
        ours = f"refs/heads/crucible/{self._run_id}"
        for lock in [*(self._common / ours).glob("*.lock"), self._common / f"refs/heads/{self._line}.lock"]:
            lock.unlink(missing_ok=True)  # ours alone, left by a build that was killed

        if not self.profile.is_existing_repo:
            here = Checkout(self.root, self._common, self._line)
        else:
            found = (await self._listed()).get(self._line) if resumed else None
            if found and not found.is_dir():
                await self._git("worktree", "remove", "--force", "--force", str(found))
                found = None
            if not found:
                found = self._free_place(INTEGRATION)
                await self._git("worktree", "add", "-q", str(found), self._line)
            here = Checkout(found, self._admin(found), self._line)
        self._known[INTEGRATION], self.integration = here, here.path
        await self._recover(here)

    async def _open_repository(self) -> bool:
        """Whether this build had begun already."""
        if not (self.root / ".git").exists():
            raise WorkshopError(f"{self.root} is not a git repository. Go to the top folder of one, or run `git init` "
                                "there and commit your files first.")
        await self._read_settings()
        start = await self._try("rev-parse", "--verify", "-q", "--end-of-options", f"{self._base}^{{commit}}")
        if not start:
            if await self._try("rev-parse", "--verify", "-q", "HEAD^{commit}"):
                raise WorkshopError(f"There is no branch or commit called {self._base!r} here.")
            raise WorkshopError(f"{self.root} has no commits yet. Commit your files first, so there is a place to start.")
        if self._line.startswith("-"):
            raise WorkshopError(f"{self._line!r} cannot be the name of a branch.")
        try:
            await self._begin(start)
            return False
        except WorkshopError:
            if not await self._tip(self._line):
                raise
        await self._claim()
        return True

    async def _new_repository(self) -> bool:
        self.root.mkdir(parents=True, exist_ok=True)
        content = {p.name for p in self.root.iterdir()}
        if ".git" in content:
            await self._read_settings()
            if await self._try("rev-parse", "--verify", "-q", "HEAD"):
                if not await self._tip(self._line):
                    raise WorkshopError(f"{self.root} already holds another repository. Choose another folder.")
                if re.fullmatch(r"[0-9a-f]{40,64}", self._base) and await self._try("merge-base", "--is-ancestor", self._base, self._line) is not None:
                    self._start = self._base
                else:
                    await self._claim()
                return True
        if content - {".git"}:
            raise WorkshopError(f"{self.root} is not empty. Choose a new folder.")
        await self._git("init", "-q")
        await self._read_settings()
        await self._git("symbolic-ref", "HEAD", f"refs/heads/{self._line}")
        empty = await self._git("mktree")
        await self._begin(await self._git("commit-tree", empty, "-m", "Start"))
        return False

    async def _begin(self, commit: str) -> None:
        """Create the integration branch. Its first reflog entry is how a resumed build knows it again."""
        await self._git("update-ref", "--create-reflog", "-m", f"crucible {self._run_id}", f"refs/heads/{self._line}",
                        commit, "", patient=False)
        self._start = commit

    async def _claim(self) -> None:
        entries = (await self._git("log", "-g", "--format=%H %gs", f"refs/heads/{self._line}", "--")).splitlines()
        commit, _, why = (entries or [""])[-1].partition(" ")
        if why != f"crucible {self._run_id}":
            raise WorkshopError(f"The branch {self._line} already exists and is not from this build. Choose another "
                                "name for the branch, or another folder.")
        self._start = commit

    async def _read_settings(self) -> None:
        """Hooks can also live in the configuration, and git may not know who commits here."""
        keys = (await self._git("config", "--list", "--name-only")).splitlines()
        hooks = {key.rpartition(".")[0] for key in keys if key.startswith("hook.") and key.count(".") > 1}
        self._settings |= {f"{hook}.enabled": "false" for hook in hooks}
        if not {"user.name", "user.email"} <= set(keys):
            self._settings |= {"user.name": "CRUCIBLE", "user.email": "crucible@localhost"}

    def _exclude(self) -> None:
        file = self._common / "info" / "exclude"
        file.parent.mkdir(exist_ok=True)
        text = file.read_bytes() if file.exists() else b""
        have = {line.strip() for line in text.splitlines()}
        if missing := [line.encode() for line in IGNORED if line.encode() not in have]:
            gap = b"\n" if text and not text.endswith(b"\n") else b""
            with file.open("ab") as out:
                out.write(gap + b"\n".join(missing) + b"\n")

    def _mark(self, gitdir: Path, back_to: str, incoming: str) -> None:
        """Written before the integration checkout moves, so that dying on the way can be repaired."""
        (gitdir / "crucible-moving").write_text(f"{back_to} {incoming}", "utf-8")

    def _unmark(self, gitdir: Path) -> None:
        (gitdir / "crucible-moving").unlink(missing_ok=True)

    async def _recover(self, here: Checkout) -> None:
        (here.gitdir / "index.lock").unlink(missing_ok=True)
        try:
            back_to, incoming = (here.gitdir / "crucible-moving").read_text("utf-8").split()
        except (FileNotFoundError, ValueError):
            return
        await self._git("reset", "-q", "--hard", back_to, at=here)
        for file, change in (await self._delta(back_to, incoming)).items():
            if change.status == "A" and not self._links_above(here.path, file):
                await _insist(functools.partial(_remove_file, here.path / file))  # written before the index knew it
        self._unmark(here.gitdir)

    # --- worktrees ---------------------------------------------------------------------------

    def _check_name(self, name: str) -> None:
        if not _NAME.fullmatch(name) or _RESERVED.fullmatch(name):
            raise WorkshopError(f"{name!r} cannot be the name of a part. Use small letters, digits and dashes.")

    async def _listed(self) -> dict[str, Path]:
        """Every worktree of ours that git knows: branch -> folder. The user's own are never in here."""
        found = {}
        for block in (await self._git("worktree", "list", "--porcelain")).split("\n\n"):
            facts = dict(line.partition(" ")[::2] for line in block.splitlines())
            path = Path(facts.get("worktree", ""))
            if path.parent == self._home:
                found[facts.get("branch", f"detached {path}").removeprefix("refs/heads/")] = path
        return found

    def _registered(self, path: Path) -> Path | None:
        """The folder in which git keeps its own files about the worktree at `path`."""
        for pointer in (self._common / "worktrees").glob("*/gitdir"):
            target = pointer.parent / pointer.read_text("utf-8").strip()
            if os.path.normcase(os.path.abspath(target.parent)) == os.path.normcase(path):
                return pointer.parent
        return None

    def _admin(self, path: Path) -> Path:
        if found := self._registered(path):
            return found
        raise WorkshopError(f"Git has lost track of {path}. Start the build again.")

    async def _find(self, name: str) -> Checkout | None:
        if name not in self._known:
            path = (await self._listed()).get(self.branch(name))
            if not path:
                return None
            here = Checkout(path, self._admin(path), self.branch(name))
            if path.is_dir():  # an earlier process may have been killed in here
                (here.gitdir / "index.lock").unlink(missing_ok=True)
                if (here.gitdir / "MERGE_HEAD").exists():
                    await self._try("merge", "--abort", at=here)
            self._known[name] = here
        return self._known[name]

    async def _checkout(self, name: str) -> Checkout:
        self._check_name(name)
        if here := await self._find(name):
            return here
        raise WorkshopError(f"There is no worktree for {name}.")

    async def _at(self, path: Path) -> Checkout:
        path = Path(path).resolve()
        for here in self._known.values():
            if here.path == path:
                return here
        prefix = self.branch("")
        for branch, place in (await self._listed()).items():
            if place == path and branch.startswith(prefix):
                return await self._checkout(branch.removeprefix(prefix))
        raise WorkshopError(f"{path} is not a worktree of this build.")

    def _free_place(self, name: str) -> Path:
        """Whatever stands in `name` already, another build's or the user's, stays there."""
        for n in itertools.count(1):
            path = self._home / (name if n == 1 else f"{name}-{n}")
            if not os.path.lexists(path) and not self._registered(path):
                return path

    @_whole
    async def _add(self, name: str, fresh: bool) -> Checkout:
        path, branch = self._free_place(name), self.branch(name)
        if not fresh and await self._tip(branch):
            await self._git("worktree", "add", "-q", str(path), branch)
        else:
            await self._git("worktree", "add", "-q", "--no-track", "-B", branch, str(path),
                            f"refs/heads/{self._line}")
        self._known[name] = Checkout(path, self._admin(path), branch)
        return self._known[name]

    async def _empty(self, here: Checkout) -> bool:
        """Delete the folder, outside the lock: with a .venv in it this takes a while."""
        if here.path.parent != self._home or _is_link(here.path) or _is_link(self._home):
            raise WorkshopError(f"{here.path} is not a folder this build made, so it stays.")
        with contextlib.suppress(FileNotFoundError):
            if (here.gitdir / "locked").read_text("utf-8").strip() != "initializing":  # git's own word while adding
                raise WorkshopError(f"{here.path} is locked. Run `git worktree unlock` on it first.")
        (here.gitdir / "crucible-ready").unlink(missing_ok=True)  # a half-deleted folder must not be taken for a good one
        return await _to_the_end(_insist(functools.partial(_remove_tree, here.path)))

    @_whole
    async def _forget(self, name: str, here: Checkout) -> None:
        self._known.pop(name, None)
        if await self._try("worktree", "remove", "--force", "--force", str(here.path)) is None:
            await _insist(functools.partial(_remove_tree, here.gitdir))  # half a folder is left, which git will not have
        tip = await self._tip(here.branch)
        if name != INTEGRATION and tip and await self._try("merge-base", "--is-ancestor", tip, self._line) is not None:
            await self._git("update-ref", "-d", f"refs/heads/{here.branch}", tip)  # `git branch -d` rewrites the config

    # --- setting up --------------------------------------------------------------------------

    def _ready(self, here: Checkout) -> dict | None:
        try:
            return json.loads((here.gitdir / "crucible-ready").read_text("utf-8"))
        except (FileNotFoundError, ValueError):
            return None

    async def _set_up(self, here: Checkout) -> None:
        """What the setup leaves behind (a lock file, say) is remembered, so that it is nobody's change."""
        ready, command = self._ready(here), self.profile.setup_command
        if ready and ready["command"] == command:
            return
        left = ready["left"] if ready else {}
        if command:
            before = await self._see(here)
            ran = await run_command(command, here.path, SETUP_SECONDS)
            if ran.exit_code:
                words = "\n".join((ran.stderr.strip() or ran.stdout.strip()).splitlines()[-8:])
                raise WorkshopError(f"Setting up the project failed (`{' '.join(command)}`): {words}")
            now = await self._see(here)
            delta = await self._delta(before.tree, now.tree)
            await self._put_back(here, before.tree, delta, frozenset(),
                                 only=[f for f, c in delta.items() if c.status != "A"])
            left |= {f: c.oid for f, c in delta.items() if c.status == "A"}
        (here.gitdir / "crucible-ready").write_text(json.dumps({"command": command, "left": left}), "utf-8")

    # --- trees -------------------------------------------------------------------------------

    async def _tip(self, branch: str) -> str | None:
        return await self._try("rev-parse", "--verify", "-q", f"refs/heads/{branch}^{{commit}}")

    async def _span(self, name: str) -> tuple[str, Snapshot]:
        """Where the branch began, and what is there now. A closed part is what it had committed."""
        self._check_name(name)
        branch = self.branch(name)
        here = await self._find(name)
        find_start = self._try("merge-base", f"refs/heads/{self._line}", f"refs/heads/{branch}")
        if here:
            start, now = await asyncio.gather(find_start, self._see(here))
        else:
            start, now = await find_start, Snapshot(f"refs/heads/{branch}", frozenset())
        if not start:
            raise WorkshopError(f"There is no worktree for {name}.")
        return start, now

    async def _see(self, here: Checkout) -> Snapshot:
        """The checkout as a tree, through an index of our own; the real one stays as it is."""
        index = here.gitdir / f"crucible-index-{uuid.uuid4().hex}"  # next to the real one, which may be a split one
        tip = f"refs/heads/{here.branch}"
        try:
            if (here.gitdir / "index").exists():
                shutil.copy2(here.gitdir / "index", index)  # with its time, or git misses edits of the same moment
            # A file called nul is what `> nul` leaves on Windows; git cannot read it.
            nul = [":(exclude,icase,glob)**/nul"] if os.name == "nt" else []
            await self._git("add", "-A", "--", ".", *nul, at=here, index=index)
            entries = _changes(await self._git("diff-index", "--cached", "--raw", "--no-renames", "--no-abbrev", "-z", tip,
                                               at=here, index=index))
            left = (self._ready(here) or {"left": {}})["left"]
            links, drop = set(), []
            for file, change in entries.items():
                if change.status == "D":
                    continue
                if above := self._links_above(here.path, file, leading_out=change.mode == "120000"):
                    links.add(above)
                    drop.append(file)
                elif left.get(file) == change.oid:
                    drop.append(file)
            if drop:
                await self._git("update-index", "--force-remove", "-z", "--stdin", at=here, index=index,
                                stdin="".join(f"{f}\0" for f in drop))
            return Snapshot(await self._git("write-tree", at=here, index=index), frozenset(links))
        finally:
            for file in (index, index.with_name(f"{index.name}.lock")):
                file.unlink(missing_ok=True)

    @staticmethod
    def _links_above(root: Path, file: str, leading_out: bool = False) -> str | None:
        """The link that `file` is reached through; or `file` itself if it is a link out of the checkout."""
        for parent in reversed(PurePosixPath(file).parents[:-1]):
            if _is_link(root / parent):
                return parent.as_posix()
        if leading_out and not (root / file).resolve().is_relative_to(root):
            return file
        return None

    async def _delta(self, before: str, after: str) -> dict[str, Change]:
        return _changes(await self._git("diff-tree", "-r", "--raw", "--no-renames", "--no-abbrev", "-z", before, after))

    async def _put_back(
        self, here: Checkout, tree: str, delta: dict[str, Change], links: Collection[str], only: Collection[str]
    ) -> None:
        """Bring the files of `only` back to `tree`; `delta` leads from there to what is on disk now."""
        delta = {f: c for f, c in delta.items() if f in only}
        gone = [f for f, c in delta.items() if c.status == "A"]
        back = [f for f in delta if f not in gone]
        links = {f for f in only if f in links} | {a for f in back if (a := self._links_above(here.path, f))}
        for file in [*links, *gone]:
            if not await _insist(functools.partial(_remove_file, here.path / file)):
                raise WorkshopError(f"{file} is in use by another program, so it could not be removed.")
            for parent in PurePosixPath(file).parents[:-1]:
                try:
                    os.rmdir(here.path / parent)
                except OSError:  # not empty
                    break
        if back:
            index = here.gitdir / f"crucible-index-{uuid.uuid4().hex}"
            try:
                await self._git("read-tree", tree, at=here, index=index)
                await self._git("checkout-index", "-f", "-z", "--stdin", at=here, index=index,
                                stdin="".join(f"{f}\0" for f in back))
            finally:
                index.unlink(missing_ok=True)

    async def _sync(self, here: Checkout) -> None:
        """HEAD and index of a worktree follow its branch, whatever a model did with them. No file is touched."""
        if (here.gitdir / "HEAD").read_text("utf-8").strip() != f"ref: refs/heads/{here.branch}":
            await self._git("symbolic-ref", "HEAD", f"refs/heads/{here.branch}", at=here)
        await self._git("reset", "-q", at=here)

    async def _commit(self, here: Checkout, message: str) -> str | None:
        ref = f"refs/heads/{here.branch}"
        tips, now = await asyncio.gather(self._git("rev-parse", ref, f"{ref}^{{tree}}"), self._see(here))
        tip, tree = tips.splitlines()
        if now.tree == tree:
            return None
        sha = await self._git("commit-tree", now.tree, "-p", tip, "-m", message)
        await self._git("update-ref", "-m", "commit: crucible", ref, sha, tip)
        await self._sync(here)
        return sha[:10]

    @_whole
    async def _merge(self, name: str, message: str) -> tuple[str, int, int]:
        part, here = await self._find(name), self._known[INTEGRATION]
        self._untouched = False
        if part:
            await self._commit(part, message)
        tips = await self._try("rev-parse", f"refs/heads/{self.branch(name)}", f"refs/heads/{self._line}")
        if not tips:
            raise WorkshopError(f"There is nothing to join for {name}.")
        tip, before = tips.splitlines()
        self._mark(here.gitdir, before, tip)
        try:
            await self._git("merge", "-q", "--no-ff", "--no-edit", "-m", message, tip, at=here)
        except WorkshopError as e:
            files = await self._try("diff", "--name-only", "--diff-filter=U", at=here)
            await self._try("merge", "--abort", at=here)
            if files:
                raise WorkshopError(f"{name} and work that was joined before it change the same lines in "
                                    f"{', '.join(files.splitlines())}.") from e
            raise
        finally:
            self._unmark(here.gitdir)
        after = await self._tip(self._line)
        if after == before:  # nothing in it; and nothing for undo_merge to take back
            self._merged = None
            return after[:10], 0, 0
        self._merged = (before, after)
        stat_line = await self._git("diff-tree", "-r", "--shortstat", before, after)
        more, less = (int(m[1]) if (m := re.search(rf"(\d+) {word}", stat_line)) else 0 for word in ("insert", "delet"))
        return after[:10], more, less

    # --- git ---------------------------------------------------------------------------------

    async def _try(self, *args: str, at: Checkout | None = None) -> str | None:
        """None where git says no."""
        try:
            return await self._git(*args, at=at, patient=False)
        except WorkshopError:
            return None

    async def _git(
        self, *args: str, at: Checkout | None = None, index: Path | None = None, stdin: str = "", patient: bool = True
    ) -> str:
        """Run one command in the repository, or in the worktree `at`. Raises WorkshopError."""
        self._program = self._program or resolve_command("git")
        if not self._program:
            raise WorkshopError("`git` was not found. Install it from https://git-scm.com and try again.")
        command = [*self._program, *(x for key, value in self._settings.items() for x in ("-c", f"{key}={value}"))]
        if at:
            command += [f"--git-dir={at.gitdir}", f"--work-tree={at.path}"]
        env = {k: v for k, v in child_env().items()
               if not k.upper().startswith("GIT_") or k.upper().startswith(("GIT_CONFIG_", "GIT_AUTHOR_", "GIT_COMMITTER_"))}
        env |= {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_OPTIONAL_LOCKS": "0", "GIT_EDITOR": "true",
                "LC_ALL": "C"}
        if index:
            env["GIT_INDEX_FILE"] = str(index)
        run = functools.partial(
            subprocess.run, [*command, *args], input=stdin.encode(), capture_output=True, env=env,
            cwd=at.path if at else self.root, timeout=GIT_SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        for wait in (*PATIENCE[1:], None):
            try:
                done = await _to_the_end(asyncio.to_thread(run))
            except subprocess.TimeoutExpired as e:
                raise WorkshopError(f"`git {args[0]}` did not finish in {GIT_SECONDS // 60} minutes.") from e
            except OSError as e:
                raise WorkshopError(f"Git could not be started: {e}") from e
            out, err = (stream.decode("utf-8", "replace").rstrip("\n") for stream in (done.stdout, done.stderr))
            if done.returncode == 0:
                return out
            if wait is None or not patient or not _BUSY.search(err):
                break
            await asyncio.sleep(wait)  # the user's own git, or a virus scanner
        raise WorkshopError(f"`git {args[0]}` failed: {(err or out or f'exit code {done.returncode}')[-600:]}")


def _changes(raw: str) -> dict[str, Change]:
    """From git's --raw -z: ":100644 100644 <oid> <oid> M", then the path."""
    fields = raw.split("\0")
    found = {}
    for meta, file in zip(fields[::2], fields[1::2], strict=False):
        _, mode, _, oid, status = meta.split(" ")
        found[file] = Change(status[0], oid, mode)
    return found
