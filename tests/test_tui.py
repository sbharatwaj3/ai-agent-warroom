import ast
import asyncio
import re
import time
from pathlib import Path

import pytest
from tui_script import BUILD_PROMPT, CONCEPTS, FrozenClock, ScriptedSession, script

from crucible.contracts import (
    TAG_WORDS,
    AgentId,
    AgentVisualState,
    ArenaEvent,
    ArenaMode,
    RoundKind,
    RuleCode,
)
from crucible.tui import WarRoomApp
from crucible.tui import state as state_module
from crucible.tui.arena_canvas import BOLD, STRIKE, Canvas, contrast, mix
from crucible.tui.lettering import BIG, SMALL, banner_width, draw_banner
from crucible.tui.reel import Reel
from crucible.tui.reveal import saved_in, tidy
from crucible.tui.stages import STAGES
from crucible.tui.state import ArenaState
from crucible.tui.text import cells, fit, flow, short_url, tail, wrap
from crucible.tui.theme import THEMES, View
from crucible.tui.widgets import WhisperBar


def play(events, until=None, now=None) -> ArenaState:
    s = ArenaState()
    for e in events:
        s.apply(e, now)
        if until and until(e):
            break
    return s


def is_type(name, nth=1):
    seen = 0

    def check(e):
        nonlocal seen
        seen += e.event_type == name
        return seen == nth

    return check


# --- state ---------------------------------------------------------------------------------------


