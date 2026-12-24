"""Builds the three providers and checks that they work."""

from __future__ import annotations

import asyncio

from crucible.contracts import AgentId, AgentProvider, ProviderHealth

from .agy_cli import GeminiProvider
from .claude_cli import ClaudeProvider
from .codex_cli import GptProvider
from .mock_provider import MockProvider


def build_providers(*, mock: bool = False, speed: float = 1.0) -> dict[AgentId, AgentProvider]:
    if mock:
        return {agent: MockProvider(agent, speed=speed) for agent in AgentId}
    return {p.agent_id: p for p in (ClaudeProvider(), GeminiProvider(), GptProvider())}


async def run_doctor(providers: dict[AgentId, AgentProvider]) -> list[ProviderHealth]:
    reports = await asyncio.gather(*(p.health_check() for p in providers.values()), return_exceptions=True)
    return [
        ProviderHealth(agent=agent, ok=False, error=f"health check crashed: {type(r).__name__}: {r}")
        if isinstance(r, Exception) else r
        for agent, r in zip(providers, reports, strict=True)
    ]
