"""The user's directives and the one signal that can interrupt a round.

Every method except `play` is synchronous, so a directive can never land halfway through a decision:
it is either in the prompts of the attempt that starts next, or it is reported as too late.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from enum import Enum, auto
from typing import TypeVar

from crucible.contracts import RoundKind, UserDirective

T = TypeVar("T")


class Reach(Enum):
    RESTARTS_ROUND = auto()
    NEXT_ROUND = auto()
    TOO_LATE = auto()


class Steering:
    def __init__(self) -> None:
        self.directives: list[UserDirective] = []
        self._count = 0
        self._open = True
        # Present while a round's calls are in flight. Set means: this attempt is over, ignore it.
        self._attempt: asyncio.Event | None = None

    def add(self, text: str, hard: bool, kind: RoundKind, timestamp_ms: int) -> tuple[UserDirective, Reach]:
        self._count += 1
        directive = UserDirective(
            id=self._count, text=text, hard_steer=hard, injected_at_round=kind, timestamp_ms=timestamp_ms
        )
        restarts = self._attempt is not None and (hard or self._attempt.is_set())
        if not self._open and not restarts:
            return directive, Reach.TOO_LATE
        self.directives.append(directive)
        if not restarts:
            return directive, Reach.NEXT_ROUND
        self._attempt.set()
        return directive, Reach.RESTARTS_ROUND

    def close(self) -> None:
        self._open = False
        self._attempt = None

    async def play(
        self,
        announce: Callable[[bool], None],
        work: Callable[[list[UserDirective], asyncio.Event], Awaitable[T]],
        *,
        last_round: bool = False,
    ) -> T:
        """Run a round's work, again from the top each time a hard steer interrupts it."""
        restart = False
        while True:
            announce(restart)
            attempt = self._attempt = asyncio.Event()
            if last_round:
                self._open = False
            task = asyncio.ensure_future(work(list(self.directives), attempt))
            steered = asyncio.ensure_future(attempt.wait())
            restart = False
            try:
                await asyncio.wait({task, steered}, return_when=asyncio.FIRST_COMPLETED)
                restart = attempt.is_set()
            finally:
                if not restart:
                    self._attempt = None
                attempt.set()
                await cancel_and_wait(task, steered)
            if not restart:
                return task.result()


async def cancel_and_wait(*tasks: asyncio.Future) -> None:
    """Cancel each task once and see it finish, even if we are cancelled meanwhile: a provider that is
    killing its process tree must not be interrupted a second time."""
    for task in tasks:
        task.cancel()
    interrupted: asyncio.CancelledError | None = None
    while pending := [task for task in tasks if not task.done()]:
        try:
            await asyncio.wait(pending)
        except asyncio.CancelledError as error:
            interrupted = error
    for task in tasks:
        if not task.cancelled():
            task.exception()  # marks it retrieved
    if interrupted:
        raise interrupted
