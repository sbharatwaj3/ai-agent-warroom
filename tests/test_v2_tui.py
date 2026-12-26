"""The second act on screen: gate, floor in four rooms, duel, debrief."""

import asyncio

import pytest
import tui_script
from build_script import C, G, P, S, debrief, script, state_at
from test_guide import PaperDesk, office
from test_tui import seen, settle
from tui_script import FrozenClock

from crucible.contracts import (
    AgentId,
    ArenaEvent,
    ArenaMode,
    BuildDebrief,
    ExecutionPlan,
    GateDecision,
    PipelineEntryKind,
)
from crucible.tui import WarRoomApp
from crucible.tui import factory_canvas as shared
from crucible.tui.arena_canvas import Canvas
from crucible.tui.build_state import BuildState
from crucible.tui.build_story import happening, step_of
from crucible.tui.debrief_screen import DebriefScreen
from crucible.tui.duel_panel import draw_duel
from crucible.tui.factory_canvas import Floor
from crucible.tui.floor import FLOORS, FloorScreen
from crucible.tui.launch_gate import LaunchGateScreen
from crucible.tui.order import OrderScreen
from crucible.tui.reveal import RevealScreen
from crucible.tui.theme import THEMES

SIZES = [(100, 30), (160, 44)]


class BuildScript(tui_script.ScriptedSession):
    """A scripted build that waits at its gate for a real answer."""

    def __init__(self, events, mode=ArenaMode.WARROOM, hold=False):
        super().__init__(events, mode, hold=hold)
        self.decision: GateDecision | None = None
        self.decided = asyncio.Event()

    async def run(self, on_event):
        for event in self.events:
            if event.event_type == "gate_decided":
                await self.decided.wait()
                event = event.model_copy(update={"payload": self.decision.model_dump()})
                await on_event(event)
                if not self.decision.approved:
                    await on_event(ArenaEvent(timestamp_ms=1, event_type="run_completed", payload={"export_dir": "", "duration_ms": 1}))
                    return
                continue
            await on_event(event)
        if self.hold:
            await asyncio.Event().wait()

    async def decide(self, decision):
        self.decision = decision
        self.decided.set()


def text_of(c: Canvas) -> str:
    return "\n".join(c.line(y) for y in range(c.h))


def painted(mode: ArenaMode, t: float, size=(160, 39)) -> str:
    c = Canvas(*size)
    FLOORS[mode].draw(c, Floor(state_at(t), t, int(t * 1000)))
    return text_of(c)


# --- what the state makes of the events --------------------------------------------------------------


def test_a_part_goes_through_its_life():
    seen_statuses = [state_at(t).parts["quiet-hours"].status(t) for t in (10, 17, 24, 29.5, 34.5, 45)]
    assert seen_statuses == [S.PENDING, S.BUILDING, S.GAUNTLET, S.BOUNCED, S.GAUNTLET, S.MERGED]


def test_a_part_never_looks_finished_before_it_is():
    assert state_at(16.8).parts["presence"].level(16.8) < 0.9
    assert state_at(500).parts["lamp"].level(500) == 1
    long = state_at(19, extra=[ArenaEvent(timestamp_ms=17_000 + i, event_type="node_tool_activity", node_id="presence", agent=G,
                                          payload={"kind": "edit", "target": "x.py", "ok": True}) for i in range(60)])  # fmt: skip
    assert long.parts["presence"].level(4000) <= 0.95


def test_a_burst_of_events_is_still_one_thing_after_another():
    state = BuildState()
    for event in script():
        state.apply(event, 100.0)  # all at once, as after a pause
    steps = [s for s in state.parts["quiet-hours"].steps if s.at >= 100]
    assert [s.at for s in steps] == sorted(s.at for s in steps)
    assert steps[-1].status is S.MERGED and steps[-1].at <= 108


def test_the_columns_follow_what_stands_on_what():
    ids = [[p.id for p in column] for column in state_at(10).columns()]
    assert ids == [["foundation"], ["presence", "knock", "quiet-hours"], ["lamp"], ["assembly"]]


def test_a_plan_that_goes_round_in_circles_is_still_drawn():
    state = state_at(4)
    state.parts["presence"].depends_on = ["lamp"]
    assert sum(map(len, state.columns())) == 6


