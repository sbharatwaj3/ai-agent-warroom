"""Seams between layers. FROZEN after Wave 0."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Protocol, TypeVar

from pydantic import BaseModel

from .events import ArenaEvent, ProviderHealth
from .foundry import WorkspaceTurnResult
from .models import (
    AgentId,
    ArenaMode,
    AttackRecord,
    ChampionBlueprint,
    ConceptPitch,
    IdeationBrief,
    RankedBallot,
    RoundKind,
    UserDirective,
)

T = TypeVar("T", bound=BaseModel)
EventCallback = Callable[[ArenaEvent], Awaitable[None]]


class ProviderError(RuntimeError):
    """A provider turn failed for good (after its own repair attempt). str(e) is shown to the user."""


class AgentProvider(Protocol):
    agent_id: AgentId

    async def health_check(self) -> ProviderHealth: ...

    async def invoke_structured(
        self,
        *,
        prompt: str,
        response_model: type[T],
        web_research: bool,
        effort: str,
        timeout_seconds: int,
        on_event: EventCallback,
    ) -> T:
        """Raises ProviderError. Cancelling the task must kill the whole child process tree."""
        ...

    async def invoke_workspace(
        self,
        *,
        cwd: str,
        prompt: str,
        owned_globs: list[str],
        max_turns: int,
        timeout_seconds: int,
        on_event: EventCallback,
        effort: str = "high",
        commands: Sequence[list[str]] = (),
    ) -> WorkspaceTurnResult:
        """One turn that may edit files inside `cwd` and nowhere else, and run `commands` (the project's tests).

        `owned_globs` is what the prompt asked it to touch; the caller checks that with git afterwards.
        Never raises for something the model or its CLI did: that is `ok=False`. Sends `node_tool_activity`,
        `agent_state`, `agent_stream_chunk` and `model_reported` events; the caller adds the node.
        Cancelling the task must kill the whole child process tree."""
        ...


class PromptCompiler(Protocol):
    """Pure functions from arena state to prompt text. Never include author or attacker identity."""

    def read_brief(self, brief: IdeationBrief) -> str: ...

    def diverge(self, brief: IdeationBrief, directives: list[UserDirective], seat: int = 0) -> str:
        """`seat` 1..3 gives each of several debaters from one family its own angle; 0 gives none."""
        ...

    def red_team(
        self, brief: IdeationBrief, directives: list[UserDirective], targets: list[ConceptPitch]
    ) -> str: ...

    def mutate_or_kill(
        self,
        brief: IdeationBrief,
        directives: list[UserDirective],
        own: list[ConceptPitch],
        attacks: list[AttackRecord],
        must_kill: str | None = None,
    ) -> str: ...

    def cross_exam(
        self,
        brief: IdeationBrief,
        directives: list[UserDirective],
        concepts: list[ConceptPitch],
        attacks: list[AttackRecord],
    ) -> str: ...

    def blind_finals(
        self,
        brief: IdeationBrief,
        directives: list[UserDirective],
        finalists: list[ConceptPitch],  # labelled by finalist_label, not slot_id
        attacks: list[AttackRecord],
    ) -> str: ...

    def synthesis(
        self,
        brief: IdeationBrief,
        directives: list[UserDirective],
        champion: ConceptPitch,
        attacks: list[AttackRecord],
        ballots: list[RankedBallot],
        runners_up: list[ConceptPitch],
    ) -> str: ...

    def explain(self, brief: IdeationBrief, directives: list[UserDirective], blueprint: ChampionBlueprint) -> str:
        """Asks for a PlainSummary."""
        ...


class ReplayPort(Protocol):
    paused: bool
    speed: float

    def toggle_pause(self) -> None: ...

    def set_speed(self, speed: float) -> None: ...  # clamped to 1..10

    def jump_to_round(self, kind: RoundKind) -> None: ...


class RunSession(Protocol):
    """What the TUI drives: a live tournament or a replay, behind the same face."""

    mode: ArenaMode
    replay: ReplayPort | None  # None for live runs

    async def run(self, on_event: EventCallback) -> None: ...

    async def inject_directive(self, text: str, hard_steer: bool) -> None: ...  # ignored in replay
