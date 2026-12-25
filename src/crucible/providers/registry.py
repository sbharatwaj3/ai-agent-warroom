"""Who sits at the table: from "claude=opus, gemini" to providers. Also checks that they work."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from crucible.contracts import AGENT_NAMES, FAMILIES, AgentId, AgentProvider, ProviderHealth

from .agy_cli import GeminiProvider
from .base import resolve_command
from .catalog import model_label, models
from .claude_cli import ClaudeProvider
from .codex_cli import GptProvider
from .mock_provider import MockProvider

PROVIDERS = {AgentId.CLAUDE: ClaudeProvider, AgentId.GEMINI: GeminiProvider, AgentId.GPT: GptProvider}
MOCK_MODELS = {AgentId.CLAUDE: "Opus", AgentId.GEMINI: "Helium", AgentId.GPT: "Astra"}


@dataclass(frozen=True)
class Pick:
    """One model somebody chose. Without `model` the best one its CLI lists is taken."""

    family: AgentId
    model: str | None = None
    label: str = ""


def installed() -> list[AgentId]:
    return [family for family in FAMILIES if resolve_command(PROVIDERS[family].binary)]


def parse_picks(text: str) -> list[Pick]:
    """From "claude=opus,gemini". ValueError messages are for the user."""
    picks = []
    for part in filter(None, (p.strip() for p in text.split(","))):
        name, _, model = (p.strip() for p in part.partition("="))
        if name.lower() not in {f.value for f in FAMILIES}:
            raise ValueError(f"{name!r} is not a model family. Use claude, gemini or gpt, such as claude=sonnet,gemini.")
        picks.append(Pick(AgentId(name.lower()), model or None, model_label(model)))
    if not 1 <= len(picks) <= 3:
        raise ValueError("Pick one, two or three models, such as claude=sonnet,gemini.")
    return picks


def seat(picks: Sequence[Pick]) -> dict[AgentId, Pick]:
    """One pick debates itself in three seats; the same family twice takes its second seat."""
    if len(picks) == 1:
        picks = list(picks) * 3
    taken: Counter[AgentId] = Counter()
    table = {}
    for pick in picks:
        taken[pick.family] += 1
        number = taken[pick.family]
        table[AgentId(pick.family.value + (f"-{number}" if number > 1 else ""))] = pick
    return {agent: table[agent] for agent in AgentId if agent in table}


def describe(picks: Sequence[Pick]) -> str:
    """What is about to happen at the table, in one sentence."""
    names = [f"{AGENT_NAMES[p.family]} {p.label}".strip() for p in picks]
    if len(names) == 1:
        return f"{names[0]} debates itself: three separate copies, each starting from a different angle."
    return f"{', '.join(names[:-1])} and {names[-1]} debate each other."


def resolve(picks: Sequence[Pick]) -> list[Pick]:
    """Fill in the model where none was chosen, so that the screen can name it. May ask a CLI."""
    out = []
    for pick in picks:
        if not pick.model:
            if own := PROVIDERS[pick.family]().model:
                pick = Pick(pick.family, own, model_label(own))
            else:
                best = models(pick.family)[0]
                pick = Pick(pick.family, best.id, best.label)
        out.append(pick)
    return out


def build_providers(
    *, mock: bool = False, speed: float = 1.0, picks: Sequence[Pick] | None = None, gate: asyncio.Event | None = None
) -> dict[AgentId, AgentProvider]:
    table = seat(picks or [Pick(family) for family in FAMILIES])
    if mock:
        return {
            agent: MockProvider(agent, speed=speed, gate=gate, model_label=pick.label or MOCK_MODELS[agent.family])
            for agent, pick in table.items()
        }
    return {
        agent: PROVIDERS[agent.family](agent, pick.model, pick.label or model_label(pick.model))
        for agent, pick in table.items()
    }


async def run_doctor(providers: dict[AgentId, AgentProvider]) -> list[ProviderHealth]:
    reports = await asyncio.gather(*(p.health_check() for p in providers.values()), return_exceptions=True)
    return [
        ProviderHealth(agent=agent, ok=False, error=f"health check crashed: {type(r).__name__}: {r}")
        if isinstance(r, Exception) else r
        for agent, r in zip(providers, reports, strict=True)
    ]
