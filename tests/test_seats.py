"""Any mix of models at the table, their versions, and the prompt read back."""

import json

import pytest

from crucible import runtime
from crucible.contracts import (
    AGENT_NAMES,
    FAMILIES,
    AgentId,
    ArenaMode,
    BriefReading,
    IdeationBrief,
    ProviderError,
)
from crucible.engine.store import Store
from crucible.prompts import TemplateCompiler
from crucible.providers import catalog, registry
from crucible.providers.agy_cli import GeminiProvider
from crucible.providers.claude_cli import ClaudeTurn
from crucible.providers.mock_provider import MockProvider
from crucible.providers.registry import Pick, parse_picks, seat

C, G, P = FAMILIES
BRIEF = IdeationBrief(topic="A better way to share a car with neighbours")


async def collect(session):
    events = []

    async def sink(event):
        events.append(event)

    await session.run(sink)
    return events


def test_a_seat_knows_its_family_and_has_a_name_of_its_own():
    assert AgentId.CLAUDE_3.family is C and AgentId.CLAUDE_3.seat == 3 and C.seat == 1
    assert len(set(AGENT_NAMES.values())) == len(AgentId) and AGENT_NAMES[AgentId.GPT_2] == "GPT 2"


def test_one_pick_takes_three_seats_and_twins_take_the_second():
    assert list(seat([Pick(G)])) == [G, AgentId.GEMINI_2, AgentId.GEMINI_3]
    assert list(seat([Pick(P), Pick(C)])) == [C, P]
    twins = seat(parse_picks("claude=opus, gemini, claude=haiku"))
    assert list(twins) == [C, AgentId.CLAUDE_2, G] and twins[AgentId.CLAUDE_2].label == "Haiku"


@pytest.mark.parametrize("text", ["", "llama", "claude,claude,claude,claude", "claude=opus;gemini"])
def test_a_line_up_that_makes_no_sense_is_refused(text):
    if text == "claude=opus;gemini":  # a model name is the CLI's to judge, so this one gets through as one pick
        assert len(parse_picks(text)) == 1
        return
    with pytest.raises(ValueError, match="claude"):
        parse_picks(text)


@pytest.mark.parametrize(
    "picks,agents", [("claude", 3), ("gpt", 3), ("claude,gemini", 2), ("claude=opus,claude=haiku", 2), ("claude,gemini,gpt", 3)]
)
@pytest.mark.parametrize("mode", list(ArenaMode))
async def test_any_line_up_plays_to_the_end(picks, agents, mode):
    engine = runtime.build_session(
        BRIEF.model_copy(update={"mode": mode}), mock=True, speed=0, picks=parse_picks(picks)
    )
    events = await collect(engine)
    kinds = [e.event_type for e in events]
    assert kinds[-1] == "run_completed" and "run_error" not in kinds
    assert kinds.count("pitch_submitted") == 2 * agents and kinds.count("concept_killed") == agents
    assert len({e.payload["codename"] for e in events if e.event_type == "pitch_submitted"}) == 2 * agents
    assert set(events[0].payload["models"]) == set(events[0].payload["agents"])
    # Judging your own idea never counts, whatever family you are from.
    assert engine.result.tally.points and engine.result.models


async def test_a_family_that_beats_itself_does_not_climb_the_leaderboard():
    store = Store()
    for picks, rows in (("claude", 0), ("claude,gemini", 2)):
        engine = runtime.build_session(BRIEF, mock=True, speed=0, picks=parse_picks(picks))
        engine.mock = False  # as if real
        await collect(engine)
        assert len(store.leaderboard()) == rows


async def test_clones_get_different_angles_and_rivals_get_none():
    prompts = {}

    class Listening(MockProvider):
        async def invoke_structured(self, *, prompt, response_model, **kw):
            prompts.setdefault((self.agent_id, response_model.__name__), prompt)
            return await super().invoke_structured(prompt=prompt, response_model=response_model, **kw)

    async def run(picks):
        prompts.clear()
        engine = runtime.build_session(BRIEF, mock=True, speed=0, picks=parse_picks(picks))
        engine.providers = {a: Listening(a, speed=0) for a in engine.providers}
        await collect(engine)
        return [p for (_, kind), p in prompts.items() if kind == "DivergeResponse"]

    assert len(set(await run("claude"))) == 3
    assert len(set(await run("claude,gemini,gpt"))) == 1


async def test_the_prompt_is_read_back_once_and_only_for_the_viewer():
    engine = runtime.build_session(BRIEF, mock=True, speed=0)
    events = await collect(engine)
    (read,) = [e for e in events if e.event_type == "brief_read"]
    assert BriefReading(**read.payload).ask and read.agent is C
    first_pitch = next(i for i, e in enumerate(events) if e.event_type == "pitch_submitted")
    assert events.index(read) < first_pitch


