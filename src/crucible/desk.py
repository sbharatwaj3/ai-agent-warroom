"""Everything the interface can ask of the rest of the program: models, settings, new debates, old ones."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Sequence
from pathlib import Path

from . import runtime, settings
from .contracts import (
    AgentId,
    ArenaMode,
    BuildSession,
    ChampionBlueprint,
    IdeationBrief,
    PipelineEntryKind,
    ProviderHealth,
    RunSession,
)
from .engine.explain import explain
from .engine.replay import ReplaySession
from .engine.store import RunSummary, Store, default_runs_dir, export_run
from .foundry.checkpoints import Checkpoints
from .foundry.scheduler import BuildRequest
from .prompts import TemplateCompiler
from .providers.catalog import ModelOption, model_label, models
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

    def start(self, brief: IdeationBrief, picks: Sequence[Pick], build: bool = False) -> RunSession:
        picks = resolve(picks)  # somebody may be faster than the model lists
        return runtime.build_ship(brief, parent=self.builds(), picks=picks) if build else runtime.build_session(brief, picks=picks)

    def demo(self, mode: ArenaMode, gate: asyncio.Event) -> RunSession:
        return runtime.build_session(runtime.demo_brief(mode), mock=True, gate=gate)

    def builds(self) -> Path:
        """Where new programs go when nobody said otherwise."""
        return default_runs_dir() / "builds"

    def line_up(self) -> list[Pick]:
        """Who took part last time, without those that are gone. ValueError if nobody is left."""
        chosen = self.settings
        here = [f for f in self.installed() if f not in chosen.off]
        if not here:
            raise ValueError("no model is ready. Open My models to see how to add one.")
        return resolve([Pick(f, chosen.models.get(f), model_label(chosen.models.get(f))) for f in here])

    def build(
        self, kind: PipelineEntryKind, spec: str, *, folder: str = "", picks: Sequence[Pick], mode: ArenaMode, effort: str = "high"
    ) -> BuildSession:
        """A program from a plan, or with `folder` something new in the project that lives there."""
        title = runtime.title_of(spec)
        repo = Path(folder) if folder else runtime.free_folder(self.builds(), title)
        request = BuildRequest(entry_kind=kind, title=title, spec=spec, repo=repo, new=not folder, mode=mode, effort=effort)
        return runtime.build_foundry(request, picks=resolve(picks))

    def build_champion(self, blueprint: ChampionBlueprint, mode: ArenaMode, demo: bool = False) -> BuildSession:
        """The winner of a debate that is over. After the demo, the second half of the demo."""
        if demo:
            return runtime.demo_build(blueprint, mode)
        return self.build(PipelineEntryKind.BUILD, runtime.blueprint_spec(blueprint), picks=self.line_up(), mode=mode, effort=self.settings.effort)

    def past(self) -> list[RunSummary]:
        """The user's own. Demos are recorded too, but nobody comes back for them."""
        store = Store()
        try:
            return [run for run in store.list_runs() if not run.mock]
        finally:
            store.close()

    def unfinished(self) -> set[str]:
        """Builds that can be gone on with."""
        store = Store()
        try:
            return set(Checkpoints(store).unfinished())
        finally:
            store.close()

    def resume(self, run_id: str) -> BuildSession:
        return runtime.resume_foundry(run_id, picks=self.line_up)

    async def explain(self, run_id: str) -> ChampionBlueprint:
        """The winner of an old debate in plain words, kept from then on. RuntimeError if nobody could."""
        store = Store()
        try:
            result = store.load_result(run_id)
            providers = build_providers(picks=self.line_up())
            brief, blueprint = result.brief, result.blueprint
            plain = await explain(providers, TemplateCompiler(), brief, result.directives, blueprint, result.written_by)
            if plain is None:
                raise RuntimeError("no model could do it right now. My models on the home screen can check them")
            store.add_plain(run_id, plain)
            _export_again(store, run_id, result.export_dir)
            return blueprint.model_copy(update={"plain": plain})
        finally:
            store.close()

    def replay(self, run_id: str) -> RunSession:
        return ReplaySession(Store(), run_id)


def _export_again(store: Store, run_id: str, folder: str) -> None:
    if folder and Path(folder).is_dir():  # one that was thrown away stays away
        with contextlib.suppress(OSError):
            export_run(store, run_id)


def build_providers_for(family: AgentId) -> dict:
    return {family: next(iter(build_providers(picks=[Pick(family)]).values()))}