def test_who_did_what_is_counted():
    state = state_at(200)
    assert state.joined_by == {C: 4, G: 1, P: 1} and state.breaks_by == {G: 1}
    assert state.debrief.total_tests_passed == 47 and state.finished


def test_a_resumed_build_shows_what_already_stands():
    events = script()
    for event in events:
        if event.event_type == "plan_created":
            event.payload["plan"]["tasks"][0] |= {"status": "MERGED", "commit_sha": "abcdef123", "files_changed": ["a.py"]}
    state = BuildState()
    for event in events[:3]:
        state.apply(event, 1.0)
    base = state.parts["foundation"]
    assert base.status(5) is S.MERGED and base.level(5) == 1 and base.commit == "abcdef1"


def test_a_part_started_over_is_empty_again():
    again = ArenaEvent(timestamp_ms=20_000, event_type="node_status", node_id="presence",
                       payload={"status": "PENDING", "bounce": 0, "max_bounces": 2, "builder": None, "reviewer": None, "files": 0, "reason": ""})  # fmt: skip
    state = state_at(20.5, extra=[again])
    assert state.parts["presence"].level(25) < 0.05


def test_a_resting_model_comes_back():
    back = ArenaEvent(timestamp_ms=58_000, event_type="provider_cooldown", agent=G,
                      payload={"status": "HEALTHY", "until_ms": 0, "reason": "", "moved_to": None})  # fmt: skip
    assert G in state_at(57).rests and G not in state_at(59, extra=[back]).rests


# --- the words ---------------------------------------------------------------------------------------


def test_there_is_a_plain_sentence_for_every_moment():
    said = set()
    for tenth in range(0, 1000, 7):
        t = tenth / 10
        words = happening(Floor(state_at(t), t))
        assert words.endswith((".", "..")) and words[0].isupper(), words
        assert not any(code in words for code in (*(s.value for s in S), "node", "worktree", "gauntlet")), words
        said.add(words)
    assert len(said) > 12


def test_the_sentence_names_the_proof():
    words = happening(Floor(state_at(29), 29))
    duel_away = state_at(27.9)
    assert "Duel for Knock" in words
    assert "Gemini did not write Quiet hours" in happening(Floor(duel_away, 24)) or "tries to break" in happening(Floor(duel_away, 24))


def test_the_steps_only_go_forward():
    steps = [step_of(state_at(t), t) for t in (1, 4, 9, 40, 78, 100)]
    assert steps == [1, 2, 3, 3, 4, 5]


def test_all_models_resting_is_said_as_it_is():
    events = [ArenaEvent(timestamp_ms=11_000, event_type="provider_cooldown", agent=a,
                         payload={"status": "COOLDOWN", "until_ms": 0, "reason": "", "moved_to": None}) for a in (C, G, P)]  # fmt: skip
    state = state_at(14.9, extra=events)
    for part in state.parts.values():
        if part.status(30) is not S.MERGED:
            part.steps = part.steps[:1]
    assert "goes on by itself" in happening(Floor(state, 40))


# --- the four rooms ----------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [(100, 25), (160, 39), (80, 19), (220, 55)])
@pytest.mark.parametrize("mode", ArenaMode)
def test_every_room_draws_every_moment(mode, size):
    for t in (0.5, 4, 9.5, 17, 23.3, 27.6, 29, 45, 55.5, 70, 85, 95):
        text = painted(mode, t, size)
        if t > 9 and size[0] >= 100:
            for title in ("Quiet hours", "Knock", "Who is free"):
                assert title in text, (t, title)


@pytest.mark.parametrize("mode", ArenaMode)
def test_status_never_hangs_on_colour_alone(mode):
    assert "GPT attacks it" in painted(mode, 24)
    assert "broken, fix 1 of 2" in painted(mode, 30)
    assert "joined" in painted(mode, 30)
    assert "waits for" in painted(mode, 30)
    assert "cross" in painted(mode, 30)  # why it broke, in words


@pytest.mark.parametrize("mode", ArenaMode)
def test_a_resting_model_says_until_when(mode, monkeypatch):
    monkeypatch.setattr(shared, "WALL_CLOCK", lambda: 1_798_300_000 - 600)
    assert "resting until" in painted(mode, 60)


