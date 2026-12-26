"""Home, asking in four steps, the demo, and everything that explains."""

import asyncio

import pytest
from test_tui import MODES, arena, keys, seen, settle, until
from tui_script import FrozenClock, ScriptedSession, script

from crucible import settings
from crucible.contracts import FAMILIES, AgentId, ArenaMode, IdeationBrief, ProviderHealth, RoundKind
from crucible.desk import Desk
from crucible.providers.catalog import ModelOption
from crucible.settings import Settings
from crucible.tui import WarRoomApp
from crucible.tui.home import PAGES, GuideScreen, HomeScreen, ModelsScreen, PastScreen
from crucible.tui.screens import ArenaScreen
from crucible.tui.state import ArenaState
from crucible.tui.story import CARDS, MEANING, happening
from crucible.tui.theme import View

C, G, P = FAMILIES


class PaperDesk(Desk):
    """A desk whose models are only names."""

    def __init__(self, ready=FAMILIES):
        super().__init__()
        self.here, self.started, self.trouble = list(ready), [], None

    def installed(self):
        return self.here

    def models(self, family):
        return [ModelOption("big", "Big", "slow and clever"), ModelOption("small", "Small", "quick")]

    async def check(self, family):
        return ProviderHealth(agent=family, ok=family is C, latency_ms=2000, error="signed out", fix="log in")

    def start(self, brief, picks):
        if self.trouble:
            raise RuntimeError(self.trouble)
        self.started.append((brief, list(picks)))
        return ScriptedSession(until(script(brief.mode), "round_started"), brief.mode, hold=True)


def office(ready=FAMILIES, **kw):
    desk = PaperDesk(ready)
    return WarRoomApp(desk=desk, **kw), desk


# --- asking -----------------------------------------------------------------------------------------


async def test_asking_works_with_the_keyboard_alone():
    app, desk = office(start="ask")
    async with app.run_test(size=(100, 30)) as pilot:
        assert app.focused.id == "topic"
        await pilot.press(*"offline maps", "ctrl+j", *"for hikers", "tab", "tab", *"no server", "ctrl+s")
        await settle(pilot, lambda: app.focused.id == "lineup" and app.screen.chairs[0].options)
        await pilot.press("space", "right", "down", "enter")  # Claude out, Gemini on its small model
        assert app.focused.id == "mode"
        await pilot.press("right", "tab", "right", "tab", "space", "enter")
        await settle(pilot, lambda: "offline maps" in seen(app) and "exact text" in seen(app))
        await pilot.press("enter")
        await settle(pilot, lambda: desk.started and isinstance(app.screen, ArenaScreen))
        brief, picks = desk.started[0]
        assert (brief.topic, brief.constraints, len(brief.kill_list)) == ("offline maps\nfor hikers", ["no server"], 3)
        assert (brief.mode, brief.effort, brief.web_research) == (ArenaMode.TRIBUNAL, "max", False)
        assert [(p.family, p.model, p.label) for p in picks] == [(G, "small", "Small"), (P, "big", "Big")]
        # and all of it is remembered
        again = settings.load()
        assert again.off == [C] and again.models[G] == "small" and again.mode is ArenaMode.TRIBUNAL and not again.web


async def test_asking_wants_words_and_somebody_to_answer_them():
    app, desk = office(start="ask")
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("enter")
        await settle(pilot, lambda: "Write what they should work on first" in seen(app))
        await pilot.press("tab", "down", "enter")  # borrow the second example
        assert "one free weekend" in app.screen.query_one("#topic").text
        await pilot.press("enter")
        await settle(pilot, lambda: app.focused.id == "lineup")
        await pilot.press("space", "right", "space", "right", "space", "enter")
        await settle(pilot, lambda: "At least one model" in seen(app))
        await pilot.press("space")
        await settle(pilot, lambda: "debates itself" in seen(app))


async def test_a_failed_start_is_explained_and_nothing_is_lost():
    app, desk = office(start="ask")
    desk.trouble = "no agents [found]"
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("x", "enter", "enter", "enter")
        await settle(pilot, lambda: "exact text" in seen(app))
        await pilot.press("enter")
        await settle(pilot, lambda: "no agents [found]" in seen(app))
        await pilot.press("escape", "escape", "escape")
        assert app.screen.query_one("#topic").text == "x"
        await pilot.press("escape")
        assert isinstance(app.screen, HomeScreen)