def test_state_has_no_textual_or_rich_imports():
    tree = ast.parse(Path(state_module.__file__).read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert not [n for n in names if n.startswith(("textual", "rich"))]


def test_a_whole_run_lands_in_state():
    s = play(script())
    assert (s.topic[:9], s.mock, s.round_kind, s.round_index) == ("Something", True, RoundKind.SYNTHESIS, 5)
    assert [c.slot for c in s.concepts.values() if c.alive] == ["α", "γ", "ε"]
    assert s.champion == "γ" and s.unmasked["authors"]["γ"] == "gemini"
    assert s.votes[AgentId.GEMINI].ranking == ["α", "γ", "ε"]
    assert [d.text for d in s.directives.values()] == ["It must work offline"]
    assert s.finished and s.export_dir


def test_attack_drains_integrity_after_the_beam_lands_not_before():
    s = play(script(), is_type("attack_beam"))
    hit, beta = s.hits[-1], s.concepts["β"]
    assert beta.integrity == 60
    assert beta.level(hit.at) == 100
    assert 60 < beta.level(hit.lands + 0.2) < 100
    assert beta.level(hit.lands + 5) == 60


def test_a_burst_of_attacks_is_staged_one_after_another():
    events = [e for e in script() if e.event_type in ("pitch_submitted", "attack_beam")]
    s = play(events, now=10.0)
    starts = [h.at for h in s.hits]
    assert starts == sorted(starts) and len(set(starts)) == len(starts)
    assert starts[-1] < 10 + 16  # a long queue plays faster instead of lagging without end
    assert s.busy_until > starts[-1]


def test_jumping_over_rounds_does_not_queue_old_theatre():
    s = play(script(), now=5.0)
    red_team = [h.at for h in s.hits]
    assert max(red_team) <= 5.0
    assert s.concepts["β"].fallen(5.0)


def test_kill_moves_to_the_graveyard_with_its_reason():
    s = play(script(), is_type("concept_killed"))
    dead = s.graveyard()
    assert [d.slot for d in dead] == ["β"] and "cron job" in dead[0].reason
    assert not dead[0].fallen(dead[0].killed_at) and dead[0].fallen(dead[0].killed_at + 5)


def test_ruling_changes_the_hit_and_the_integrity():
    s = play(script(ArenaMode.TRIBUNAL), is_type("tribunal_ruling", 2))
    ruling, alpha = s.rulings[-1], s.concepts["α"]
    assert ruling.ruling == "SUSTAINED" and ruling.examiner is AgentId.GEMINI
    assert ruling.prosecutor is AgentId.GPT
    assert alpha.integrity == 88 and alpha.level(ruling.at) == 100 and alpha.level(ruling.at + 3) == 88


def test_rules_remember_when_they_fired():
    s = play(script(), is_type("rule_triggered"))
    assert s.rules[RuleCode.BLIND_ORIGIN].label == "Authors hidden"


def test_agent_shows_its_newest_words_whether_chunks_are_deltas_or_whole():
    s = ArenaState()

    def say(text):
        s.apply(ArenaEvent(timestamp_ms=0, event_type="agent_stream_chunk", agent=AgentId.GPT, detail=text))

    say("One binary")
    say("One binary, no server.")
    assert s.agents[AgentId.GPT].line == "One binary, no server."
    say("Then a queue.")
    say("New thought.")
    assert s.agents[AgentId.GPT].line == "One binary, no server. Then a queue. New thought."


def test_search_becomes_the_agents_line_and_joins_the_ticker():
    s = play(script(), is_type("web_search"))
    assert s.agents[AgentId.GEMINI].line == "automatic standup from git commits"
    assert s.agents[AgentId.GEMINI].state is AgentVisualState.SEARCHING_WEB
    assert s.searches[-1].kind == "search"


def test_error_stops_the_agent_and_fatal_is_kept():
    s = ArenaState()
    s.apply(ArenaEvent(timestamp_ms=0, event_type="run_error", agent=AgentId.GPT, summary="codex: not logged in",
                       payload={"fatal": False}))
    assert s.agents[AgentId.GPT].state is AgentVisualState.ERROR and s.fatal is None
    s.apply(ArenaEvent(timestamp_ms=0, event_type="run_error", summary="Two agents are out", payload={"fatal": True}))
    assert s.fatal == "Two agents are out" and s.finished


def test_moment_is_the_newest_scene_on_stage():
    s = play(script())
    first = s.hits[0]
    assert s.moment(first.at - 0.01) is None
    assert s.moment(first.at)[:2] == ("hit", first)  # words and beam are about the same attack
    beta = s.concepts["β"]
    assert s.moment(beta.killed_at)[:2] == ("kill", beta)
    assert s.moment(1e9)[0] == "crown"


def test_events_about_unknown_slots_are_ignored():
    s = ArenaState()
    for e in script():
        if e.event_type in ("attack_beam", "concept_killed", "concept_mutated", "tribunal_ruling", "champion_crowned"):
            s.apply(e)
    assert not s.concepts and not s.hits


def test_verdicts_are_people_words():
    s = play(script(ArenaMode.TRIBUNAL))
    assert {h.tag for h in s.hits} <= set(TAG_WORDS.values())
    assert s.rulings[0].tag == "clone found" and s.rulings[0].delta == 0 and s.rulings[1].delta == -12


def test_a_kill_drains_the_bar_to_nothing():
    s = play(script(), is_type("concept_killed"))
    beta = s.graveyard()[0]
    assert beta.level(beta.killed_at) == 52 and beta.level(beta.killed_at + 2) == 0


def test_mutations_lose_their_attack_id_and_know_when_they_are_a_dispute():
    epsilon = play(script()).concepts["ε"]
    first, second = epsilon.changes
    assert first.attack_id == "A4" and first.rejected and first.text.startswith("the halfway thought")
    assert second.attack_id == "A8" and not second.rejected and second.text.startswith("Stores the last")
    s = play(script(), is_type("concept_mutated"))
    note = ArenaEvent(timestamp_ms=0, event_type="concept_mutated", target_slot="γ", payload={
        "codename": "Tidewrack", "one_liner": "x", "mutation_log": ["Unchanged: no legal answer"], "integrity": 80})
    s.apply(note)
    assert s.concepts["γ"].changes[0].attack_id is None


def test_a_rebuilt_pitch_is_struck_first_and_then_arrives():
    s = play(script())
    gamma = s.concepts["γ"]
    at = gamma.mutated.at
    assert gamma.pitch(at - 0.1)[:2] == (CONCEPTS["γ"][1], False)
    assert gamma.pitch(at + 0.5)[:2] == (CONCEPTS["γ"][1], True)
    text, struck, shown = gamma.pitch(at + 1.6)
    assert text.startswith("Abandoned") and not struck and 0 < shown < len(text)
    assert gamma.pitch(at + 9)[2] >= len(text)
    assert gamma.gained == 20


def test_the_agent_on_stage_is_the_one_whose_hit_is_showing():
    s = play(script())
    for hit in s.hits[:3]:
        assert s.acting(hit.at + 0.1) == (hit.agent, "attacking", hit.slot)
    assert s.acting(s.hits[-1].at + 30) is None
    ballot = s.votes[AgentId.GEMINI]
    assert s.acting(ballot.cue.at)[:2] == (AgentId.GEMINI, "voting")


def test_the_blueprint_grows_without_naming_a_writer():
    s = play(script(), lambda e: e.rule is RuleCode.IDENTITY_UNMASK)
    assert s.writing and s.draft.startswith("One binary, one SQLite file")
    assert [q.text for q in s.draft_searches] == ["git for-each-ref committerdate stale"]
    assert all(q.agent for q in s.searches)
    assert not play(script()).writing


def test_the_fix_is_the_answer_to_the_attack_that_forced_it():
    s = play(script())
    hit, change = s.fix()
    assert (hit.id, hit.agent) == ("A6", AgentId.GPT) and change.text.startswith("Anything released")
    s.unmasked["saving_attack_id"] = None
    assert s.fix() is None


def test_the_reason_comes_from_a_judge_who_put_the_winner_first():
    s = play(script())
    assert s.reason().voter in (AgentId.CLAUDE, AgentId.GPT) and s.reason().ranking[0] == "γ"


def test_a_ballot_keeps_only_slots_that_exist():
    s = play(script(), is_type("finalists_masked"))
    for ranking in ([], ["x"], ["γ", "x"]):
        s.apply(ArenaEvent(timestamp_ms=60_000, event_type="vote_cast", agent=AgentId.GPT,
                           payload={"ranking": ranking, "scores": {}, "rationale": ""}))
    assert [b.ranking for b in s.votes.values()] == [["γ"]]


def test_a_restarted_round_says_so():
    s = ArenaState()
    s.apply(ArenaEvent(timestamp_ms=0, event_type="round_started", round_kind=RoundKind.RED_TEAM,
                       payload={"index": 2, "title": "Red team", "restart": True}))
    assert s.round_title == "Red team, restarted"


def test_hostile_text_is_flattened_to_one_clean_line():
    assert state_module.clean("a\n\n b\tc\x1b[31m\u202e  [bold]x[/]") == "a b c[31m [bold]x[/]"




# --- text and canvas -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "width", "expected"),
    [
        ("Reads merged pull requests", 40, "Reads merged pull requests"),
        ("Reads merged pull requests", 16, "Reads merged…"),
        ("Incomprehensibilities", 8, "Incompr…"),
        ("", 5, ""),
        ("abc", 0, ""),
        ("日本語テキスト", 7, "日本語…"),
    ],
)
def test_fit_cuts_at_a_word(text, width, expected):
    assert fit(text, width) == expected and cells(expected) <= max(width, 0)


def test_wrap_marks_what_it_drops_and_never_exceeds_the_width():
    text = "The cited action closes work without asking anyone " + "x" * 90
    for width in (8, 20, 33):
        lines = wrap(text, width, 3)
        assert len(lines) == 3 and max(map(cells, lines)) <= width and lines[-1].endswith("…")
    assert wrap("short", 20, 3) == ("short",)
    assert wrap("", 20, 3) == ()


def test_tail_keeps_the_newest_words():
    assert tail("one two three four five", 12, 1) == ("…four five",)
    assert tail("one two", 12, 2) == ("one two",)


def test_flow_reads_markdown_as_paragraphs():
    rows = flow("# Plan\n\nOne **bold** step with `code`.\n- first\n\n\n## Next", 14)
    assert rows == [("Plan", True), ("", False), ("One bold step", False), ("with code.", False), ("· first", False),
                    ("", False), ("Next", True)]  # fmt: skip


def test_short_url_drops_the_noise():
    assert short_url("https://www.github.com/actions/stale/", 40) == "github.com/actions/stale"
    assert short_url("https://github.com/tmux-plugins/tmux-resurrect", 31) == "github.com/…/tmux-resurrect"
    assert short_url("https://github.com/tmux-plugins/tmux-resurrect", 18) == "…/tmux-resurrect"


