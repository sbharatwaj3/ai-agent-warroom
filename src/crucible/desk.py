"""Everything the interface can ask of the rest of the program: models, settings, new debates, old ones."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from . import runtime, settings
from .contracts import AgentId, ArenaMode, IdeationBrief, ProviderHealth, RunSession
from .engine.replay import ReplaySession
from .engine.store import RunSummary, Store
from .prompts import TemplateCompiler
from .providers.catalog import ModelOption, models
from .providers.registry import PROVIDERS, Pick, build_providers, installed, resolve, run_doctor
from .settings import Settings


class Desk:
    def __init__(self) -> None:
        self.settings: Settings = settings.load()

    def save(self) -> None:
        settings.save(self.settings)

    def installed(self) -> list[AgentId]:
        return installed()

    def models(self, family: AgentId) -> list[ModelOption]:
        """May take a second or two; call it from a thread."""
        return models(family)

    def how_to_get(self, family: AgentId) -> tuple[str, str]:
        """(install, sign in)"""
        return PROVIDERS[family].install, PROVIDERS[family].login

    async def check(self, family: AgentId) -> ProviderHealth:
        """One tiny real question."""
        return (await run_doctor(build_providers_for(family)))[0]

    def prompt(self, brief: IdeationBrief) -> str:
        """The exact text of round 1."""
        return TemplateCompiler().diverge(brief, [])

    def start(self, brief: IdeationBrief, picks: Sequence[Pick]) -> RunSession:
        return runtime.build_session(brief, picks=resolve(picks))  # somebody may be faster than the model lists

    def demo(self, mode: ArenaMode, gate: asyncio.Event) -> RunSession:
        return runtime.build_session(runtime.demo_brief(mode), mock=True, gate=gate)

    def past(self) -> list[RunSummary]:
        store = Store()
        try:
            return store.list_runs()
        finally:
            store.close()

    def replay(self, run_id: str) -> RunSession:
        return ReplaySession(Store(), run_id)


def build_providers_for(family: AgentId) -> dict:
    return {family: next(iter(build_providers(picks=[Pick(family)]).values()))}
