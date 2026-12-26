"""The winner told in plain words, copying things out of the app, and the list of past debates."""

import json
import re

import pytest
from test_guide import office
from test_tui import arena, keys, seen, settle, until
from tui_script import FrozenClock, script

from crucible import runtime
from crucible.contracts import FAMILIES, ArenaMode, IdeationBrief, PlainSummary, ProviderError
from crucible.engine.replay import ReplaySession
from crucible.engine.store import Store
from crucible.prompts import TemplateCompiler
from crucible.tui import icons
from crucible.tui.arena_canvas import Canvas
from crucible.tui.home import PastScreen
from crucible.tui.reveal import RevealScreen
from crucible.tui.stage_warroom import T
from crucible.tui.state import ArenaState
from crucible.tui.theme import View

LONG = " ".join(f"word{i} that matters" for i in range(110)) + " and the very last thing."
PLAIN = {
    "what_it_is": "A lamp for people who miss each other.", "example": "Maya taps it and Sam's phone rings.",
    "steps": ["You tap.", "They answer."], "covers": ["Talking more often."], "leaves_out": ["Anything about texting."],
    "first_version": "Two phones, one weekend.", "doubt": "You may never be free at the same time.",
}  # fmt: skip


async def debate(mock=True, topic="a lamp", **changes):
    """A whole scripted debate, at once. With mock=False it is recorded as if it had been a real one."""
    brief = IdeationBrief(topic=topic, constraints=["no app store"])
    session = runtime.build_session(brief, mock=True, speed=0)
    session.mock = mock
    for name, value in changes.items():
        setattr(session, name, value)

    async def ignore(_event): ...

    await session.run(ignore)
    return session


# --- who explains, and what if nobody can -----------------------------------------------------------


async def test_somebody_else_than_its_writer_explains_the_plan():
    asked = []
    brief = IdeationBrief(topic="a lamp")
    session = runtime.build_session(brief, mock=True, speed=0)
    for agent, provider in session.providers.items():
        real = provider.invoke_structured

        async def spy(*, real=real, agent=agent, **kw):
            asked.append((agent, kw["response_model"].__name__))
            return await real(**kw)

        provider.invoke_structured = spy

    async def ignore(_event): ...

    await session.run(ignore)
    writer = next(a for a, kind in asked if kind == "ChampionSynthesisResponse")
    (explainer,) = [a for a, kind in asked if kind == "PlainSummary"]
    assert explainer is not writer
    assert session.result.blueprint.plain.what_it_is


async def test_a_debate_ends_well_when_nobody_can_explain_it():
    brief = IdeationBrief(topic="a lamp")
    session = runtime.build_session(brief, mock=True, speed=0)
    for provider in session.providers.values():
        real = provider.invoke_structured

        async def refuse(*, real=real, **kw):
            if kw["response_model"] is PlainSummary:
                raise ProviderError("out of quota")
            return await real(**kw)

        provider.invoke_structured = refuse

    async def ignore(_event): ...

    await session.run(ignore)
    assert session.result.blueprint.plain is None and session.result.blueprint.architecture_markdown


async def test_the_explainer_sees_the_request_and_the_plan_but_nobodys_name():
    result = (await debate()).result
    text = TemplateCompiler().explain(result.brief, [], result.blueprint)
    assert "> a lamp" in text and "no app store" in text and result.blueprint.codename in text
    assert not re.search(r"claude|gemini|\bgpt\b|codex", text, re.I)


async def test_the_saved_file_opens_with_plain_words_and_the_prompt():
    from pathlib import Path

    result = (await debate()).result
    text = (Path(result.export_dir) / "CHAMPION_BLUEPRINT.md").read_text("utf-8")
    plain, asked, spec = (text.index(s) for s in (result.blueprint.plain.what_it_is, "> a lamp", "# The full spec"))
    assert plain < asked < spec < text.index("## Architecture")


# --- the page ---------------------------------------------------------------------------------------