def test_canvas_clips_everything_at_its_edges():
    c = Canvas(10, 3)
    c.clear(0)
    c.fill(8, -1, 99, 99, 5)
    c.text(-2, 0, "hello", 1)
    c.text(7, 1, "hello", 1, attr=BOLD)
    c.text(0, 9, "hello", 1)
    c.px(-1, 0, 7)
    c.px(9, 5, 7)
    assert [c.line(y) for y in range(3)] == ["llo       ", "       hel", "         ▀"]


def test_every_row_is_exactly_as_wide_as_the_canvas_even_with_wide_characters():
    c = Canvas(10, 3)
    c.clear(0)
    c.text(0, 0, "日本🎯", 1)
    c.text(1, 0, "x", 1)  # lands on the right half of 日
    c.text(9, 1, "日", 1)  # does not fit
    c.text(0, 2, "🎯", 1)
    c.text(0, 2, "x", 1)  # lands on its left half
    c.flush()
    assert [strip.cell_length for strip in c.strips] == [10, 10, 10]
    assert [cells("".join(s.text for s in strip)) for strip in c.strips] == [10, 10, 10]


def test_flush_reports_only_the_cells_that_changed():
    c = Canvas(20, 5)
    for text, expected in (("one", 5), ("one", 0), ("two", 1)):
        c.clear(0)
        c.text(4, 2, text, 0xFFFFFF, attr=STRIKE)
        dirty = c.flush()
        assert len(dirty) == expected
    assert dirty == [(2, 4, 7)]


def test_two_pixels_share_a_cell():
    c = Canvas(2, 1)
    c.clear(0)
    c.px(0, 0, 0xFF0000)
    c.px(0, 1, 0x00FF00)
    assert (c.line(0)[0], c.fg[0], c.bg[0]) == ("▀", 0xFF0000, 0x00FF00)
    assert mix(0x000000, 0xFF8000, 0.5) == 0x7F4000


@pytest.mark.parametrize("font", [BIG, SMALL])
def test_banner_draws_letters_and_reports_its_width(font):
    c = Canvas(60, 6)
    c.clear(0)
    draw_banner(c, 0, 0, "K.O. 9!", 0xFFFFFF, font)
    used = max(len(c.line(y).rstrip()) for y in range(6))
    assert used == banner_width("K.O. 9!", font)
    assert banner_width("λ☃", font) is None  # no such letters: the caller sets it as text


def test_contrast_matches_wcag():
    assert round(contrast(0, 0xFFFFFF), 1) == 21.0


# --- the four stages -----------------------------------------------------------------------------

MODES = list(ArenaMode)
NASTY = "[bold red]x[/] [/] \n\r\x1b[2J 日本語 🎯 " + "pneumonoultramicroscopic" * 12


def moments(mode) -> dict[str, float]:
    """Times (seconds) worth looking at in the scripted run."""
    s = play(script(mode))
    hit, dead = s.hits[1], s.graveyard()[0]
    return {
        "opening": 0.2,
        "searching": 9.0,
        "writing": 14.0,
        "beam": hit.at + 0.3,
        "impact": hit.lands + 0.2,
        "ruling": s.rulings[0].at + 0.5 if s.rulings else hit.lands + 1.0,
        "kill": dead.killed_at + 0.9,
        "finals": min(b.cue.at for b in s.votes.values()) + 0.5,
        "champion": s.crowned.at + 1.9,
        "over": s.last_ms / 1000 + 60,
    }


def frame(mode, size, at, events=None) -> Canvas:
    s = ArenaState()
    for e in events or script(mode):
        if e.timestamp_ms <= at * 1000:
            s.apply(e)
    c = Canvas(*size)
    STAGES[mode].draw(c, View(s, at, int(at * 1000)))
    c.flush()
    return c


def words(c: Canvas) -> str:
    return "\n".join(c.line(y) for y in range(c.h))


@pytest.mark.parametrize("mode", MODES)
def test_every_mode_draws_every_moment_at_every_size(mode):
    for name, at in moments(mode).items():
        for size in ((100, 28), (160, 42), (120, 34), (80, 22), (40, 9), (230, 60)):
            c = frame(mode, size, at)
            assert all(cells("".join(s.text for s in strip)) == size[0] for strip in c.strips), (name, size)


@pytest.mark.parametrize("mode", MODES)
def test_an_empty_state_still_draws(mode):
    c = Canvas(100, 28)
    STAGES[mode].draw(c, View(ArenaState(), 0.0))


@pytest.mark.parametrize("mode", MODES)
def test_hostile_and_endless_text_is_shown_literally_and_stays_in_place(mode):
    events = []
    for e in script(mode, topic=NASTY):
        p = {k: NASTY if k in ("codename", "one_liner", "demo_moment", "killing_argument", "demanded_fix", "reason",
                               "reasoning", "exhibit_url", "rationale", "decided_by", "text", "title") else v
             for k, v in e.payload.items()}  # fmt: skip
        if "evidence_urls" in p:
            p["evidence_urls"] = [NASTY] * 9
        if "mutation_log" in p:
            p["mutation_log"] = [NASTY] * 9
        events.append(e.model_copy(update={"payload": p, "summary": NASTY, "detail": NASTY, "url_or_query": NASTY}))
    for at in moments(mode).values():
        for size in ((100, 28), (160, 42)):
            c = frame(mode, size, at, events)
            assert all(cells("".join(s.text for s in strip)) == size[0] for strip in c.strips)
    assert "[bold red]x[/]" in words(frame(mode, (160, 42), 26.0, events))


def test_the_four_modes_are_different_places():
    at = moments(ArenaMode.WARROOM)["impact"]
    seats = {}
    for mode in MODES:
        c = frame(mode, (160, 42), at)
        rows = words(c).split("\n")
        seats[mode] = tuple(
            next(((y, r.index(CONCEPTS[s][0][:7])) for y, r in enumerate(rows) if CONCEPTS[s][0][:7] in r), None)
            for s in "αγεζ"
        )
    assert len(set(seats.values())) == 4
    assert len({THEMES[m].bg for m in MODES}) == 4


