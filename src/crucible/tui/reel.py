"""The highlight reel: the events this app has just seen, played again behind the RunSession face."""

from __future__ import annotations

import asyncio

from crucible.contracts import ArenaEvent, ArenaMode, EventCallback, RoundKind

LONGEST_GAP_MS = 2500
STEP = 0.05


class Reel:
    def __init__(self, events: list[ArenaEvent], mode: ArenaMode, speed: float = 4.0):
        self.mode, self.speed, self.paused = mode, speed, False
        self.replay = self
        self._events, self._at, self._skip_to = events, 0, 0

    async def run(self, on_event: EventCallback) -> None:
        last, wait = 0, 0.0
        for i, event in enumerate(self._events):
            self._at = i
            wait += min(event.timestamp_ms - last, LONGEST_GAP_MS) / 1000
            last = event.timestamp_ms
            while self._at >= self._skip_to and (wait > 0 or self.paused):
                await asyncio.sleep(STEP)
                if not self.paused:
                    wait -= STEP * self.speed
            if wait < -STEP * self.speed or i < self._skip_to:
                wait = 0.0  # only one step of overshoot is owed
            await on_event(event)

    async def inject_directive(self, text: str, hard_steer: bool) -> None:
        """A recording cannot be steered."""

    def toggle_pause(self) -> None:
        self.paused = not self.paused

    def set_speed(self, speed: float) -> None:
        self.speed = max(1.0, min(10.0, speed))

    def jump_to_round(self, kind: RoundKind) -> None:
        for i, event in enumerate(self._events):
            if i > self._at and event.event_type == "round_started" and event.round_kind is kind:
                self._skip_to = i
                return