def told(mode=ArenaMode.WARROOM):
    events = script(mode)
    for event in events:
        if event.event_type == "champion_unmasked":
            event.payload["blueprint"]["plain"] = dict(PLAIN)
    return events


@pytest.mark.parametrize("size", [(100, 30), (160, 44)])
async def test_the_result_opens_in_plain_words_and_everything_can_be_copied(size):
    app, _ = arena(told())
    async with app.run_test(size=size) as pilot:
        await settle(pilot, lambda: app.screen.query("#unveil") and "any key" in keys(app))
        await pilot.press("space", "space")
        await settle(pilot, lambda: "A lamp for people who miss each other." in seen(app))
        for words in ("read the full spec", "copy the full spec", "copy your prompt"):
            assert words in seen(app)
        assert "Every abandoned branch" not in app.screen.page()  # the hard words are one key away
        await pilot.press("p")
        assert app.clipboard.startswith(app.state.brief["topic"])
        await pilot.press("s")
        spec, prompt = app.clipboard, app.state.brief["topic"]
        blueprint = app.screen.blueprint
        assert prompt in spec and blueprint.architecture_markdown.splitlines()[-1] in spec and blueprint.build_prompt_markdown in spec
        assert PLAIN["example"] not in spec  # not a simplified word in it
        await pilot.press("f")
        await settle(pilot, lambda: "back to the short version" in seen(app))
        assert "Every abandoned branch" in app.screen.page()
        await pilot.press("f")
        await settle(pilot, lambda: "A lamp for people who miss each other." in seen(app))
        await pilot.click("#copy_prompt")  # they are real buttons too
        await settle(pilot, lambda: app.clipboard.startswith(prompt) and app.clipboard != spec)


async def test_an_old_debate_can_be_explained_and_stays_explained():
    session = await debate(mock=False, plain_words=False)
    run_id = session.run_id
    app, desk = office()
    asked = []

    async def explain(which):
        asked.append(which)
        store = Store()
        store.add_plain(which, PlainSummary(**PLAIN))
        try:
            return store.load_result(which).blueprint
        finally:
            store.close()

    desk.explain = explain
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("p")
        await settle(pilot, lambda: isinstance(app.screen, PastScreen) and "read the result" in keys(app))
        await pilot.press("r")  # straight to the end
        await settle(pilot, lambda: isinstance(app.screen, RevealScreen) and "explain it in plain words" in seen(app))
        await pilot.press("e")
        await settle(pilot, lambda: "A lamp for people who miss each other." in seen(app))
        assert asked == [run_id] and "explain it" not in seen(app)
        await pilot.press("h")
        await settle(pilot, lambda: "Ask a question" in seen(app))
    replay = ReplaySession(Store(), run_id)
    shown = next(e for e in replay.events if e.event_type == "champion_unmasked")
    assert shown.payload["blueprint"]["plain"] == PLAIN


async def test_the_desk_explains_with_a_real_call_and_writes_the_file_again(monkeypatch):
    from pathlib import Path

    from crucible import desk as desks

    session = await debate(mock=False, plain_words=False)
    file = Path(session.result.export_dir) / "CHAMPION_BLUEPRINT.md"
    assert "Picture this" not in file.read_text("utf-8")
    monkeypatch.setattr(desks, "build_providers", lambda picks: session.providers)
    app, desk = office()
    blueprint = await desk.explain(session.run_id)
    assert blueprint.plain and "Picture this" in file.read_text("utf-8")
    assert json.loads((file.parent / "TRANSCRIPT.json").read_text("utf-8"))["blueprint"]["plain"]


# --- the prompt, the list, and two pictures ----------------------------------------------------------


async def test_a_long_prompt_is_shown_whole_and_can_be_copied():
    events = until(script(topic=LONG), "round_started")
    app, _ = arena(events, explain=True, clock=FrozenClock(5.0))
    async with app.run_test(size=(160, 50)) as pilot:
        await settle(pilot, lambda: app.state.brief)
        await pilot.press("i")
        await settle(pilot, lambda: "c copies it" in seen(app))
        assert "the very last thing." in seen(app)
        await pilot.press("c")
        assert app.clipboard.startswith(LONG)