@pytest.mark.parametrize("mode", MODES)
def test_each_stage_answers_who_is_doing_what_and_why(mode):
    s = play(script(mode), is_type("attack_beam", 2))
    now = s.hits[1].lands + 1
    c = Canvas(160, 42)
    STAGES[mode].draw(c, View(s, now))
    text = words(c)
    assert "GPT" in text and "attacking α Decision" in text
    assert "Matching a diff to a prose decision" in text  # the argument itself, not only its tag
    assert "adr.github.io/adr-tooling" in text


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("size", [(100, 28), (160, 42)])
def test_a_fired_rule_is_lit_then_cools(mode, size):
    s = play(script(mode), is_type("rule_triggered"))
    at = s.rules[RuleCode.BLIND_ORIGIN].at

    def look(now):
        c = Canvas(*size)
        STAGES[mode].draw(c, View(s, now))
        i = next(y * c.w + c.line(y).index("Authors hidden") for y in range(c.h) if "Authors hidden" in c.line(y))
        return c.fg[i], c.bg[i], c.at[i]

    assert look(at + 0.1) != look(at + 30)
    assert look(at + 30) == look(at + 60)


def test_a_beam_flies_in_the_war_room_but_never_in_the_studio():
    s = play(script(), is_type("attack_beam"))
    in_flight = s.hits[0].at + 0.3
    hits = s.hits

    def picture(mode, shown):
        s.hits = shown
        c = Canvas(160, 42)
        STAGES[mode].draw(c, View(s, in_flight))
        return c.ch, c.fg, c.bg

    assert picture(ArenaMode.STUDIO, hits) == picture(ArenaMode.STUDIO, [])
    assert picture(ArenaMode.WARROOM, hits) != picture(ArenaMode.WARROOM, [])


@pytest.mark.parametrize("mode", MODES)
def test_the_dead_are_struck_through(mode):
    s = play(script(mode))
    c = Canvas(160, 42)
    STAGES[mode].draw(c, View(s, s.busy_until + 5))
    struck = "".join(ch for ch, at in zip(c.ch, c.at, strict=True) if at & STRIKE)
    assert "Interrupt Ledger" in struck and "Tidewrack" not in struck


def test_tribunal_stamps_a_ruling_and_clears_it():
    s = play(script(ArenaMode.TRIBUNAL), is_type("tribunal_ruling"))
    ruling, gold = s.rulings[0], THEMES[ArenaMode.TRIBUNAL].accent

    def gold_cells(now):
        c = Canvas(160, 42)
        STAGES[ArenaMode.TRIBUNAL].draw(c, View(s, now))
        return c.bg.count(gold)

    assert gold_cells(ruling.at + 0.6) > 160 * 6 > gold_cells(ruling.at + 4) * 3


@pytest.mark.parametrize("mode", MODES)
def test_words_are_legible_on_their_ground(mode):
    t = THEMES[mode]
    for ground in (t.bg, t.raised):
        assert contrast(t.text, ground) >= 4.5 and contrast(t.dim, ground) >= 4.5
        assert contrast(t.damage_text, ground) >= 4.5
        for main, _ in t.agents.values():
            assert contrast(main, ground) >= 4.5
    assert contrast(0xFFFFFF, t.stamp) >= 4.5


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("stop", [("web_search", 9), ("attack_beam", 3), ("concept_killed", 1)])
def test_a_frame_is_cheap(mode, stop):
    s = play(script(mode), is_type(*stop))
    c, start, n = Canvas(160, 42), s.last_at, 15
    STAGES[mode].draw(c, View(s, start))
    c.flush()
    best = 1.0  # the quickest of several runs: a busy machine can only make one slower
    for _ in range(3):
        began = time.process_time()
        for i in range(n):
            STAGES[mode].draw(c, View(s, start + i / 15))
            c.flush()
        best = min(best, (time.process_time() - began) / n)
    assert best < 0.020


def test_an_idle_studio_repaints_nothing():
    s = play(script(ArenaMode.STUDIO), is_type("round_started", 4))
    studio, now, c = STAGES[ArenaMode.STUDIO], s.busy_until + 10, Canvas(160, 42)
    studio.draw(c, View(s, now))
    c.flush()
    assert not studio.moving(View(s, now))
    studio.draw(c, View(s, now + 5))
    assert c.flush() == []


# --- the app -------------------------------------------------------------------------------------


def until(events, name, nth=1):
    check = is_type(name, nth)
    return events[: next(i for i, e in enumerate(events) if check(e)) + 1]


def arena(events=None, mode=ArenaMode.WARROOM, hold=True, **kw):
    """An app over a scripted live session that stays open after its last event."""
    session = ScriptedSession(script(mode) if events is None else events, mode, hold=hold)
    return WarRoomApp(session, **kw), session


async def settle(pilot, condition, tries=200):
    for _ in range(tries):
        if condition():
            return
        await pilot.pause()
        await asyncio.sleep(0.01)  # pause alone can return at once
    raise AssertionError("condition never came true")


def seen(app) -> str:
    """The text of the whole screen, as of the last frame."""
    width, height = app.size
    strips = app.screen._compositor.render_strips()
    return "\n".join("".join(seg.text for seg in strip) for strip in strips[:height])


def keys(app) -> str:
    return app.screen.query_one("#keys").content.plain


class FakeReplay:
    def __init__(self):
        self.paused, self.speed, self.jumps = False, 4.0, []

    def toggle_pause(self):
        self.paused = not self.paused

    def set_speed(self, speed):
        self.speed = max(1.0, min(10.0, speed))

    def jump_to_round(self, kind):
        self.jumps.append(kind)


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("size", [(100, 30), (160, 44)])
async def test_the_app_shows_the_session_in_its_mode(mode, size):
    clock = FrozenClock(5.0)
    app, _ = arena(until(script(mode), "attack_beam", 4), mode, clock=clock)
    async with app.run_test(size=size) as pilot:
        await settle(pilot, lambda: len(app.state.hits) == 4)
        clock.t += 60  # every queued scene has played
        app.tick()
        await pilot.pause()
        assert app.mode is mode
        assert "Something a small" in seen(app) and "Cold Open" in seen(app)
        assert all(cells(line) == size[0] for line in seen(app).split("\n"))


