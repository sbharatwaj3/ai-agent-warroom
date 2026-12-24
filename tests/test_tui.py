import ast
from pathlib import Path

import pytest
from tui_script import CONCEPTS, script

from crucible.contracts import AgentId, AgentVisualState, ArenaEvent, ArenaMode, RoundKind, RuleCode
from crucible.tui import state as state_module
from crucible.tui.arena_canvas import BOLD, STRIKE, Canvas, contrast, mix
from crucible.tui.lettering import BIG, SMALL, banner_width, draw_banner
from crucible.tui.state import ArenaState
from crucible.tui.text import cells, fit, short_url, tail, wrap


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
    assert short_url("https://github.com/tmux-plugins/tmux-resurrect", 24) == "github.com/tmux-plugins…"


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