def test_the_rooms_look_nothing_like_each_other():
    grids = []
    for mode in ArenaMode:
        c = Canvas(160, 39)
        FLOORS[mode].draw(c, Floor(state_at(24), 24))
        grids.append([ch != " " for ch in c.ch])
    for i, a in enumerate(grids):
        for b in grids[i + 1 :]:
            assert sum(x != y for x, y in zip(a, b, strict=True)) > 1000


def test_many_parts_and_one_model_still_fit():
    events = script()
    plan = ExecutionPlan.model_validate(events[1].payload["plan"])
    extra = [plan.tasks[1].model_copy(update={"node_id": f"extra-{i}", "title": f"Extra part {i}"}) for i in range(3)]
    plan.tasks[2:2] = extra
    events[1].payload["plan"] = plan.model_dump(mode="json")
    events[0].payload["agents"] = ["claude"]
    state = BuildState()
    for event in events[:20]:
        state.apply(event, event.timestamp_ms / 1000)
    for mode in ArenaMode:
        for size in ((100, 25), (160, 39)):
            c = Canvas(*size)
            FLOORS[mode].draw(c, Floor(state, 18))
            assert "Extra" in text_of(c)


# --- the duel ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("size", [(100, 25), (160, 39), (80, 19)])
@pytest.mark.parametrize("mode", ArenaMode)
def test_the_duel_shows_nine_results_and_a_winner(mode, size):
    for t in (28.5, 33, 42, 46, 47.5, 52):
        c = Canvas(*size)
        draw_duel(c, state_at(t).parts["knock"], Floor(state_at(t), t), THEMES[mode])
    text = text_of(c)
    assert text.count("HELD") == 7 and text.count("BROKEN") == 2
    assert "WINS" in text and "96 ms" in text and "412 ms" in text


def test_a_duel_of_two_is_drawn_too():
    state = state_at(44)
    duel = state.parts["knock"].duel
    duel.contestants = [C, P]
    c = Canvas(160, 39)
    draw_duel(c, state.parts["knock"], Floor(state, 44), THEMES[ArenaMode.WARROOM])
    assert "Gemini" not in text_of(c)


# --- the app -----------------------------------------------------------------------------------------


def keys_of(app) -> str:
    return str(app.screen.query_one("#keys").shown)


@pytest.mark.parametrize("size", SIZES)
async def test_the_gate_asks_and_the_answer_reaches_the_build(size):
    session = BuildScript(script())
    app = WarRoomApp(session, clock=FrozenClock(10))
    async with app.run_test(size=size) as pilot:
        await settle(pilot, lambda: isinstance(app.screen, LaunchGateScreen) and app.floor().s.gate_open)
        app._time.t = 20
        app.tick()
        await pilot.pause()
        text = " ".join(seen(app).split())
        for words in ("Your build is ready to start", "Shared base", "Quiet hours", "The fourth knock", "It goes into a new folder"):
            assert words in text, words
        assert app.screen.chosen == "knock" and app.screen.duels == {"knock"}
        await pilot.press("d", "right", "d", "slash", *"no server", "enter")
        await settle(pilot, lambda: app.screen.rules == ["no server"])
        await pilot.press("enter")
        await settle(pilot, lambda: session.decision is not None)
        assert session.decision.approved and session.decision.constraints == ["no server"]
        assert "knock" not in session.decision.duels and len(session.decision.duels) == 1
        await settle(pilot, lambda: isinstance(app.screen, FloorScreen))


async def test_stopping_at_the_gate_builds_nothing():
    session = BuildScript(script())
    app = WarRoomApp(session, desk=PaperDesk())
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: isinstance(app.screen, LaunchGateScreen) and app.floor().s.gate_open)
        await pilot.press("s")
        await settle(pilot, lambda: type(app.screen).__name__ == "HomeScreen")
        assert session.decision.approved is False


async def test_the_base_and_the_assembly_cannot_be_duels():
    session = BuildScript(script())
    app = WarRoomApp(session)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: isinstance(app.screen, LaunchGateScreen) and app.floor().s.gate_open)
        app.tick()
        app.screen.chosen = "assembly"
        await pilot.press("d")
        app.tick()
        assert app.screen.duels == {"knock"} and "duel" not in keys_of(app)


