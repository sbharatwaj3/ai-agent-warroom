"""Who is free, who is resting, who is out. One per build."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Collection, Sequence
from datetime import datetime

from crucible.contracts import (
    AGENT_NAMES,
    AgentId,
    Emit,
    ProviderQuotaState,
    ProviderQuotaStatus,
    WorkshopError,
    WorkspaceTurnResult,
)

BACKOFF_MINUTES = (5, 15, 45)  # when a CLI does not say how long, one step more each time in a row
LONGEST_NAP = 30.0  # seconds; a laptop that was asleep must not oversleep its own timer
_RESTING, _OFFLINE = ProviderQuotaStatus.COOLDOWN, ProviderQuotaStatus.OFFLINE


class QuotaManager:
    """Implements `contracts.Quota`."""

    def __init__(self, seats: Sequence[AgentId], clock: Callable[[], float] = time.time, emit: Emit | None = None):
        """`clock` gives seconds since the epoch. `emit` receives `provider_cooldown`."""
        self._states = {agent: ProviderQuotaState(agent=agent) for agent in seats}
        self._clock, self._emit = clock, emit or (lambda *a, **kw: None)
        self._held: set[AgentId] = set()
        self._strikes = dict.fromkeys(seats, 0)
        self._changed = asyncio.Event()
        self._waiting = 0
        self._timer: asyncio.TimerHandle | None = None

    async def borrow(self, prefer: Sequence[AgentId], avoid: Collection[AgentId] = ()) -> AgentId:
        """See `contracts.Quota`. A busy seat of another family is waited for rather than asking a seat of the
        family in `avoid`; a resting one is not."""
        self._waiting += 1
        try:
            while True:
                self._refresh()
                pool = self._pool(avoid)
                order = [a for a in prefer if a in pool] + pool
                if free := next((a for a in order if self._states[a].status is ProviderQuotaStatus.HEALTHY), None):
                    self._held.add(free)
                    self._states[free].status = ProviderQuotaStatus.BUSY
                    return free
                self._arm()
                await self._changed.wait()
        finally:
            self._waiting -= 1
            self._arm()

    def _pool(self, avoid: Collection[AgentId]) -> list[AgentId]:
        """Who may be asked, now or later."""
        alive = [a for a, s in self._states.items() if a not in avoid and s.status is not _OFFLINE]
        if not alive:
            raise WorkshopError("No model is left that could do this. Run `warroom doctor` to see why, "
                                "then `warroom resume latest`.")
        families = {a.family for a in avoid}
        others = [a for a in alive if a.family not in families]
        return others if any(self._states[a].status is not _RESTING for a in others) else alive

    def give_back(self, agent: AgentId) -> None:
        self._held.discard(agent)
        if self._states[agent].status is ProviderQuotaStatus.BUSY:
            self._states[agent].status = ProviderQuotaStatus.HEALTHY
        self._refresh()
        self._wake()

    def note(self, result: WorkspaceTurnResult) -> bool:
        self._refresh()
        agent, state = result.agent, self._states[result.agent]
        state.last_error = result.error_message
        if result.ok:
            self._strikes[agent] = 0
        if result.ok or not (result.rate_limited or result.auth_error) or state.status in (_RESTING, _OFFLINE):
            return False
        name = AGENT_NAMES[agent]
        if result.auth_error:
            state.status = _OFFLINE
            reason = result.error_message or "not signed in"
            self._tell(state, reason, f"{name} cannot work: {reason}")
        else:
            state.status, state.cooldown_until_ms = _RESTING, self._rest_until(agent, result.retry_at_ms)
            until = datetime.fromtimestamp(state.cooldown_until_ms / 1000)
            when = until.strftime("%H:%M" if state.cooldown_until_ms - self._now() < 20 * 3_600_000 else "%a %H:%M")
            self._tell(state, "has used up its limit for now", f"{name} has used up its limit and rests until {when}")
        self._wake()
        return True

    def _rest_until(self, agent: AgentId, promised: int | None) -> int:
        strikes = self._strikes[agent]
        self._strikes[agent] += 1
        guess = self._now() + BACKOFF_MINUTES[min(strikes, len(BACKOFF_MINUTES) - 1)] * 60_000
        if not promised or promised <= self._now():
            return guess
        return max(promised, guess) if strikes else promised  # it has been wrong before

    def credit(self, agent: AgentId, *, tasks: int = 0, kills: int = 0, duels: int = 0) -> None:
        state = self._states[agent]
        state.tasks_completed += tasks
        state.gauntlet_kills_proven += kills
        state.duels_won += duels

    def states(self) -> list[ProviderQuotaState]:
        self._refresh()
        return [state.model_copy() for state in self._states.values()]

    def _now(self) -> int:
        return round(self._clock() * 1000)

    def _refresh(self) -> None:
        """Bring back whoever has rested long enough."""
        for agent, state in self._states.items():
            if state.status is _RESTING and state.cooldown_until_ms <= self._now():
                state.status = ProviderQuotaStatus.BUSY if agent in self._held else ProviderQuotaStatus.HEALTHY
                state.cooldown_until_ms = 0
                self._tell(state, "", f"{AGENT_NAMES[agent]} is back", back=True)
                self._wake()

    def _tell(self, state: ProviderQuotaState, reason: str, summary: str, back: bool = False) -> None:
        status = ProviderQuotaStatus.HEALTHY if back else state.status
        self._emit("provider_cooldown", agent=state.agent, summary=summary, payload={
            "status": status.value, "until_ms": state.cooldown_until_ms, "reason": reason,
            "moved_to": None,  # not known yet: the next `borrow` decides, and `node_status` says who it was
        })

    def _wake(self) -> None:
        self._changed.set()
        self._changed = asyncio.Event()
        self._arm()

    def _arm(self) -> None:
        """Look again when the next rest ends, for as long as a build is going on. Otherwise no timer is left."""
        if self._timer:
            self._timer.cancel()
            self._timer = None
        ends = [s.cooldown_until_ms for s in self._states.values() if s.status is _RESTING]
        if ends and (self._waiting or self._held):
            wait = min(max((min(ends) - self._now()) / 1000, 0.01), LONGEST_NAP)
            self._timer = asyncio.get_running_loop().call_later(wait, self._ring)

    def _ring(self) -> None:
        self._timer = None
        self._refresh()
        self._arm()