async def test_whisper_sends_soft_and_hard_and_ignores_blanks():
    app, session = arena(until(script(), "round_started"))
    async with app.run_test(size=(100, 30)) as pilot:
        for text in ("no servers", "!drop the web app", "   ", "!", "!  "):
            await pilot.press("slash")
            assert app.focused.id == "whisper"
            app.focused.value = text
            await pilot.press("enter")
            await pilot.pause()
        await settle(pilot, lambda: len(session.directives) == 2)
        assert session.directives == [("no servers", False), ("drop the web app", True)]
        await pilot.press("slash", "escape")
        assert app.focused is None


async def test_hotkeys_stay_silent_while_typing():
    app, session = arena(until(script(), "concept_killed"))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.state.graveyard())
        await pilot.press("slash", *"mgtq")
        assert app.focused.value == "mgtq" and app.mode is ArenaMode.WARROOM
        assert len(app.screen_stack) == 1 or app.screen.query("#whisper")
        assert "Esc" in keys(app) and "mode" not in keys(app)


async def test_m_cycles_the_staging_and_keeps_the_state():
    clock = FrozenClock(5.0)
    app, _ = arena(until(script(), "attack_beam", 6), clock=clock)
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: len(app.state.hits) == 6)
        clock.t += 60
        state, grounds = app.state, []
        for expected in (ArenaMode.TRIBUNAL, ArenaMode.COLOSSEUM, ArenaMode.STUDIO, ArenaMode.WARROOM):
            await pilot.press("m")
            await pilot.pause()
            assert app.mode is expected and app.state is state
            assert "Cold Open" in seen(app)
            grounds.append(app.screen.styles.background.hex)
        assert len(set(grounds)) == 4


async def test_graveyard_and_transcript_open_and_close():
    app, _ = arena(until(script(), "concept_mutated"))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: len(app.state.graveyard()) == 3)
        await pilot.press("g")
        await pilot.pause()
        await settle(pilot, lambda: "Standup Skipper" in seen(app))
        assert "cron job" in seen(app) and "git-standup has printed" in seen(app)
        assert "Gemini wrote" not in seen(app)  # authors are still secret
        await pilot.press("escape", "t")
        await pilot.pause()
        assert "was rebuilt" in seen(app)
        await pilot.press("escape")
        await pilot.pause()
        assert app.screen.query("#whisper")


async def test_the_key_line_lists_only_what_works_now():
    app, _ = arena(until(script(), "round_started"))
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert "add a rule" in keys(app) and "quit" in keys(app)
        for absent in ("graveyard", "pause", "speed", "blueprint"):
            assert absent not in keys(app)
        await pilot.press("p", "plus", "g", "b")  # none of these may do anything yet
        assert app.screen.query("#whisper")


async def test_replay_keys_drive_the_replay_port():
    events = until(script(), "attack_beam", 2)
    app, session = arena(events)
    session.replay = FakeReplay()
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.state.hits)
        await pilot.press("p", "plus", "plus", "minus", "n")
        assert session.replay.paused and session.replay.speed == 5.0
        assert session.replay.jumps == [RoundKind.MUTATE_OR_KILL]
        await pilot.pause()
        assert "pause" in keys(app) or "resume" in keys(app)
        assert "add a rule" not in keys(app) and not app.screen.query_one("#whisper").display
        assert "paused" in seen(app)


async def test_q_asks_once_in_a_live_run_then_kills_the_run():
    app, session = arena(until(script(), "round_started"))
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await pilot.press("q")
        await pilot.pause()
        assert app.is_running and "Stop the run" in seen(app)
        await pilot.press("escape")
        await pilot.pause()
        assert app.screen.query("#whisper") and not session.cleaned_up
        await pilot.press("q")
        await pilot.pause()
        await pilot.press("q")
        await settle(pilot, lambda: not app.is_running)
        assert session.cleaned_up


async def test_closing_the_app_any_other_way_also_waits_for_the_run():
    app, session = arena(until(script(), "round_started"))
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        app.exit()
    assert session.cleaned_up


async def test_q_leaves_at_once_when_the_run_is_over():
    app, _ = arena(hold=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.state.finished)
        await pilot.press("escape", "q")
        await settle(pilot, lambda: not app.is_running)


@pytest.mark.parametrize("mode", [ArenaMode.TRIBUNAL, ArenaMode.STUDIO])
async def test_unmask_opens_the_reveal_and_every_key_on_it_works(mode):
    app, _ = arena(mode=mode)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.screen.query("#unveil") and "any key" in keys(app))
        await pilot.press("space")  # the first key names the author
        assert "blueprint" in keys(app) and not app.screen.settled
        await pilot.press("space")  # the next opens the page
        await settle(pilot, lambda: "Who wrote what" in seen(app) or "pile that has to reach zero" in seen(app))
        text = seen(app)
        assert "Gemini" in text and "GPT" in text and "20260105-091500_something-a-small-team" in text
        await pilot.press("b")
        await settle(pilot, lambda: "Must have" in seen(app))
        await pilot.press("c")
        assert app.clipboard == BUILD_PROMPT
        await pilot.press("g")
        await settle(pilot, lambda: "Gemini wrote" in seen(app))  # now it may be told
        await pilot.press("escape", "escape")
        await pilot.pause()
        assert app.screen.query("#whisper") and "blueprint" in keys(app)
        await pilot.press("b")  # no second show: straight to the page
        await settle(pilot, lambda: "pile that has to reach zero" in seen(app) and "copy" in keys(app))


async def test_r_replays_the_reel_from_the_start_with_replay_keys():
    app, _ = arena(hold=False)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.screen.query("#unveil") and "any key" in keys(app))
        first = app.state
        await pilot.press("space", "space", "r")
        await settle(pilot, lambda: app.state is not first and app.state.topic)
        await pilot.pause()
        assert app.screen.query("#whisper") and not app.state.finished
        await settle(pilot, lambda: "speed" in keys(app))


