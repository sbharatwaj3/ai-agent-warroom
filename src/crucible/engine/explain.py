"""The winner in plain words: one more call, by a model that has to understand the plan before it can tell it."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from crucible.contracts import (
    AgentId,
    AgentProvider,
    ArenaEvent,
    ChampionBlueprint,
    IdeationBrief,
    PlainSummary,
    PromptCompiler,
    UserDirective,
)

log = logging.getLogger(__name__)
SECONDS = 180


async def explain(
    providers: Mapping[AgentId, AgentProvider],
    compiler: PromptCompiler,
    brief: IdeationBrief,
    directives: list[UserDirective],
    blueprint: ChampionBlueprint,
    writer: AgentId | None = None,
) -> PlainSummary | None:
    """None if nobody could. Whoever wrote the plan is asked last: its author is the worst judge of what is clear."""

    async def ignore(_event: ArenaEvent) -> None: ...

    for agent in sorted(providers, key=lambda a: a is writer)[:2]:
        try:
            return await providers[agent].invoke_structured(
                prompt=compiler.explain(brief, directives, blueprint), response_model=PlainSummary, web_research=False,
                effort="standard", timeout_seconds=SECONDS, on_event=ignore,
            )  # fmt: skip
        except Exception as error:  # the plan itself is there either way
            log.warning("the plan could not be explained: %s", error)
    return None