async def test_a_model_that_is_missing_cannot_be_seated():
    app, desk = office(ready=[C], start="ask")
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("x", "enter")
        await settle(pilot, lambda: "not installed" in seen(app))
        await pilot.press("right", "space")
        assert [p.family for p in app.screen.picks()] == [C]


@pytest.mark.parametrize("size", [(80, 24), (100, 30), (160, 44)])
@pytest.mark.parametrize("step", range(4))
async def test_every_step_says_what_to_do_next(size, step):
    app, _ = office(start="ask")
    async with app.run_test(size=size) as pilot:
        await pilot.press("x", *["enter"] * step)
        await settle(pilot, lambda: app.screen.step == step)
        await pilot.pause()
        app.tick()
        await pilot.pause()
        text = " ".join(seen(app).split())
        assert ("What should they work on?", "Who should debate it?", "Which room?", "Ready to send")[step] in text
        assert "Enter" in keys(app) and "Esc" in keys(app)
        assert ("Send it" if step == 3 else "Next") in text


# --- home and its pages -----------------------------------------------------------------------------


@pytest.mark.parametrize("size", [(80, 24), (100, 30), (160, 44)])
async def test_home_offers_everything_and_sends_a_newcomer_to_the_demo(size):
    app, _ = office(ready=[C, G])
    async with app.run_test(size=size) as pilot:
        await pilot.pause()
        app.tick()
        await pilot.pause()
        text = seen(app)
        for words in ("Ask a question", "Watch the demo", "How it works", "My models", "Past debates", "not installed"):
            assert words in text, words
        assert app.screen.home.chosen == 1 and settings.load().seen_home
    app, _ = office()
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.screen.home.chosen == 0  # not new any more


@pytest.mark.parametrize("size", [(80, 24), (100, 30), (160, 44)])
async def test_the_guide_turns_its_pages_and_closes(size):
    app, _ = office()
    async with app.run_test(size=size) as pilot:
        await pilot.press("w")
        assert isinstance(app.screen, GuideScreen)
        for head, _ in PAGES:
            await pilot.pause()
            app.tick()
            await pilot.pause()
            assert head in seen(app) and "could not be drawn" not in seen(app)
            await pilot.press("enter")
        assert isinstance(app.screen, HomeScreen)


async def test_my_models_tells_how_to_add_one_and_tests_the_rest():
    app, _ = office(ready=[C, G])
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("m")
        assert isinstance(app.screen, ModelsScreen)
        await settle(pilot, lambda: "npm install -g @openai/codex" in seen(app) and "codex login" in seen(app))
        await pilot.press("c")
        await settle(pilot, lambda: "answered in 2 s" in seen(app) and "not ready: signed out" in seen(app))


async def test_a_past_debate_can_be_watched_and_left():
    app, desk = office()
    session = desk.demo(ArenaMode.STUDIO, None)
    session.mock = False  # demos are not kept in this list
    for provider in session.providers.values():
        provider.speed = 0
    session.reveal_pause = 0

    async def ignore(_event): ...

    await session.run(ignore)
    app.explain = False  # straight to the end
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("p")
        assert isinstance(app.screen, PastScreen)
        await settle(pilot, lambda: "Porch Light" in seen(app))
        await pilot.press("enter")
        await settle(pilot, lambda: app.state.finished)  # recorded in no time, so it is over at once
        assert app.mode is ArenaMode.STUDIO
        await pilot.press("space", "space")
        await settle(pilot, lambda: "home" in keys(app))
        await pilot.press("h")
        await settle(pilot, lambda: isinstance(app.screen, HomeScreen))


# --- the demo ---------------------------------------------------------------------------------------


async def test_the_demo_waits_at_every_step_and_can_be_played_twice():
    app, desk = office()
    quick = desk.demo

    def demo(mode, gate):
        session = quick(mode, gate)
        for provider in session.providers.values():
            provider.speed = 0
        session.reveal_pause = 0
        return session

    desk.demo = demo
    async with app.run_test(size=(120, 36)) as pilot:
        app.animation_level = "none"  # no scenes to sit through
        for _ in range(2):
            await pilot.press("d")
            for step in range(1, 6):
                await settle(pilot, lambda step=step: app.holding and app.state.round_index == step)
                await settle(pilot, lambda: "Enter go on" in keys(app))
                assert app.state.round_index == step  # it does not run on by itself
                await pilot.press("enter")
            await settle(pilot, lambda: app.state.finished and "build prompt" in keys(app))
            await settle(pilot, lambda: "home" in keys(app))
            await pilot.press("h")
            await settle(pilot, lambda: isinstance(app.screen, HomeScreen))