async def test_the_reveal_plays_in_order():
    clock = FrozenClock(1000.0)
    app, _ = arena(mode=ArenaMode.STUDIO, clock=clock)
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: app.screen.query("#unveil") and app.state.finished)

        async def at(seconds):
            clock.t = 1000.0 + seconds
            app.tick()
            await pilot.pause()
            return seen(app)

        text = await at(3.0)
        assert "Who wrote it?" in text and "Gemini" not in text
        text = await at(7.0)
        assert "wrote it" in text and "Gemini" in text and "forced the fix" not in text
        text = await at(14.0)
        assert "forced the fix" in text and "actions/stale closes abandoned work" in text
        assert "So it changed:" in text and "Anything released comes back once" in text
        clock.t = 1100.0
        app.tick()
        await settle(pilot, lambda: "Why it won" in seen(app))


async def test_a_fatal_error_is_told_plainly():
    events = [*until(script(), "round_started"),
              ArenaEvent(timestamp_ms=900, event_type="run_error", payload={"fatal": True},
                         summary="Two of three agents failed. Run crucible doctor.")]
    app, _ = arena(events)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: "Run crucible doctor." in seen(app))
        assert "Traceback" not in seen(app)


async def test_a_crashing_session_is_told_plainly_too():
    class Broken(ScriptedSession):
        async def run(self, on_event):
            await super().run(on_event)
            raise RuntimeError("no [route] to host")

    app = WarRoomApp(Broken(until(script(), "round_started")))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: "no [route] to host" in seen(app))
        assert "Traceback" not in seen(app)


async def test_an_event_the_ui_cannot_read_never_breaks_the_run():
    odd = ArenaEvent(timestamp_ms=1, event_type="attack_beam", target_slot="α", payload={})
    events = script()
    at = events.index(until(events, "attack_beam")[-1])
    app, _ = arena([*events[:at], odd, *events[at : at + 3]])
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.state.hits)
        assert app.state.fatal is None


async def test_a_stage_that_fails_to_draw_does_not_end_the_run(monkeypatch):
    def broken(canvas, view):
        raise ValueError("bug")

    monkeypatch.setattr(STAGES[ArenaMode.WARROOM], "draw", broken)
    app, session = arena(until(script(), "round_started"))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: "could not be drawn" in seen(app))
        assert app.is_running and not session.cleaned_up


async def test_a_run_on_two_agents_draws_in_every_mode():
    events = [e.model_copy(update={"payload": {**e.payload, "agents": ["claude", "gpt"]}})
              if e.event_type == "run_started" else e for e in script()
              if e.agent is not AgentId.GEMINI and e.target_slot not in ("β", "γ")]  # fmt: skip
    for mode in MODES:
        for at in moments(ArenaMode.WARROOM).values():
            assert "GPT" in words(frame(mode, (100, 28), max(at, 5.0), events))


@pytest.mark.parametrize("mode", MODES)
async def test_resizing_mid_run_works(mode):
    app, _ = arena(until(script(mode), "attack_beam", 5), mode)
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: len(app.state.hits) == 5)
        for size in ((100, 30), (61, 14), (200, 50), (100, 30)):
            await pilot.resize_terminal(*size)
            await settle(pilot, lambda size=size: all(cells(line) == size[0] for line in seen(app).split("\n")))


async def test_the_animation_timer_rests_when_nothing_moves():
    clock = FrozenClock(50.0)
    app, _ = arena(until(script(ArenaMode.STUDIO), "round_started"), ArenaMode.STUDIO, clock=clock)
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: app.state.round_index)
        clock.t += 60
        app.tick()
        assert not app.screen.animating
        app.tick()
        assert app.screen.stage.repainted == 0


async def test_animations_off_gives_a_still_and_complete_picture():
    app, _ = arena(until(script(), "attack_beam", 3))
    app.animation_level = "none"
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: len(app.state.hits) == 3)
        app.tick()
        await pilot.pause()
        assert "gimmick" in seen(app)  # the third hit has already landed
        assert not app.screen.animating
        app.tick()
        assert app.screen.stage.repainted == 0


# --- the brief builder ---------------------------------------------------------------------------


async def test_the_builder_makes_a_brief_with_the_keyboard_alone():
    briefs = []

    def launch(brief):
        briefs.append(brief)
        return ScriptedSession(until(script(brief.mode), "round_started"), brief.mode, hold=True)

    app = WarRoomApp(launch=launch)
    async with app.run_test(size=(100, 30)) as pilot:
        assert app.focused.id == "topic"
        await pilot.press(*"offline maps")
        await pilot.press("tab", *"hiking", "tab", *"no server", "tab", "tab")
        assert app.focused.id == "mode"
        await pilot.press("right")
        assert app.mode is ArenaMode.TRIBUNAL
        await pilot.press("tab", "space", "tab", "right", "tab", "enter")
        await settle(pilot, lambda: briefs and app.screen.query("#whisper"))
        brief = briefs[0]
        assert (brief.topic, brief.domain, brief.constraints) == ("offline maps", "hiking", ["no server"])
        assert brief.mode is ArenaMode.TRIBUNAL and brief.web_research is False and brief.effort == "max"
        assert len(brief.kill_list) == 3
        assert app.mode is ArenaMode.TRIBUNAL


async def test_the_builder_wants_a_topic_and_survives_a_failed_launch():
    def launch(brief):
        raise RuntimeError("no agents [found]")

    app = WarRoomApp(launch=launch, mode=ArenaMode.STUDIO)
    async with app.run_test(size=(100, 30)) as pilot:
        assert app.mode is ArenaMode.STUDIO
        await pilot.press("ctrl+s")
        await settle(pilot, lambda: "Say what they should fight about" in seen(app))
        assert app.focused.id == "topic"
        await pilot.press(*"x", "ctrl+s")
        await settle(pilot, lambda: "no agents [found]" in seen(app))


@pytest.mark.parametrize("size", [(100, 30), (160, 44)])
async def test_the_builder_shows_every_choice(size):
    app = WarRoomApp(launch=lambda brief: None)
    async with app.run_test(size=size) as pilot:
        await pilot.pause()
        text = seen(app)
        for label in ("War room", "Tribunal", "Colosseum", "Studio", "Web research", "Effort", "Start"):
            assert label in text, label