@pytest.mark.parametrize("mode", ArenaMode)
async def test_the_floor_takes_rules_and_shows_a_part(mode):
    events = script(mode=mode)
    session = BuildScript([e for e in events if e.timestamp_ms < 27_900], mode, hold=True)
    session.decision, _ = GateDecision(approved=True, duels=["knock"]), session.decided.set()
    app = WarRoomApp(session)
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: isinstance(app.screen, FloorScreen))
        await pilot.press("right")
        await settle(pilot, lambda: "Esc closes" in seen(app))
        assert app.screen.chosen == "foundation"
        await pilot.press("escape", "slash", *"!keep it small", "enter")
        await settle(pilot, lambda: session.directives)
        assert session.directives == [("keep it small", True)]
        await pilot.press("m")
        assert app.mode is not mode
        await pilot.press("question_mark")
        await settle(pilot, lambda: "Proof, not opinions" in seen(app))
        await pilot.press("escape", "t")
        await settle(pilot, lambda: "What happened so far" in seen(app))


@pytest.mark.parametrize("size", SIZES)
async def test_the_result_opens_by_itself_once(size):
    session = BuildScript(script())
    session.decision, _ = GateDecision(approved=True), session.decided.set()
    clock = FrozenClock(5)
    app = WarRoomApp(session, clock=clock)
    async with app.run_test(size=size) as pilot:
        await settle(pilot, lambda: app.floor().s.finished)
        assert isinstance(app.screen, FloorScreen)
        clock.t = 60
        app.tick()
        await settle(pilot, lambda: isinstance(app.screen, DebriefScreen))
        clock.t = 66
        app.tick()
        await pilot.pause()
        text = " ".join(seen(app).split())
        assert "is built, and 47 tests pass" in text and "C:/builds/porch-light" in text
        await pilot.press("v")
        assert isinstance(app.screen, FloorScreen)
        app.tick()
        await pilot.pause()
        assert isinstance(app.screen, FloorScreen)  # it does not push itself on you again
        await pilot.press("b")
        assert isinstance(app.screen, DebriefScreen)


async def test_a_debrief_is_honest_about_what_is_missing():
    state = state_at(200)
    state.debrief = debrief(escalated=True)
    state.debrief.unreviewed_nodes = ["presence"]
    page = DebriefScreen(state, 0).page()
    assert "The lamp** could not be finished" in page and "Everything together** was not started" in page
    assert "warroom resume r1" in page and "Not attacked by anybody" in page and "Who is free" in page


async def test_a_feature_says_how_to_take_it_and_how_to_drop_it():
    state = state_at(200, PipelineEntryKind.FEAT)
    page = DebriefScreen(state, 0).page()
    assert "git merge crucible/holiday-hours" in page and "git branch -D crucible/holiday-hours" in page
    assert "untouched" in page


async def test_a_reader_of_the_idea_is_not_pulled_away():
    """In `ship` the build is planned while the winner is on show; Enter leads to it."""
    first = [e for e in tui_script.script() if e.event_type != "run_completed"]
    late = first[-1].timestamp_ms
    second = [e.model_copy(update={"timestamp_ms": e.timestamp_ms + late}) for e in script()[:3]]
    session = BuildScript([*first, *second], hold=True)
    app = WarRoomApp(session)
    app.explain = False
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: isinstance(app.screen, RevealScreen) and app.floor().s.gate_open)
        await pilot.press("space", "space")
        await settle(pilot, lambda: "watch it being built" in keys_of(app))
        await pilot.press("enter")
        await settle(pilot, lambda: isinstance(app.screen, LaunchGateScreen))


async def test_a_fatal_error_is_on_the_floor():
    events = [e for e in script() if e.timestamp_ms < 20_000 and e.event_type != "gate_decided"]
    app = WarRoomApp(BuildScript([], hold=True))
    async with app.run_test(size=(100, 30)) as pilot:
        for event in events:
            await app.event_sink(event)
        await app.event_sink(ArenaEvent(timestamp_ms=20_100, event_type="run_error", summary="Git is not installed.", payload={"fatal": True}))
        await pilot.pause()
        app.tick()
        await pilot.pause()
        assert "Git is not installed." in seen(app)


# --- ordering a build --------------------------------------------------------------------------------


class BuildDesk(PaperDesk):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.orders = []

    def build(self, kind, spec, **kw):
        self.orders.append((kind, spec, kw))
        return BuildScript([], hold=True)


