"""Seams inside the second act, so that its pieces can be built and tested apart. FROZEN after v2's Wave 0."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from .foundry import (
    DuelOutcome,
    GauntletVerdict,
    ProofFailure,
    ProviderQuotaState,
    RepoProfile,
    WorkspaceTurnResult,
    WorktreeTask,
)
from .interfaces import AgentProvider, RunSession
from .models import AgentId, UserDirective

# emit(event_type, agent=..., node_id=..., summary=..., payload=...): synchronous, in order, never raises.
Emit = Callable[..., None]


class WorkshopError(RuntimeError):
    """Git or the toolchain refused. str(e) is shown to the user and says what to do."""


class Keeper(Protocol):
    """The only thing that runs git. One per build. Safe to call from tasks running side by side."""

    root: Path  # the user's repository, or the new one
    integration: Path  # a checkout of the integration branch; for `feat` a worktree, never the user's own

    async def prepare(self) -> None:
        """Excludes, integration branch and checkout. Calling it again on a half-finished build picks it up."""
        ...

    async def open(self, name: str, *, fresh: bool = False) -> Path:
        """A set-up worktree on its own branch from the integration tip. An existing one is returned as it is,
        unless `fresh`, which starts it over."""
        ...

    def branch(self, name: str) -> str: ...

    async def changed(self, name: str) -> list[str]:
        """POSIX paths that differ from where the branch began: committed, uncommitted and untracked."""
        ...

    def outside(self, files: Sequence[str], globs: Sequence[str]) -> list[str]:
        """The files no glob covers."""
        ...

    async def restore(self, name: str, files: Sequence[str]) -> None:
        """Put these files back to where the branch began, deleting those that did not exist."""
        ...

    async def commit(self, name: str, message: str) -> str | None:
        """Commit everything in the worktree. The new sha, or None if there was nothing."""
        ...

    async def diff(self, name: str, limit: int = 60_000) -> str: ...

    async def refresh(self, name: str) -> bool:
        """Bring the integration tip into the branch. False if it did not go in cleanly (then nothing changed)."""
        ...

    async def merge(self, name: str, message: str) -> tuple[str, int, int]:
        """Into the integration branch: (sha, insertions, deletions). Raises WorkshopError on a conflict."""
        ...

    async def undo_merge(self) -> None:
        """Take back the last `merge`."""
        ...

    async def close(self, name: str) -> None: ...

    async def log(self) -> list[str]:
        """"sha subject" of what this build added, oldest first."""
        ...


class Checker(Protocol):
    """Runs tests and believes only exit codes."""

    async def own_tests(self, path: Path, profile: RepoProfile) -> tuple[int, ProofFailure | None]:
        """(tests passed, what failed). The project's whole suite in one checkout."""
        ...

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
        """One hostile review. The second value is the reviewer's own turn: if it is not ok (a rate limit, say)
        the verdict means nothing and somebody else should be asked."""
        ...

    async def duel(
        self,
        task: WorktreeTask,
        profile: RepoProfile,
        contestants: Mapping[AgentId, AgentProvider],
        *,
        directives: Sequence[UserDirective],
        emit: Emit,
    ) -> DuelOutcome:
        """Raises WorkshopError if fewer than one contestant produced anything that runs."""
        ...


class Quota(Protocol):
    """Who is free, who is resting. Seats work on one thing at a time."""

    async def borrow(self, prefer: Sequence[AgentId], avoid: Collection[AgentId] = ()) -> AgentId:
        """Wait for a seat and take it: the first of `prefer` that is healthy, else any healthy one, but nobody in
        `avoid` and no other seat of their family while another family is healthy. Seats in `avoid` are never
        returned. Waits out cooldowns; raises WorkshopError if nobody can ever come (all offline)."""
        ...

    def give_back(self, agent: AgentId) -> None: ...

    def note(self, result: WorkspaceTurnResult) -> bool:
        """Learn from how a turn ended. True if the seat has just gone into cooldown or offline."""
        ...

    def credit(self, agent: AgentId, *, tasks: int = 0, kills: int = 0, duels: int = 0) -> None: ...

    def states(self) -> list[ProviderQuotaState]: ...


class BuildSession(RunSession, Protocol):
    """What the TUI drives in the second act. `replay` is None; a recording is a ReplaySession."""

    async def decide(self, decision: Any) -> None:
        """Answer the launch gate with a GateDecision. Ignored when no gate is open."""
        ...