# --- found in review -----------------------------------------------------------------------------


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("size", [(100, 28), (160, 42)])
def test_nothing_on_screen_ties_an_agent_to_an_idea_before_the_unmask(mode, size):
    """Late in the synthesis, when a slip would be easiest: a writer is at work and must stay unnamed."""
    s = play(script(mode), lambda e: e.rule is RuleCode.IDENTITY_UNMASK)
    c, now = Canvas(*size), s.crowned.at + 9
    STAGES[mode].draw(c, View(s, now, int(now * 1000)))
    text = words(c)
    assert "The blueprint is being written" in text
    for name in ("Claude", "Gemini", "GPT"):
        for said in ("wrote", "writes", "writing", "is writing"):
            assert f"{name} {said}" not in text


@pytest.mark.parametrize("mode", MODES)
def test_the_blueprint_round_shows_words_and_searches_that_have_no_agent(mode):
    s = play(script(mode), lambda e: e.rule is RuleCode.IDENTITY_UNMASK)
    now = s.last_at + 12
    for size in ((100, 28), (160, 42)):
        c = Canvas(*size)
        STAGES[mode].draw(c, View(s, now, int(now * 1000)))
        assert "One binary, one SQLite" in words(c) and "committerdate" in words(c)


@pytest.mark.parametrize("mode", MODES)
def test_every_word_on_every_stage_can_be_read(mode):
    faint = set()
    for name, at in moments(mode).items():
        for size in ((100, 28), (160, 42)):
            c = frame(mode, size, at)
            for k, char in enumerate(c.ch):
                if char.isalnum() and contrast(c.fg[k], c.bg[k]) < 2.95:
                    faint.add((name, size, f"{c.fg[k]:06x} on {c.bg[k]:06x}", c.line(k // c.w).strip()[:60]))
    assert not faint


@pytest.mark.parametrize("mode", MODES)
def test_every_mode_says_a_kill_was_the_authors_choice_and_shows_why_the_winner_won(mode):
    s = play(script(mode))
    dead = s.graveyard()[0]
    for size in ((100, 28), (160, 42)):
        c = Canvas(*size)
        STAGES[mode].draw(c, View(s, dead.killed_at + 0.9))
        assert "gave it up" in words(c).lower() and "cron" in words(c)
        STAGES[mode].draw(c, View(s, s.crowned.at + 6))
        text = " ".join(words(c).split())
        assert "put it first" in text and "GPT 1st" in text and "Claude 1st" in text
        assert "own idea" in text


@pytest.mark.parametrize("mode", MODES)
def test_no_attack_ids_or_raw_codes_on_screen(mode):
    for at in moments(mode).values():
        text = words(frame(mode, (160, 42), at))
        assert not re.search(r"\bA\d+:|CLONE_FOUND|GIMMICK_TRAP|FEASIBILITY", text)


@pytest.mark.parametrize("mode", MODES)
def test_an_agent_that_fails_says_why_in_every_mode(mode):
    s = play(script(mode), is_type("round_started", 2))
    s.apply(ArenaEvent(timestamp_ms=int(s.last_ms) + 1, event_type="run_error", agent=AgentId.GPT,
                       summary="codex: not logged in", payload={"fatal": False}))
    c = Canvas(160, 42)
    STAGES[mode].draw(c, View(s, s.last_at + 9))
    assert "codex: not logged in" in words(c)


def test_marks_that_take_no_cell_stay_on_their_letter():
    c = Canvas(12, 1)
    c.clear(0)
    c.text(0, 0, "ที่นี่ x", 1)
    c.flush()
    assert "".join(seg.text for seg in c.strips[0]).startswith("ที่นี่ x")
    assert cells("".join(seg.text for seg in c.strips[0])) == 12


def test_the_old_name_stays_until_the_rebuild_is_on_stage():
    s = play(script(), is_type("concept_killed", 3))
    s.apply(ArenaEvent(timestamp_ms=s.last_ms, event_type="concept_mutated", target_slot="γ", payload={
        "codename": "Low Tide", "one_liner": "New", "mutation_log": [], "integrity": 90}))
    gamma = s.concepts["γ"]
    assert gamma.called(gamma.mutated.at - 0.1) == "Tidewrack" and gamma.called(gamma.mutated.at) == "Low Tide"


def test_a_run_that_starts_over_forgets_everything():
    s = play(script(ArenaMode.TRIBUNAL))
    s.apply(script(ArenaMode.TRIBUNAL)[0])
    fresh = play(script(ArenaMode.TRIBUNAL), is_type("run_started"))
    assert not (s.concepts or s.hits or s.rulings or s.votes or s.rules or s.directives or s.searches)
    assert (s.champion, s.unmasked, s.finished, s.moment(1e9)) == (None, None, False, None)
    assert s.recorded_mode is ArenaMode.TRIBUNAL and s.topic == fresh.topic


async def test_starting_over_clears_the_recording_too():
    events = script()
    app, _ = arena([*events[:60], *events[:5]])
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: len(app.events) == 5 and app.state.round_index == 1)
        assert not app.state.searches or len(app.state.searches) < 3


async def test_next_round_follows_the_recording_and_stops_at_its_end():
    for mode, last, expected in ((ArenaMode.TRIBUNAL, 3, RoundKind.CROSS_EXAM), (ArenaMode.WARROOM, 3, RoundKind.BLIND_FINALS)):
        app, session = arena(until(script(mode), "round_started", last), ArenaMode.STUDIO)
        session.replay = FakeReplay()
        async with app.run_test(size=(100, 30)) as pilot:
            await settle(pilot, lambda app=app: app.state.round_index == 3)
            await pilot.press("n")
            assert session.replay.jumps == [expected]
    app, session = arena(until(script(), "round_started", 5))
    session.replay = FakeReplay()
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.state.round_index == 5)
        await pilot.press("n")
        assert session.replay.jumps == [] and "next round" not in keys(app)


async def test_stopping_survives_impatient_keys_and_a_slow_clean_up():
    class Slow(ScriptedSession):
        async def run(self, on_event):
            try:
                for event in self.events:
                    await on_event(event)
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(1.0)
                self.cleaned_up = True

    session = Slow(until(script(), "round_started"))
    app = WarRoomApp(session)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.state.round_index)
        await pilot.press("q")
        await settle(pilot, lambda: "Stop the run" in seen(app))
        await pilot.press("q")
        await settle(pilot, lambda: "Stopping" in seen(app))
        await pilot.press("q", "escape", "q")
        await settle(pilot, lambda: not app.is_running, tries=400)
    assert session.cleaned_up


