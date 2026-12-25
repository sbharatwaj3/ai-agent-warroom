"""The one ordered path for events, and the filter that keeps live text from unmasking a concept."""

from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
import time
from collections.abc import Callable
from typing import Any

from crucible.contracts import (
    GREEK_SLOTS,
    AgentId,
    ArenaEvent,
    EventCallback,
    EventType,
    RoundKind,
)

from .staging import WORKING, status
from .store import Store

log = logging.getLogger(__name__)
_MODEL_NAME = re.compile(r"claude|anthropic|gemini|google|antigravity|gpt|openai|codex|\bagy\b", re.I)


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
        self._delivering = False
        self.events: list[ArenaEvent] = []  # the record, whatever state the store is in

    def now_ms(self) -> int:
        return int((time.monotonic() - self._started) * 1000)

    def emit(self, event_type: EventType, **fields: Any) -> None:
        event = self._stamp(event_type, fields)
        self.events.append(event)
        try:
            self._store.append_event(self._run_id, event)
        except sqlite3.Error as error:  # the store keeps it pending and tries again with the next one
            log.warning("could not save an event yet: %s", error)
        self._queue.put_nowait(event)

    def close(self) -> None:
        self._queue.put_nowait(None)

    async def deliver(self) -> None:
        """Hand queued events to the UI until it has caught up after `close`."""
        self._delivering = True
        try:
            while (event := await self._queue.get()) or not self._queue.empty():
                if event:
                    await self._send(event)
        finally:
            self._delivering = False

    async def send_unrecorded(self, event_type: EventType, **fields: Any) -> None:
        """For the UI only, once the record is closed. Still waits behind anything not delivered yet."""
        event = self._stamp(event_type, fields)
        if self._delivering:
            self._queue.put_nowait(event)
            self.close()
        else:
            await self._send(event)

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

    Rounds 1 and 3 are about the agent's own concepts, which are shown without an author straight after,
    so its streamed text stays private there and a search that names a concept or slot is dropped.
    The final round is mostly played by the champion's author, so its events carry no agent.

    shortcut: a round 1 search that quotes a codename still shows, because the name is not known yet;
    hold searches back too if that ever spoils a run.
    """

    def __init__(
        self,
        stream: EventStream,
        agent: AgentId,
        kind: RoundKind,
        attempt: asyncio.Event,
        codenames: list[str],
        note_model: Callable[[AgentId, str], None] = lambda agent, model: None,
    ) -> None:
        self._stream = stream
        self._agent = agent
        self._kind = kind
        self._attempt = attempt
        self._codenames = codenames
        self._note_model = note_model
        self._own_concepts = kind in (RoundKind.DIVERGE, RoundKind.MUTATE_OR_KILL)
        self._last_search: tuple[str, str] | None = None

    async def __call__(self, event: ArenaEvent) -> None:
        """The provider's callback. Starting and finishing a turn is the engine's to announce."""
        if event.event_type == "model_reported":
            self._note_model(self._agent, event.payload.get("model", ""))
        elif event.event_type == "agent_stream_chunk" and not self._own_concepts:
            self.emit("agent_stream_chunk", detail=event.detail)
        elif event.event_type == "web_search":
            search = (event.payload.get("kind", "search"), event.url_or_query or "")
            if search != self._last_search and not self.is_telling(f"{event.summary} {search[1]}"):
                payload = {"kind": search[0]}
                self.emit("web_search", summary=event.summary, url_or_query=search[1], payload=payload)
            self._last_search = search
        elif event.event_type == "agent_state" and event.visual_state in WORKING:
            self.emit("agent_state", visual_state=event.visual_state, summary=status(self._kind, event.visual_state))

    def emit(self, event_type: EventType, **fields: Any) -> None:
        if self._attempt.is_set():
            return
        agent: AgentId | None = self._agent
        if self._kind == RoundKind.SYNTHESIS:
            text = " ".join(str(fields.get(key, "")) for key in ("summary", "detail", "url_or_query"))
            if event_type not in ("agent_stream_chunk", "web_search") or _MODEL_NAME.search(text):
                return
            agent = None
        self._stream.emit(event_type, agent=agent, round_kind=self._kind, **fields)

    def is_telling(self, text: str) -> bool:
        """Whether this text would tie the agent to one of its own concepts."""
        if not self._own_concepts:
            return False
        squashed = _squash(text)
        names = filter(None, map(_squash, self._codenames))
        return any(slot in text for slot in GREEK_SLOTS) or any(name in squashed for name in names)


def _squash(text: str) -> str:
    """Case, spaces and punctuation do not hide a name."""
    return "".join(char for char in text.casefold() if char.isalnum())
