"""Plays a stored run back through the same event callback a live run uses."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from crucible.contracts import ArenaEvent, ArenaMode, EventCallback, RoundKind

from .store import Store

MAX_GAP_SECONDS = 2.5
_TICK = 0.05  # how quickly pause, speed and jump take effect


class ReplaySession:
    def __init__(
        self,
        store: Store,
        run_id: str,
        *,
        speed: float = 4.0,
        mode: ArenaMode | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.run_id = store.resolve_run_id(run_id)
        self._events = store.load_events(self.run_id)
        self.mode = mode or next(r.mode for r in store.list_runs() if r.run_id == self.run_id)
        self.paused = False
        self.set_speed(speed)
        self._sleep = sleep
        self._wake = asyncio.Event()
        self._jump_target: int | None = None
        self._ended = False

    @property
    def replay(self) -> ReplaySession:
        return self

    @property
    def events(self) -> list[ArenaEvent]:
        """All of it at once, for whoever only wants the end."""
        return list(self._events)

    def toggle_pause(self) -> None:
        self.paused = not self.paused
        self._wake.set()

    def set_speed(self, speed: float) -> None:
        self.speed = min(max(speed, 1.0), 10.0)

    def jump_to_round(self, kind: RoundKind) -> None:
        """Going back replays from the first event, whose run_started resets the UI. Once the replay has
        ended this does nothing; `run` plays it again."""
        if self._ended:
            return
        for index, event in enumerate(self._events):
            if event.event_type == "round_started" and event.round_kind == kind:
                self._jump_target = index
                self._wake.set()
                return

    async def inject_directive(self, text: str, hard_steer: bool) -> None:
        """A recording cannot be steered."""

    async def run(self, on_event: EventCallback) -> None:
        self._ended = False
        index = 0
        while index < len(self._events):
            await self._wait_until_due(index)
            if self._jump_target is not None and self._jump_target < index:
                index = 0
            if index == self._jump_target:
                self._jump_target = None
            await on_event(self._events[index])
            index += 1
            if index == len(self._events) and self._jump_target is not None:  # asked for during the last event
                index = 0
        self._ended = True

    async def _wait_until_due(self, index: int) -> None:
        elapsed_ms = self._events[index].timestamp_ms - self._events[max(index - 1, 0)].timestamp_ms
        left = min(elapsed_ms / 1000, MAX_GAP_SECONDS)
        while self._jump_target is None:
            if self.paused:
                self._wake.clear()
                await self._wake.wait()
            elif left > 0:
                step = min(left, _TICK * self.speed)
                await self._sleep(step / self.speed)
                left -= step
            else:
                return