async def test_demos_are_not_past_debates_and_a_prompt_can_be_copied_from_the_list():
    await debate(mock=False, topic="a real question")
    await debate(topic="only a demo")
    app, _ = office()
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("p")
        await settle(pilot, lambda: "a real question" in seen(app))
        assert "only a demo" not in seen(app)
        await pilot.press("c")
        assert app.clipboard == "a real question"


@pytest.mark.parametrize(("w", "h"), [(100, 25), (100, 40), (160, 38), (160, 46), (200, 60)])
def test_the_searches_never_lie_on_the_pool(w, h):
    from crucible.tui import stage_warroom as room

    state = ArenaState()
    events = until(script(), "pitch_submitted")[:-1]
    for i, event in enumerate(events):
        state.apply(event, i * 0.2)
    for agent in list(state.agents) * 7:  # more searches than there are rows
        event = next(e for e in events if e.event_type == "web_search").model_copy(update={"agent": agent})
        state.apply(event, 20.0)
    c = Canvas(w, h)
    for now in (20.0, 23.0, 31.0):
        room.draw(c, View(state, now, 0, ""))
        under = 10 if w >= 130 and h >= 36 else 5  # the models themselves stand above this row
        rows = [y for y in range(under, h) if "“" in "".join(c.ch[y * w : (y + 1) * w])]
        pool = [y for y in range(h) if c.ch[y * w + w // 2 - 8 : y * w + w // 2 + 8].count("▀") > 8 and y > max(rows)]
        assert len(rows) >= 3 and pool
        for y in rows:
            assert all(c.bg[y * w + x] == T.bg for x in range(w)), f"row {y} is lit by the pool"
            assert "▀" not in c.ch[y * w : (y + 1) * w]


@pytest.mark.parametrize("family", FAMILIES)
def test_the_small_logos_fill_the_same_box(family):
    from crucible.contracts import AgentVisualState

    c = Canvas(12, 4)
    c.clear(T.bg)
    icons.draw_emblem(c, 1, 0, family, AgentVisualState.DONE, T, 0.0, big=False)
    used = {i % 12 for i, (ch, bg) in enumerate(zip(c.ch, c.bg, strict=True)) if ch != " " or bg != T.bg}
    assert min(used) >= 1 and max(used) <= icons.WIDTH[False]
    if family is FAMILIES[0]:  # the mascot is wider than it is tall: 7 cells by five half rows
        assert len(used) == 7


@pytest.mark.parametrize("h", range(36, 46))
def test_the_bracket_stays_clear_of_the_models_in_a_low_window(h):
    from crucible.tui.stage_colosseum import Plan

    c = Canvas(160, h)
    p = Plan(c)
    assert p.high >= p.corner + 4  # the models and their three lines end above it
    assert p.crown <= p.high < p.semis < p.low < p.cards and p.cards + p.card_h <= p.moment < p.pit


@pytest.mark.parametrize("width", [100, 128, 134, 150, 159, 200])
async def test_title_buttons_text_and_keys_share_one_left_edge(width):
    app, _ = arena(told())
    async with app.run_test(size=(width, 44)) as pilot:
        await settle(pilot, lambda: app.screen.query("#unveil") and "any key" in keys(app))
        await pilot.press("space", "space")
        await settle(pilot, lambda: "A lamp for people" in seen(app) and "copy your prompt" in seen(app))
        lines = seen(app).splitlines()
        text = next(line.index("A lamp for people") for line in lines if "A lamp for people" in line)
        keyline = next(line.index("b build prompt") for line in lines if "b build prompt" in line)
        buttons = app.screen.query_one("#shelf #spec").region.x
        assert {buttons, keyline} <= {text - 1, text, text + 1}