@pytest.mark.parametrize("key", ["enter", "escape"])
async def test_the_reveal_waits_for_somebody_who_is_typing(key):
    events = script()
    before = until(events, "champion_crowned")
    app, session = arena(before)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.state.champion)
        await pilot.press("slash", *"make it q")
        for event in events[len(before) :]:
            await app.event_sink(event)
        await pilot.press("u", "i", "t")
        assert app.focused.value == "make it quit" and app.is_running
        await pilot.press(key)
        await settle(pilot, lambda: app.screen.query("#unveil"))
        assert session.directives == ([("make it quit", False)] if key == "enter" else [])


async def test_a_still_interface_draws_once_for_a_flood_of_events():
    app, _ = arena(until(script(), "attack_beam", 2))
    app.animation_level = "none"
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: len(app.state.hits) == 2)
        drawn, frame_once = 0, app.screen.frame

        def count():
            nonlocal drawn
            drawn += 1
            frame_once()

        app.screen.frame = count
        chunk = next(e for e in script() if e.event_type == "agent_stream_chunk")
        for _ in range(500):
            await app.event_sink(chunk)
        await pilot.pause(0.3)
        assert 1 <= drawn <= 5


async def test_the_reel_keeps_its_speed_when_events_are_dense():
    chunk = next(e for e in script() if e.event_type == "agent_stream_chunk")
    dense = [chunk.model_copy(update={"timestamp_ms": i * 10}) for i in range(200)]  # 2 s of talk
    dense.append(chunk.model_copy(update={"timestamp_ms": 600_000}))  # then ten silent minutes
    got = []

    async def sink(event):
        got.append(event)

    began = time.perf_counter()
    await Reel(dense, ArenaMode.WARROOM, speed=10).run(sink)
    assert len(got) == 201 and time.perf_counter() - began < 1.2  # (2 + 2.5) / 10 and some slack


async def test_the_key_line_is_left_alone_while_the_keys_stay_the_same():
    clock = FrozenClock(50.0)
    app, _ = arena(until(script(ArenaMode.STUDIO), "round_started"), ArenaMode.STUDIO, clock=clock)
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: app.state.round_index)
        app.tick()
        line, updates = app.screen.query_one("#keys"), []
        line.update = updates.append
        clock.t += 60
        app.tick()
        app.tick()
        assert not updates


@pytest.mark.parametrize("size", [(8, 4), (60, 15), (200, 55)])
async def test_builder_and_reveal_survive_any_window(size):
    app = WarRoomApp(launch=lambda brief: None)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.resize_terminal(*size)
        await pilot.pause()
        assert app.is_running
    app, _ = arena()
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.screen.query("#unveil"))
        await pilot.resize_terminal(*size)
        await pilot.press("space", "space")
        await pilot.resize_terminal(100, 30)
        await settle(pilot, lambda: "Who wrote what" in seen(app) or "pile that has" in seen(app))


# --- words ---------------------------------------------------------------------------------------


async def test_the_bar_says_what_enter_will_do():
    app, _ = arena(until(script(), "round_started", 2))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(pilot, lambda: app.state.round_index == 2)
        await settle(pilot, lambda: "Type / to add a rule." in seen(app) and "/ add a rule" in keys(app))
        await pilot.press("slash", *"no cloud")
        assert "next round" in keys(app)
        app.focused.value = "!no cloud"
        await settle(pilot, lambda: "Enter restarts round 2 with this" in keys(app))


async def test_the_transcript_has_a_title_skips_idle_talk_and_keeps_up():
    events = script()
    first = until(events, "attack_beam", 2)
    app, _ = arena(first)
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: len(app.state.hits) == 2)
        await pilot.press("t")
        await settle(pilot, lambda: "half the alerts" in seen(app))
        assert "Transcript" in seen(app)
        for idle in ("searched", "Reading the brief", "Attacking α"):
            assert idle not in seen(app)
        await app.event_sink(events[len(first)])
        await app.event_sink(next(e for e in events if e.event_type == "attack_beam" and e.target_slot == "δ"))
        app.tick()
        await settle(pilot, lambda: "The invoice is funny once" in seen(app))


def test_the_page_drops_the_title_it_repeats_and_nests_what_is_left():
    text = "# Tidewrack: architecture\n\n## Data\nx\n### Rows\n```\n# not a heading\n```"
    assert tidy(text) == "## Data\nx\n### Rows\n```\n# not a heading\n```"
    assert tidy("# One\na\n# Two\nb") == "## One\na\n## Two\nb"
    assert tidy("plain") == "plain"


def test_a_save_path_is_cut_from_the_left():
    path = "C:\\somewhere\\very\\deep\\crucible_runs\\20261224-1801_slug"
    assert saved_in(path, 90) == f"Saved in {path}"
    assert saved_in(path, 40) == "Saved in …\\20261224-1801_slug"
    assert saved_in("a/b/" + "x" * 80, 30).startswith("Saved in …x") and cells(saved_in("a/" + "x" * 80, 30)) == 30


async def test_the_builder_says_what_each_mode_changes_and_how_long_a_run_takes():
    app = WarRoomApp(launch=lambda brief: None)
    async with app.run_test(size=(160, 44)) as pilot:
        await settle(pilot, lambda: "15 to 20 minutes" in seen(app))
        text = " ".join(seen(app).split())
        assert "Cross-exam" in text and "40%" in text and "general (default)" in text


async def test_a_second_rule_can_be_added_the_same_way_as_the_first():
    # Found in a live run: the bar kept the focus, so the second "/" was typed into it and "!" lost its meaning.
    session = ScriptedSession([], hold=True)
    app = WarRoomApp(session)
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        for words in ("offline", "!no cloud"):
            await pilot.press("slash", *("space" if key == " " else key for key in words), "enter")
            await pilot.pause()
            assert app.focused is None
    assert session.directives == [("offline", False), ("no cloud", True)]


def test_a_slash_typed_into_the_open_bar_is_not_part_of_the_rule():
    assert WhisperBar.parse("/!no cloud") == ("no cloud", True)
    assert WhisperBar.parse("/ offline") == ("offline", False)
    assert WhisperBar.parse("/") is None
