"""The one ordered path for events, and the filter that keeps live text from unmasking a concept."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from typing import Any

from pydantic import BaseModel

from crucible.contracts import (
    GREEK_SLOTS,
    AgentId,
    AgentVisualState,
    ArenaEvent,
    DivergeResponse,
    EventCallback,
    EventType,
    MutateKillResponse,
    RoundKind,
)

from .store import Store

log = logging.getLogger(__name__)


class EventStream:
    """`emit` stamps, stores and queues in one synchronous step, so order needs no lock and nothing the UI
    does (being slow, raising, sending a directive from inside its callback) can touch the record."""

    def __init__(self, store: Store, run_id: str, on_event: EventCallback) -> None:
        self._store = store
        self._run_id = run_id
        self._on_event = on_event
        self._queue: asyncio.Queue[ArenaEvent | None] = asyncio.Queue()
        self._started = time.monotonic()
        self._seq = 0
        self._ui_failed = False

    def now_ms(self) -> int:
        return int((time.monotonic() - self._started) * 1000)

    def emit(self, event_type: EventType, **fields: Any) -> None:
        event = self._stamp(event_type, fields)
        try:
            self._store.append_event(self._run_id, event)
        except sqlite3.Error as error:  # the store keeps it pending and tries again with the next one
            log.warning("could not save an event yet: %s", error)
        self._queue.put_nowait(event)

    def close(self) -> None:
        self._queue.put_nowait(None)

    async def deliver(self) -> None:
        """Hand queued events to the UI until `close`."""
        while event := await self._queue.get():
            await self._send(event)

    async def send_unrecorded(self, event_type: EventType, **fields: Any) -> None:
        """For the UI only, once the record is closed."""
        await self._send(self._stamp(event_type, fields))

    def _stamp(self, event_type: EventType, fields: dict[str, Any]) -> ArenaEvent:
        self._seq += 1
        return ArenaEvent(seq=self._seq, timestamp_ms=self.now_ms(), event_type=event_type, **fields)

    async def _send(self, event: ArenaEvent) -> None:
        try:
            await self._on_event(event)
        except Exception:
            if not self._ui_failed:
                log.exception("the event callback failed; the run goes on and is still recorded")
            self._ui_failed = True


class AgentFeed:
    """One agent's events during one attempt at a round.

    Rounds 1 and 3 are about the agent's own concepts, and a new codename is unknown until its answer
    arrives. So streamed text waits for the answer there, and whatever quotes a codename or slot is dropped.
    The final round is mostly played by the champion's author, so nothing individual is shown at all.

    shortcut: a round 1 web search that quotes a codename still shows live, because the name is not known
    yet; hold searches back too if that ever spoils a run.
    """

    def __init__(
        self, stream: EventStream, agent: AgentId, kind: RoundKind, attempt: asyncio.Event, codenames: list[str]
    ) -> None:
        self._stream = stream
        self._agent = agent
        self._kind = kind
        self._attempt = attempt
        self._codenames = list(codenames)
        self._own_concepts = kind in (RoundKind.DIVERGE, RoundKind.MUTATE_OR_KILL)
        self._held: list[str] = []

    async def __call__(self, event: ArenaEvent) -> None:
        """The provider's callback. Starting and finishing a turn is the engine's to announce."""
        text = f"{event.summary} {event.detail} {event.url_or_query or ''}"
        if event.event_type == "agent_stream_chunk":
            if self._own_concepts:
                self._held.append(event.detail)
            else:
                self.emit("agent_stream_chunk", detail=event.detail)
        elif event.event_type == "web_search" and not self.is_telling(text):
            kind = event.payload.get("kind", "search")
            self.emit("web_search", summary=event.summary, url_or_query=event.url_or_query, payload={"kind": kind})
        elif event.event_type == "agent_state" and event.visual_state not in (
            AgentVisualState.IDLE,
            AgentVisualState.DONE,
            AgentVisualState.ERROR,
        ):
            safe = {} if self.is_telling(text) else {"summary": event.summary, "detail": event.detail}
            self.emit("agent_state", visual_state=event.visual_state, **safe)

    def emit(self, event_type: EventType, **fields: Any) -> None:
        if not self._attempt.is_set() and self._kind != RoundKind.SYNTHESIS:
            self._stream.emit(event_type, agent=self._agent, round_kind=self._kind, **fields)

    def is_telling(self, text: str) -> bool:
        """Whether this text would tie the agent to one of its own concepts."""
        return self._own_concepts and bool(_quoting([text], self._codenames))

    def learn(self, answer: BaseModel) -> None:
        if isinstance(answer, DivergeResponse):
            self._codenames += [c.codename for c in answer.concepts]
        elif isinstance(answer, MutateKillResponse):
            self._codenames.append(answer.survivor.codename)

    def release(self) -> None:
        telling = _quoting(self._held, self._codenames)
        for index, text in enumerate(self._held):
            if index not in telling:
                self.emit("agent_stream_chunk", detail=text)
        self._held.clear()


def _quoting(chunks: list[str], codenames: list[str]) -> set[int]:
    """Indexes of chunks that quote a slot or a codename, also one split over several chunks.
    Case, spaces and punctuation are ignored."""
    telling = {i for i, chunk in enumerate(chunks) if any(slot in chunk for slot in GREEK_SLOTS)}
    letters = [(char, i) for i, chunk in enumerate(chunks) for char in _squash(chunk)]
    text = "".join(char for char, _ in letters)
    for name in filter(None, map(_squash, codenames)):
        start = text.find(name)
        while start >= 0:
            telling.update(i for _, i in letters[start : start + len(name)])
            start = text.find(name, start + 1)
    return telling


def _squash(text: str) -> str:
    return "".join(char for char in text.casefold() if char.isalnum())