async def test_the_demo_reads_the_prompt_back_before_it_waits():
    # Found in a real console: the pause held back the very reading it was meant to give time for.
    app, _ = office()
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.press("d")
        await settle(pilot, lambda: app.holding, tries=900)
        assert app.state.reading and app.state.round_index == 1 and app.overlay == "prompt"
        app.tick()
        await settle(pilot, lambda: "This is how Claude understood it" in seen(app), tries=900)


async def test_quitting_a_waiting_demo_ends_it():
    app, _ = office()
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.press("d")
        await settle(pilot, lambda: app.holding, tries=900)
        await pilot.press("q")
        await settle(pilot, lambda: not app.is_running or app._stop is not None)
    assert app._run.done()


# --- what explains ----------------------------------------------------------------------------------


def shown(events, at=60.0):
    state = ArenaState()
    for event in events:
        state.apply(event, 0.0)
    return View(state, at)


@pytest.mark.parametrize("mode", MODES)
def test_there_is_a_plain_sentence_for_every_moment(mode):
    state, now = ArenaState(), 0.0
    for event in script(mode):
        now = max(now, event.timestamp_ms / 1000)
        state.apply(event, now)
        for later in (0.0, 0.7, 3.0, 30.0):
            words = happening(View(state, now + later))
            assert words[0].isupper() and words[-1] in ".!" and "None" not in words
            for code in ("CLONE_FOUND", "FEASIBILITY", "FINALIST", "A1", "integrity"):
                assert code not in words


def test_the_sentence_says_who_attacks_what_and_why():
    state = ArenaState()
    events = until(script(), "attack_beam")
    for event in events:
        state.apply(event, 0.0)
    words = happening(View(state, state.hits[0].at + 0.1))
    assert words == "Gemini attacks Standup Skipper: it says this already exists. That costs it 40 health."


def test_three_of_a_kind_are_called_that():
    events = until(script(), "round_started")
    events[0].payload["agents"] = ["claude", "claude-2", "claude-3"]
    assert happening(shown(events)).startswith("Three Claudes are each inventing two ideas.")


def test_every_round_but_the_first_has_a_card_and_every_verdict_a_meaning():
    from crucible.contracts import TAG_WORDS

    assert set(CARDS) == set(RoundKind) - {RoundKind.DIVERGE}
    assert set(MEANING) == set(TAG_WORDS.values())


async def test_a_round_waits_until_the_last_scene_is_over():
    # Found in a real run: the next card covered the attacks that were still being shown.
    clock = FrozenClock(5.0)
    app, _ = arena(until(script(), "round_started", 3), clock=clock, explain=True)
    async with app.run_test(size=(120, 36)) as pilot:
        await settle(pilot, lambda: len(app.state.concepts) == 6)
        assert app.state.round_index == 1
        clock.t += 60
        await settle(pilot, lambda: len(app.state.hits) == 10)
        last = app.state.hits[-1]
        assert last.at > clock.t + 20 and app.state.round_index == 2
        clock.t = last.at + 0.5
        await asyncio.sleep(0.12)
        assert app.state.round_index == 2 and app.state.moment(clock.t)[1] is last
        clock.t += 10
        await settle(pilot, lambda: app.state.round_index == 3 and app.overlay == "card")


async def test_a_card_opens_each_round_and_goes_by_itself_or_with_enter():
    clock = FrozenClock(5.0)
    app, _ = arena(until(script(), "round_started", 2), clock=clock, explain=True)
    async with app.run_test(size=(120, 36)) as pilot:
        await settle(pilot, lambda: len(app.state.concepts) == 6)
        clock.t += 60
        await settle(pilot, lambda: app.state.round_index == 2)
        app.tick()
        await settle(pilot, lambda: "Now they attack" in seen(app))
        await pilot.press("enter")
        await settle(pilot, lambda: "Now they attack" not in seen(app))
    clock = FrozenClock(5.0)
    app, _ = arena(until(script(), "round_started", 2), clock=clock, explain=True)
    async with app.run_test(size=(120, 36)) as pilot:
        await settle(pilot, lambda: len(app.state.concepts) == 6)
        clock.t += 60
        await settle(pilot, lambda: app.state.round_index == 2)
        clock.t += 30
        app.tick()
        await pilot.pause()
        assert app.overlay == "" and "Now they attack" not in seen(app)