@pytest.mark.parametrize("size", SIZES)
async def test_a_plan_from_a_file_can_be_ordered(size, tmp_path):
    plan = tmp_path / "plan.md"
    plan.write_text("# A clock\nIt ticks.", encoding="utf-8")
    app, _ = office()
    app.desk = desk = BuildDesk()
    async with app.run_test(size=size) as pilot:
        await pilot.press("b")
        assert isinstance(app.screen, OrderScreen)
        app.screen.query_one("#place").value = str(plan)
        await pilot.press("enter")
        await settle(pilot, lambda: app.screen.step == 1)
        await pilot.press("enter", "enter")
        await settle(pilot, lambda: "It ticks" in seen(app))
        assert "Nothing is built before you have seen it" in " ".join(seen(app).split())
        await pilot.press("enter")
        await settle(pilot, lambda: desk.orders)
    kind, spec, kw = desk.orders[0]
    assert kind is PipelineEntryKind.BUILD and "It ticks." in spec and kw["folder"] == ""


async def test_a_feature_needs_a_folder_that_exists_and_words(tmp_path):
    app, _ = office()
    app.desk = desk = BuildDesk()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("b")
        app.screen.query_one("#kind").index = 1
        app.screen.query_one("#topic").focus()
        await pilot.press("enter")
        await settle(pilot, lambda: "Name the folder of your project" in seen(app))
        app.screen.query_one("#place").value = str(tmp_path / "nowhere")
        await pilot.press("enter")
        await settle(pilot, lambda: "There is no folder" in seen(app))
        app.screen.query_one("#place").value = str(tmp_path)
        await pilot.press("enter")
        await settle(pilot, lambda: "Write what should be new" in seen(app))
        app.screen.query_one("#topic").text = "Holiday hours"
        await pilot.press("enter", "enter", "enter", "enter")
        await settle(pilot, lambda: desk.orders)
    assert desk.orders[0][0] is PipelineEntryKind.FEAT and desk.orders[0][2]["folder"] == str(tmp_path.resolve())


def test_old_debriefs_still_load():
    assert BuildDebrief.model_validate(debrief().model_dump(mode="json")).final_branch == "main"
    assert AgentId.CLAUDE in state_at(5).agents


async def test_the_demo_goes_on_with_a_build_when_asked():
    app, desk = office()
    debate = tui_script.script()

    class Demo(PaperDesk):
        def build_champion(self, blueprint, mode, demo=False):
            assert demo and blueprint.codename
            return BuildScript(script())

    app.desk = Demo()
    app.explain = False
    async with app.run_test(size=(120, 36)) as pilot:
        app.begin(tui_script.ScriptedSession(debate))
        await settle(pilot, lambda: isinstance(app.screen, RevealScreen) and app.state.finished)
        await pilot.press("space", "space")
        await settle(pilot, lambda: "watch it being built" in keys_of(app))
        await pilot.press("enter")
        await settle(pilot, lambda: isinstance(app.screen, LaunchGateScreen) and app.floor().s.gate_open)
        await pilot.press("s")
        await settle(pilot, lambda: type(app.screen).__name__ == "HomeScreen")


async def test_a_stopped_build_can_be_gone_on_with_from_the_list():
    from crucible.contracts import IdeationBrief
    from crucible.engine.store import Store

    store = Store()
    ids = [store.create_run(IdeationBrief(topic=topic), mock=False) for topic in ("a lamp", "a clock")]
    store.finish_run(ids[0], "aborted", 10)
    store.finish_run(ids[1], "completed", 10)
    store.close()

    class Shelf(PaperDesk):
        went_on = None

        def unfinished(self):
            return {ids[0]}

        def resume(self, run_id):
            self.went_on = run_id
            return BuildScript([], hold=True)

    app, _ = office()
    app.desk = desk = Shelf()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("p")
        await settle(pilot, lambda: "did not finish, but can go on" in seen(app) and "built" in seen(app))
        assert "go on building" not in keys_of(app)  # the newest one is done
        await pilot.press("g")
        assert desk.went_on is None
        await pilot.press("down")
        await settle(pilot, lambda: "go on building" in keys_of(app))
        await pilot.press("g")
        await settle(pilot, lambda: desk.went_on == ids[0])
