import ast
import time
from pathlib import Path

import pytest
from tui_script import CONCEPTS, script

from crucible.contracts import AgentId, AgentVisualState, ArenaEvent, ArenaMode, RoundKind, RuleCode
from crucible.tui import state as state_module
from crucible.tui.arena_canvas import BOLD, STRIKE, Canvas, contrast, mix
from crucible.tui.lettering import BIG, SMALL, banner_width, draw_banner
from crucible.tui.stages import STAGES
from crucible.tui.state import ArenaState
from crucible.tui.text import cells, fit, short_url, tail, wrap
from crucible.tui.theme import THEMES, View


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
    assert s.last_hit(starts[0] + 0.1) is None
    assert s.last_hit(s.hits[0].lands) is s.hits[0]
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
    say(" Then a que")
    say("ue.")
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
    assert s.moment(first.at) is None
    assert s.moment(first.lands)[:2] == ("hit", first)
    beta = s.concepts["β"]
    assert s.moment(beta.killed_at)[:2] == ("kill", beta)
    assert s.moment(1e9)[0] == "crown"


def test_events_about_unknown_slots_are_ignored():
    s = ArenaState()
    for e in script():
        if e.event_type in ("attack_beam", "concept_killed", "concept_mutated", "tribunal_ruling", "champion_crowned"):
            s.apply(e)
    assert not s.concepts and not s.hits


def test_hostile_text_is_flattened_to_one_clean_line():
    assert state_module.clean("a\n\n b\tc\x1b[31m\u202e  [bold]x[/]") == "a b c[31m [bold]x[/]"


@pytest.mark.parametrize("slot", CONCEPTS)
def test_nothing_in_state_names_an_author_before_the_unmask(slot):
    s = play(script(), is_type("champion_crowned"))
    assert not hasattr(s.concepts[slot], "author") and s.unmasked is None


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
    now = s.hits[1].lands + 3
    c = Canvas(160, 42)
    STAGES[mode].draw(c, View(s, now))
    text = words(c)
    assert "GPT" in text and "attacking α" in text
    assert "Matching a diff to a prose decision" in text  # the argument itself, not only its tag
    assert "adr.github.io/adr-tooling" in text


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("size", [(100, 28), (160, 42)])
def test_a_fired_rule_is_lit_then_cools(mode, size):
    if mode is ArenaMode.COLOSSEUM and size[0] == 100:
        pytest.skip("the cabinet has no room for rules at 100 columns")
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
def test_a_frame_is_cheap(mode):
    s = play(script(mode), is_type("attack_beam", 3))
    c = Canvas(160, 42)
    start, n = s.hits[-1].at, 40
    STAGES[mode].draw(c, View(s, start))
    c.flush()
    began = time.perf_counter()
    for i in range(n):
        STAGES[mode].draw(c, View(s, start + i / 15))
        c.flush()
    assert (time.perf_counter() - began) / n < 0.020


def test_an_idle_studio_repaints_nothing():
    s = play(script(ArenaMode.STUDIO), is_type("round_started", 4))
    studio, now, c = STAGES[ArenaMode.STUDIO], s.busy_until + 10, Canvas(160, 42)
    studio.draw(c, View(s, now))
    c.flush()
    assert not studio.moving(View(s, now))
    studio.draw(c, View(s, now + 5))
    assert c.flush() == []