READING = {"ask": "Maps that work without signal.", "audience": "hikers", "must": ["open fast"], "avoid": ["accounts"],
           "unclear": ["Which country?"]}  # fmt: skip


@pytest.mark.parametrize("size", [(80, 24), (100, 30), (160, 44)])
async def test_the_prompt_is_taken_apart_and_comes_back_with_i(size):
    from crucible.contracts import ArenaEvent

    clock = FrozenClock(5.0)
    app, _ = arena(until(script(), "round_started"), clock=clock, explain=True)
    async with app.run_test(size=size) as pilot:
        await settle(pilot, lambda: app.state.round_index == 1)
        clock.t += 3
        app.tick()
        await settle(pilot, lambda: "Your prompt" in seen(app))
        await app.event_sink(ArenaEvent(timestamp_ms=4000, event_type="brief_read", agent=C, payload=READING))
        clock.t += 6
        app.tick()
        await pilot.pause()
        text = " ".join(seen(app).split())
        for words in ("You want", "signal.", "open fast", "accounts", "Which country?", "Claude"):
            assert words in text, words
        clock.t += 60
        app.tick()
        assert app.overlay == ""
        await pilot.press("i")
        await settle(pilot, lambda: "Which country?" in seen(app))
        await pilot.press("i")
        assert app.overlay == ""


async def test_space_freezes_the_picture_and_nothing_is_lost():
    events = script()
    first = until(events, "attack_beam", 2)
    clock = FrozenClock(5.0)
    app, _ = arena(first, clock=clock)
    async with app.run_test(size=(120, 36)) as pilot:
        await settle(pilot, lambda: len(app.state.hits) == 2)
        clock.t += 20
        await pilot.press("space")
        assert app.frozen and "go on" in keys(app)
        before = app.now
        clock.t += 100
        waiting = asyncio.create_task(app.event_sink(events[len(first)]))
        await asyncio.sleep(0.05)
        assert app.now == before and not waiting.done()
        await pilot.press("space")
        await waiting
        assert app.now == before and len(app.events) == len(first) + 1


async def test_help_explains_the_room_and_the_verdicts():
    app, _ = arena(until(script(), "attack_beam"), mode=ArenaMode.COLOSSEUM)
    async with app.run_test(size=(120, 50)) as pilot:
        await settle(pilot, lambda: app.state.hits)
        await pilot.press("question_mark")
        await settle(pilot, lambda: "This is a fight" in seen(app) and "this already exists" in seen(app))
        await pilot.press("question_mark")
        assert isinstance(app.screen, ArenaScreen)


def test_versions_stand_beside_the_names():
    events = script()
    events[0].payload["models"] = {"claude": "Opus 5.6", "gemini": "Helium", "gpt": "6.3 Astra"}
    view = shown(until(events, "attack_beam"))
    assert view.s.agents[AgentId.CLAUDE].model == "Opus 5.6"
    from crucible.tui.arena_canvas import Canvas
    from crucible.tui.stages import STAGES

    for mode in (ArenaMode.WARROOM, ArenaMode.COLOSSEUM, ArenaMode.STUDIO):
        c = Canvas(160, 42)
        STAGES[mode].draw(c, view)
        text = "\n".join(c.line(y) for y in range(c.h))
        assert "Opus 5.6" in text and "6.3 Astra" in text, mode


# --- settings ---------------------------------------------------------------------------------------


def test_settings_survive_a_round_trip_and_a_broken_file(tmp_path):
    settings.save(Settings(off=[P], models={C: "sonnet"}, effort="max"))
    assert settings.load().off == [P] and settings.load().models == {C: "sonnet"}
    settings._path().write_text("{nonsense", encoding="utf-8")
    assert settings.load() == Settings()


def test_the_review_shows_what_is_really_sent():
    brief = IdeationBrief(topic="A lamp that listens", constraints=["cheap"])
    assert "A lamp that listens" in Desk().prompt(brief) and "cheap" in Desk().prompt(brief)


async def test_after_going_home_everything_still_works():
    app, _ = office()
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.press("d")
        await settle(pilot, lambda: app.state.brief)
        await pilot.press("enter", "space")
        assert app.frozen
        await pilot.press("h")
        await settle(pilot, lambda: isinstance(app.screen, HomeScreen))
        assert not app.frozen and not app.stopping  # so q works, and the next debate moves
        await pilot.press("q")
        await settle(pilot, lambda: not app.is_running)