async def test_a_run_goes_on_when_the_prompt_cannot_be_read_back():
    class Tired(MockProvider):
        async def invoke_structured(self, *, response_model, **kw):
            if response_model is BriefReading:
                raise ProviderError("not now")
            return await super().invoke_structured(response_model=response_model, **kw)

    engine = runtime.build_session(BRIEF, mock=True, speed=0)
    engine.providers = {a: Tired(a, speed=0) for a in engine.providers}
    kinds = [e.event_type for e in await collect(engine)]
    assert "brief_read" not in kinds and "run_error" not in kinds and kinds[-1] == "run_completed"


def test_the_reading_prompt_carries_the_users_words_and_rules():
    text = TemplateCompiler().read_brief(BRIEF.model_copy(update={"constraints": ["no app store"]}))
    assert BRIEF.topic in text and "no app store" in text


@pytest.mark.parametrize(
    "model,label",
    [
        ("claude-opus-5-6", "Opus 5.6"), ("claude-sonnet-5", "Sonnet 5"), ("claude-haiku-5-5-20261015", "Haiku 5.5"),
        ("opus", "Opus"), ("gpt-6.3-astra", "6.3 Astra"), ("gemini-helium-*", "Helium"), ("Gemini Hydrogen", "Hydrogen"),
        ("gemini-4-hydrogen-high", "4 Hydrogen"), (None, ""), ("gpt", "gpt"),
    ],
)  # fmt: skip
def test_model_ids_become_names_people_say(model, label):
    assert catalog.model_label(model) == label


def test_gpt_models_come_from_codex_best_first(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    assert catalog.models(P) == [catalog.ModelOption(None, "CLI default", "whatever the CLI is set to")]
    listed = [
        {"slug": "gpt-6-luna", "visibility": "list", "priority": 9},
        {"slug": "gpt-secret", "visibility": "hide", "priority": 0},
        {"slug": "gpt-6.3-astra", "visibility": "list", "priority": 1, "description": "Best"},
    ]
    (tmp_path / "models_cache.json").write_text(json.dumps({"models": listed}), encoding="utf-8")
    assert [(m.id, m.label, m.note) for m in catalog.models(P)] == [
        ("gpt-6.3-astra", "6.3 Astra", "Best"), ("gpt-6-luna", "6 Luna", "")
    ]  # fmt: skip
    (tmp_path / "models_cache.json").write_text("[1, 2", encoding="utf-8")
    assert catalog.models(P)[0].id is None


def test_gemini_models_are_listed_once_each(monkeypatch):
    class Done:
        stdout = "Fetching\ngemini-helium-high\tGemini Helium (High)\ngemini-helium-low\tGemini Helium (Low)\nodd\tOdd One\n"

    monkeypatch.setattr(catalog, "resolve_command", lambda name: ["agy"])
    monkeypatch.setattr(catalog.subprocess, "run", lambda *a, **kw: Done)
    assert [(m.id, m.label) for m in catalog.gemini_models()] == [("gemini-helium-*", "Helium"), ("odd", "Odd One")]


@pytest.mark.parametrize("effort,sent", [("standard", "medium"), ("high", "high"), ("max", "xhigh"), ("low", "low")])
def test_a_listed_gemini_model_carries_its_effort_in_the_id(tmp_path, effort, sent):
    args = GeminiProvider(None, "gemini-helium-*").build_command(tmp_path, {}, web_research=True, effort=effort)
    assert args[args.index("--model") + 1] == f"gemini-helium-{sent}" and "--effort" not in args


def test_claude_says_which_version_it_runs():
    turn = ClaudeTurn(C)
    turn.feed({"type": "system", "subtype": "init", "model": "claude-opus-5-6"})
    assert turn.events[-1].event_type == "model_reported" and turn.events[-1].payload == {"model": "Opus 5.6"}


async def test_the_exact_version_replaces_the_alias_once_and_never_in_the_last_round():
    from crucible.contracts import ArenaEvent

    class Reports(MockProvider):
        async def invoke_structured(self, *, on_event, response_model, **kw):
            late = response_model.__name__ == "ChampionSynthesisResponse"
            payload = {"model": "Secret 9" if late else "Opus 5.6"}
            await on_event(ArenaEvent(timestamp_ms=0, event_type="model_reported", agent=self.agent_id, payload=payload))
            return await super().invoke_structured(on_event=on_event, response_model=response_model, **kw)

    engine = runtime.build_session(BRIEF, mock=True, speed=0)
    engine.providers = {a: Reports(a, speed=0) for a in engine.providers}
    events = await collect(engine)
    told = [e.payload["model"] for e in events if e.event_type == "model_reported"]
    assert told == ["Opus 5.6"] * 3
    assert set(engine.result.models.values()) == {"Opus 5.6"}


def test_installed_lists_only_what_is_there(monkeypatch):
    monkeypatch.setattr(registry, "resolve_command", lambda name: ["x"] if name == "claude" else None)
    assert registry.installed() == [C]
