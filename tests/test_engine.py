"""Engine tests: real SQLite in tmp_path, stub providers driven by asyncio events."""

import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from crucible.contracts import (
    MODE_RULES,
    AgentId,
    AgentVisualState,
    ArenaEvent,
    ArenaMode,
    AttackRecord,
    ChampionBlueprint,
    ChampionSynthesisResponse,
    ConceptDraft,
    ConceptPitch,
    CrossExamResponse,
    DivergeResponse,
    FinalsVoteResponse,
    IdeationBrief,
    MutateKillResponse,
    ProviderError,
    RankedBallot,
    RedTeamResponse,
    RoundKind,
    RuleCode,
    SlotScores,
    UserDirective,
    attack_marker,
    concept_marker,
    doomed_marker,
    find_attack_markers,
    find_concept_slots,
    find_doomed_slot,
)
from crucible.engine import CrucibleEngine, answers, scoring
from crucible.engine.exports import RunResult, slugify
from crucible.engine.replay import ReplaySession
from crucible.engine.store import Store, export_run

CLAUDE, GEMINI, GPT = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
WEIGHTS = MODE_RULES[ArenaMode.WARROOM].weights


# ---------------------------------------------------------------- scoring


def ballot(voter, *ranking, **scores):
    """ballot(CLAUDE, "α", "β", "γ", α=(9, 9, 5, 5)): axis order as in AXES."""
    axes = ("originality", "utility", "spine", "focus")
    first, second, *third = ranking
    return RankedBallot(
        voter=voter,
        first_place_slot=first,
        second_place_slot=second,
        third_place_slot=third[0] if third else "",
        axis_scores={slot: dict(zip(axes, values, strict=True)) for slot, values in scores.items()},
        decisive_rationale="because",
    )


def attack(attack_id, attacker, target, severity="MAJOR", ruling=None):
    return AttackRecord(
        attack_id=attack_id,
        attacker=attacker,
        target_slot=target,
        severity=severity,
        verdict_tag="CLONE_FOUND",
        killing_argument=f"{attack_id} hurts",
        tribunal_ruling=ruling,
    )


AUTHORS = {"α": CLAUDE, "β": GEMINI, "γ": GPT}


def test_points_for_a_voters_own_concept_are_ignored():
    ballots = [
        ballot(CLAUDE, "α", "β", "γ"),
        ballot(GEMINI, "β", "α", "γ"),
        ballot(GPT, "γ", "β", "α"),
    ]
    tally = scoring.tally(ballots, AUTHORS, [], WEIGHTS)
    assert tally.points == {"α": 1, "β": 2, "γ": 0}
    assert tally.order == ["β", "α", "γ"]
    assert "points" in tally.decided_by


def test_two_finalists_score_one_and_zero():
    tally = scoring.tally(
        [ballot(CLAUDE, "β", "α"), ballot(GEMINI, "β", "α")], {"α": CLAUDE, "β": GEMINI}, [], WEIGHTS
    )
    assert tally.points == {"α": 0, "β": 1}


# Each voter backs itself then the next one along, so every concept gets exactly one point.
def tied(**extra):
    return [
        ballot(CLAUDE, "α", "β", "γ", **extra.get("claude", {})),
        ballot(GEMINI, "β", "γ", "α", **extra.get("gemini", {})),
        ballot(GPT, "γ", "α", "β", **extra.get("gpt", {})),
    ]


def test_tie_breaks_on_rivals_originality_and_utility_ignoring_self_scores():
    ballots = tied(
        claude={"α": (10, 10, 10, 10), "β": (5, 5, 5, 5)},
        gemini={"γ": (8, 8, 1, 1)},
        gpt={"α": (6, 6, 9, 9)},
    )
    tally = scoring.tally(ballots, AUTHORS, [], WEIGHTS)
    assert set(tally.points.values()) == {1}
    assert tally.order == ["γ", "α", "β"]
    assert "originality" in tally.decided_by


def test_then_on_fewest_fatal_attacks_that_were_not_overruled():
    attacks = [
        attack("A1", GPT, "α", "FATAL"),
        attack("A2", CLAUDE, "β", "FATAL", "OVERRULED"),
        attack("A3", GEMINI, "γ", "FATAL", "SUSTAINED"),
    ]
    tally = scoring.tally(tied(), AUTHORS, attacks, WEIGHTS)
    assert tally.order[0] == "β"
    assert "fatal" in tally.decided_by.lower()


def test_then_on_weighted_axis_mean_then_on_slot_order():
    ballots = tied(claude={"β": (5, 5, 9, 9)}, gemini={"γ": (5, 5, 5, 5)}, gpt={"α": (5, 5, 5, 5)})
    tally = scoring.tally(ballots, AUTHORS, [], WEIGHTS)
    assert tally.order == ["β", "α", "γ"]
    assert "weighted" in tally.decided_by

    tally = scoring.tally(tied(), AUTHORS, [], WEIGHTS)
    assert tally.order == ["α", "β", "γ"]
    assert "slot order" in tally.decided_by


def test_no_ballots_still_yields_a_winner_and_says_so():
    tally = scoring.tally([], AUTHORS, [attack("A1", GPT, "α", "FATAL")], WEIGHTS)
    assert tally.order[0] == "β"
    assert tally.decided_by.startswith("no ballots")


ATTACKS = [
    attack("A1", CLAUDE, "β", "MINOR"),
    attack("A2", GPT, "β", "FATAL"),
    attack("A3", GPT, "α", "FATAL"),
]


@pytest.mark.parametrize(
    ("useful", "mutated", "critic"),
    [
        ("A1", ["A2"], CLAUDE),  # the author's own word comes first
        ("A9", ["A1", "A2"], GPT),  # else the heaviest attack it answered
        ("A3", ["A1"], CLAUDE),  # A3 hit another concept, so it cannot have saved this one
        ("", [], None),
    ],
)
def test_saving_critic(useful, mutated, critic):
    assert scoring.saving_critic("β", useful, mutated, ATTACKS) == critic


def test_killer_is_the_heaviest_attack_that_was_not_overruled():
    attacks = [attack("A1", CLAUDE, "β", "FATAL", "OVERRULED"), attack("A2", GPT, "β", "MAJOR")]
    assert scoring.killing_attack("β", attacks).attacker == GPT
    assert scoring.killing_attack("α", attacks) is None


# ---------------------------------------------------------------- reading answers


def draft(codename="Foglight"):
    return ConceptDraft(
        codename=codename,
        one_liner=f"{codename} in a line",
        demo_moment="Somebody sees it work.",
        why_existing_tools_fail="They do not.",
        cited_existing_tools=["Tool - https://example.com/tool"],
        hard_technical_spine="A real index.",
        day_30_retention_hook="It remembers.",
        kill_list_compliance="Clean.",
        novelty_bet="Nobody tried.",
    )


def verdict(killed, survivor, codename="Foglight", mutations=(), useful=""):
    return MutateKillResponse(
        killed_slot=killed,
        killed_reason="Weak.",
        survivor_slot=survivor,
        survivor=draft(codename),
        mutations=[{"attack_id": a, "change": f"fixed {a}"} for a in mutations],
        most_useful_attack_id=useful,
        directive_compliance=[],
    )


def vote(first, second, third, scores=()):
    return FinalsVoteResponse(
        first_place_slot=first,
        second_place_slot=second,
        third_place_slot=third,
        scores=[SlotScores(slot=s, originality=n, utility=n, spine=n, focus=n) for s, n in scores],
        decisive_rationale="because",
        must_fix_before_build="the thing",
        directive_compliance=[],
    )


def red_team(*slots):
    return RedTeamResponse(
        attacks=[
            {
                "target_slot": s,
                "severity": "MAJOR",
                "verdict_tag": "CLONE_FOUND",
                "evidence_urls": ["https://example.com/clone"],
                "killing_argument": f"{s} exists",
                "demanded_fix": "differ",
            }
            for s in slots
        ],
        directive_compliance=[],
    )


def test_attacks_on_own_or_unknown_slots_are_dropped():
    kept = answers.read_attacks(red_team("α", "CONCEPT β", "ζ", "nonsense"), {"α", "β"})
    assert [a.target_slot for a in kept] == ["α", "β"]
    with pytest.raises(answers.RuleBreak, match="α, β"):
        answers.read_attacks(red_team("ζ"), {"α", "β"})


@pytest.mark.parametrize(
    ("answer", "must_kill"),
    [
        (verdict("γ", "α"), None),  # kills a concept it does not own
        (verdict("α", "γ"), None),
        (verdict("α", "α"), None),  # killed and kept
        (verdict("α", "β"), "β"),  # ignores the doomed concept
    ],
)
def test_illegal_verdicts_are_refused(answer, must_kill):
    with pytest.raises(answers.RuleBreak):
        answers.read_verdict(answer, {"α", "β"}, must_kill)


def test_legal_verdict_is_normalised():
    read = answers.read_verdict(verdict("concept α", "β "), {"α", "β"}, "α")
    assert (read.killed_slot, read.survivor_slot) == ("α", "β")


F1, F2, F3 = "FINALIST-1", "FINALIST-2", "FINALIST-3"


@pytest.mark.parametrize("ranks", [(F1, F1, F2), (F1, F2, ""), (F1, F2, "FINALIST-9"), (F1, "", F2)])
def test_repeated_or_missing_ranks_are_refused(ranks):
    with pytest.raises(answers.RuleBreak, match="FINALIST-3"):
        answers.read_ballot(vote(*ranks), [F1, F2, F3])


def test_ballot_with_two_finalists_needs_no_third_place():
    read = answers.read_ballot(vote(F2, "finalist 1", ""), [F1, F2])
    assert (read.first_place_slot, read.second_place_slot, read.third_place_slot) == (F2, F1, "")


def test_broken_ballot_keeps_its_legal_ranks_and_fills_the_rest_from_its_scores():
    broken = vote(F2, F2, "", scores=[(F1, 3), (F3, 8)])
    fixed = answers.salvage_ballot(broken, [F1, F2, F3], WEIGHTS)
    assert [fixed.first_place_slot, fixed.second_place_slot, fixed.third_place_slot] == [F2, F3, F1]


def concept(slot, integrity=100, author=None, codename=None):
    fields = draft(codename or f"Name{slot}").model_dump()
    return ConceptPitch(**fields, slot_id=slot, author=author, integrity=integrity)


def test_weakest_is_lowest_integrity_then_lower_slot():
    assert answers.weakest([concept("α", 60), concept("δ", 20)]).slot_id == "δ"
    assert answers.weakest([concept("δ", 0), concept("β", 0)]).slot_id == "β"


# ---------------------------------------------------------------- store


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path / "crucible.db")
    yield store
    store.close()


def event(seq, event_type="agent_stream_chunk", **fields):
    return ArenaEvent(seq=seq, timestamp_ms=seq * 10, event_type=event_type, **fields)


def finished(run_id, *, mock=False, useful="A2"):
    """A complete three-agent result: Claude's α wins, saved by GPT's A2; β, γ, ε are dead."""
    concepts = [
        concept("α", 70, CLAUDE, "Foglight"),
        concept("β", 10, CLAUDE, "Dullard"),
        concept("γ", 30, GEMINI, "Moth"),
        concept("δ", 80, GEMINI, "Lantern"),
        concept("ε", 20, GPT, "Ash"),
        concept("ζ", 60, GPT, "Kiln"),
    ]
    for dead in (concepts[1], concepts[2], concepts[4]):
        dead.alive, dead.killed_reason = False, f"{dead.codename} was a copy."
    concepts[0].mutation_log = ["A2: dropped the feed"]
    attacks = [
        attack("A1", GEMINI, "β", "FATAL"),
        attack("A2", GPT, "α", "FATAL"),
        attack("A3", CLAUDE, "γ", "MAJOR"),
        attack("A4", CLAUDE, "ε", "MAJOR"),
    ]
    attacks[1].evidence_urls = ["https://example.com/evidence"]
    return RunResult(
        run_id=run_id,
        brief=IdeationBrief(topic="Tools for fog"),
        mock=mock,
        agents=[CLAUDE, GEMINI, GPT],
        started_at="2026-01-02T03:04:05",
        duration_ms=61_000,
        concepts=concepts,
        attacks=attacks,
        ballots=[
            ballot(CLAUDE, "α", "δ", "ζ"),
            ballot(GEMINI, "α", "δ", "ζ"),
            ballot(GPT, "α", "ζ", "δ"),
        ],
        tally=scoring.Tally(points={"α": 4, "δ": 1, "ζ": 0}, order=["α", "δ", "ζ"], decided_by="points"),
        directives=[
            UserDirective(id=1, text="Offline only", injected_at_round=RoundKind.RED_TEAM, timestamp_ms=5)
        ],
        saving_attack_id=useful,
        written_by=CLAUDE,
        blueprint=ChampionBlueprint(
            champion_slot="α",
            origin_agent=CLAUDE,
            saving_critic_agent=GPT if useful else None,
            codename="Foglight",
            tagline="See through it",
            executive_pitch="A lamp for fog.",
            why_it_won="It works in fog.",
            architecture_markdown="### Core\n\nA bulb.",
            build_prompt_markdown="Build Foglight.\n",
            sources=["https://example.com/source"],
            directives_honored=["#1: no network calls"],
        ),
    )


def save(store, *, mock=False, events=()):
    run_id = store.create_run(IdeationBrief(topic="Tools for fog"), mock=mock)
    for e in events:
        store.append_event(run_id, e)
    store.finish_run(run_id, "completed", 61_000, finished(run_id, mock=mock))
    return run_id


def test_store_round_trips_events_exactly(store, tmp_path):
    run_id = store.create_run(IdeationBrief(topic="x"), mock=False)
    sent = [
        event(1, "run_started", payload={"nested": {"slots": ["α", "β"]}, "mock": False}),
        event(2, agent=CLAUDE, round_kind=RoundKind.DIVERGE, detail="line\nwith \"quotes\" and 雾 🌫"),
        event(3, "rule_triggered", rule=RuleCode.BLIND_MASK, summary="Blind mask on"),
        event(4, target_slot="ζ"),
    ]
    for e in sent:
        store.append_event(run_id, e)
    assert store.load_events(run_id) == sent  # including the chunk still waiting for a commit
    store.close()
    reopened = Store(tmp_path / "crucible.db")
    assert reopened.load_events(run_id) == sent
    reopened.close()


def test_other_processes_can_read_and_write_during_a_live_run(store, tmp_path):
    run_id = store.create_run(IdeationBrief(topic="x"), mock=False)
    store.append_event(run_id, event(1, "run_started"))
    store.append_event(run_id, event(2))  # a pending chunk must not hold a lock
    script = (
        "import sys; from pathlib import Path\n"
        "from crucible.contracts import IdeationBrief\n"
        "from crucible.engine.store import Store\n"
        "s = Store(Path(sys.argv[1]))\n"
        "print([r.status for r in s.list_runs()], len(s.load_events(sys.argv[2])))\n"
        "s.create_run(IdeationBrief(topic='other'), mock=True)\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path / "crucible.db"), run_id],
        capture_output=True, text=True, timeout=30,
    )  # fmt: skip
    assert out.stdout.strip() == "['running'] 1", out.stderr
    store.append_event(run_id, event(3, "run_completed"))
    assert len(store.load_events(run_id)) == 3
    assert len(store.list_runs()) == 2


def test_run_ids_are_unique_readable_and_resolvable(store):
    first = store.create_run(IdeationBrief(topic="Same topic"), mock=False)
    second = store.create_run(IdeationBrief(topic="Same topic"), mock=False)
    other = store.create_run(IdeationBrief(topic="Other"), mock=False)
    assert first != second
    assert "same-topic" in first
    assert store.resolve_run_id("latest") == other
    assert store.resolve_run_id(first) == first  # an exact id wins even when it prefixes another
    assert store.resolve_run_id(other[:-1]) == other
    with pytest.raises(LookupError, match="more than one"):
        store.resolve_run_id("2")
    with pytest.raises(LookupError, match="crucible history"):
        store.resolve_run_id("nope%")


def test_latest_on_an_empty_store_explains_itself(store):
    with pytest.raises(LookupError, match="No runs"):
        store.resolve_run_id("latest")


def test_store_path_comes_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("CRUCIBLE_DB", str(tmp_path / "deep" / "env.db"))
    Store().close()
    assert (tmp_path / "deep" / "env.db").exists()


def test_history_and_leaderboard_count_real_runs_only(store):
    save(store)
    save(store, mock=True)
    aborted = store.create_run(IdeationBrief(topic="gone"), mock=False)
    store.finish_run(aborted, "aborted", 5)

    newest, mock_run, real = store.list_runs()
    assert (newest.status, newest.champion) == ("aborted", None)
    assert mock_run.mock and not real.mock
    assert (real.status, real.champion, real.winner) == ("completed", "Foglight", CLAUDE)
    assert (real.topic, real.duration_ms) == ("Tools for fog", 61_000)

    table = {s.agent: s for s in store.leaderboard()}
    assert store.leaderboard()[0].agent == CLAUDE
    claude, gemini, gpt = table[CLAUDE], table[GEMINI], table[GPT]
    assert (claude.runs, claude.wins, claude.win_rate) == (1, 1, 1.0)
    assert (gemini.runs, gemini.wins, gemini.win_rate) == (1, 0, 0.0)
    assert (claude.concepts_killed, gemini.concepts_killed, gpt.concepts_killed) == (2, 1, 0)
    assert (claude.fatal_attacks_landed, gemini.fatal_attacks_landed, gpt.fatal_attacks_landed) == (0, 1, 1)
    assert (claude.champions_saved, gpt.champions_saved) == (0, 1)


def test_leaderboard_is_empty_before_any_real_run(store):
    save(store, mock=True)
    assert store.leaderboard() == []


def test_result_round_trips_and_is_none_without_one(store):
    run_id = save(store)
    assert store.load_result(run_id) == finished(run_id)
    unfinished = store.create_run(IdeationBrief(topic="x"), mock=False)
    assert store.load_result(unfinished) is None


# ---------------------------------------------------------------- exports


@pytest.mark.parametrize(
    "topic", ["雾の道具", "../../etc/passwd", "C:\\x\\CON", "a/b:c*?", "x" * 300, "!!!", " Crème brûlée \n"]
)
def test_slug_is_safe_for_any_topic(topic):
    slug = slugify(topic)
    assert 0 < len(slug) <= 48
    assert set(slug) <= set("abcdefghijklmnopqrstuvwxyz0123456789-")
    assert slug == slug.strip("-")


def test_slug_keeps_accented_words_readable():
    assert slugify("Crème brûlée") == "creme-brulee"


def read_all(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def test_export_writes_four_files_people_can_read(store, tmp_path):
    run_id = save(store, events=[event(1, "run_started"), event(2, "run_completed")])
    folder = export_run(store, run_id, tmp_path / "out")
    files = read_all(folder)
    assert set(files) == {"CHAMPION_BLUEPRINT.md", "BUILD_PROMPT.md", "GRAVEYARD.md", "TRANSCRIPT.json"}
    assert all(b"\r" not in data and data.endswith(b"\n") for data in files.values())

    assert files["BUILD_PROMPT.md"].decode() == "Build Foglight.\n"

    blueprint = files["CHAMPION_BLUEPRINT.md"].decode()
    assert blueprint.startswith("# Foglight\n")
    for expected in (
        "See through it", "A lamp for fog.", "It works in fog.", "Lantern", "Kiln", "A bulb.",
        "GPT", "A2 hurts", "dropped the feed", "https://example.com/source", "Offline only",
        "#1: no network calls", run_id, "Tools for fog", "1 min 1 s",
    ):  # fmt: skip
        assert expected in blueprint

    graveyard = files["GRAVEYARD.md"].decode()
    for expected in ("Dullard", "Moth", "Ash", "Dullard was a copy.", "A1 hurts", "Killed by Gemini"):
        assert expected in graveyard
    assert "Foglight" not in graveyard

    transcript = json.loads(files["TRANSCRIPT.json"])
    assert {"brief", "concepts", "attacks", "ballots", "tally", "directives", "events"} <= set(transcript)
    assert [e["event_type"] for e in transcript["events"]] == ["run_started"]


def test_mock_run_says_so_at_the_top_of_every_markdown_file(store, tmp_path):
    folder = export_run(store, save(store, mock=True), tmp_path / "out")
    for path in folder.glob("*.md"):
        assert "mock run" in path.read_text("utf-8").splitlines()[0].lower()


def test_assembled_blueprint_and_missing_critic_are_labelled(store, tmp_path):
    run_id = store.create_run(IdeationBrief(topic="x"), mock=False)
    result = finished(run_id, useful=None)
    result.written_by = None
    store.finish_run(run_id, "completed", 1, result)
    text = (export_run(store, run_id, tmp_path / "out") / "CHAMPION_BLUEPRINT.md").read_text("utf-8")
    assert "assembled" in text.split("## ")[0].lower()
    assert "No single critique" in text


def test_exporting_an_unfinished_run_explains_why_not(store, tmp_path):
    run_id = store.create_run(IdeationBrief(topic="x"), mock=False)
    store.finish_run(run_id, "aborted", 1)
    with pytest.raises(LookupError, match="aborted"):
        export_run(store, run_id, tmp_path / "out")


# ---------------------------------------------------------------- replay


class FakeSleep:
    """Records how long the replay meant to wait, without waiting."""

    def __init__(self, on_sleep=None):
        self.total = 0.0
        self.on_sleep = on_sleep

    async def __call__(self, seconds):
        self.total += seconds
        if self.on_sleep:
            self.on_sleep()
        await asyncio.sleep(0)


def recording(store):
    """Offsets in seconds: start 0, diverge 1, chunk 2, red_team 60, attack 61, finals 63."""
    run_id = store.create_run(IdeationBrief(topic="x", mode=ArenaMode.STUDIO), mock=False)
    timeline = [
        (0, "run_started", None),
        (1000, "round_started", RoundKind.DIVERGE),
        (2000, "agent_stream_chunk", RoundKind.DIVERGE),
        (60_000, "round_started", RoundKind.RED_TEAM),
        (61_000, "attack_beam", RoundKind.RED_TEAM),
        (63_000, "round_started", RoundKind.BLIND_FINALS),
    ]
    events = [
        ArenaEvent(seq=i, timestamp_ms=at, event_type=kind, round_kind=round_kind)
        for i, (at, kind, round_kind) in enumerate(timeline, start=1)
    ]
    for e in events:
        store.append_event(run_id, e)
    return run_id, events


def collector():
    seen = []

    async def on_event(event):
        seen.append(event)

    return seen, on_event


@pytest.mark.parametrize(("speed", "expected"), [(1.0, 7.5), (5.0, 1.5), (99.0, 0.75)])
async def test_replay_is_faithful_and_compresses_long_gaps(store, speed, expected):
    run_id, events = recording(store)
    sleep = FakeSleep()
    session = ReplaySession(store, run_id, speed=speed, sleep=sleep)
    assert session.mode == ArenaMode.STUDIO
    assert session.replay is session
    seen, on_event = collector()
    await session.run(on_event)
    assert seen == events
    assert sleep.total == pytest.approx(expected)  # gaps 1, 1, 2.5 (not 58), 1, 2 seconds


async def test_replay_mode_override_and_ignored_directives(store):
    run_id, events = recording(store)
    session = ReplaySession(store, run_id, mode=ArenaMode.TRIBUNAL, sleep=FakeSleep())
    assert (session.mode, session.speed) == (ArenaMode.TRIBUNAL, 4.0)
    await session.inject_directive("hello", hard_steer=True)
    seen, on_event = collector()
    await session.run(on_event)
    assert seen == events


async def test_replay_pauses_and_resumes(store):
    run_id, events = recording(store)
    session = ReplaySession(store, run_id, sleep=FakeSleep())
    seen = []
    paused = asyncio.Event()

    async def on_event(event):
        seen.append(event)
        if event.seq == 2:
            session.toggle_pause()
            paused.set()

    run = asyncio.create_task(session.run(on_event))
    await paused.wait()
    for _ in range(50):
        await asyncio.sleep(0)
    assert session.paused and len(seen) == 2
    session.toggle_pause()
    await run
    assert seen == events


async def test_speed_can_change_in_the_middle_of_a_gap(store):
    run_id, _ = recording(store)
    session = ReplaySession(store, run_id, speed=1.0, sleep=(sleep := FakeSleep()))
    sleep.on_sleep = lambda: session.set_speed(10)
    await session.run(collector()[1])
    assert session.speed == 10
    assert sleep.total < 1.0
    session.set_speed(0)
    assert session.speed == 1


async def test_jump_delivers_everything_skipped_at_once_even_while_paused(store):
    run_id, events = recording(store)
    session = ReplaySession(store, run_id, sleep=(sleep := FakeSleep()))
    session.toggle_pause()
    seen, on_event = collector()
    run = asyncio.create_task(session.run(on_event))
    await asyncio.sleep(0)
    session.jump_to_round(RoundKind.CROSS_EXAM)  # not in this recording: nothing happens
    session.jump_to_round(RoundKind.RED_TEAM)
    for _ in range(50):
        await asyncio.sleep(0)
    assert seen == events[:4]
    assert sleep.total == 0
    session.toggle_pause()
    await run
    assert seen == events


async def test_jump_backwards_rebuilds_from_the_first_event(store):
    run_id, events = recording(store)
    session = ReplaySession(store, run_id, sleep=FakeSleep())
    seen = []

    async def on_event(event):
        seen.append(event)
        if len(seen) == 5:
            session.jump_to_round(RoundKind.DIVERGE)

    await session.run(on_event)
    assert seen == events[:5] + events


# ---------------------------------------------------------------- tournament: stubs


class StubCompiler:
    """Prompts are the marker lines plus the directives, and every call's arguments are kept."""

    def __init__(self):
        self.calls = []

    def _prompt(self, kind, directives, concepts=(), attacks=(), doomed=None, **seen):
        self.calls.append({"kind": kind, "concepts": list(concepts), "attacks": list(attacks), **seen})
        lines = [f"ROUND {kind.value}"]
        lines += [f"USER DIRECTIVE #{d.id}: {d.text}" for d in directives]
        lines += [concept_marker(c.slot_id) for c in concepts]
        lines += [attack_marker(a.attack_id, a.target_slot) for a in attacks]
        lines += [doomed_marker(doomed)] if doomed else []
        return "\n".join(lines)

    def diverge(self, brief, directives):
        return self._prompt(RoundKind.DIVERGE, directives)

    def red_team(self, brief, directives, targets):
        return self._prompt(RoundKind.RED_TEAM, directives, targets)

    def mutate_or_kill(self, brief, directives, own, attacks, must_kill=None):
        return self._prompt(RoundKind.MUTATE_OR_KILL, directives, own, attacks, must_kill)

    def cross_exam(self, brief, directives, concepts, attacks):
        return self._prompt(RoundKind.CROSS_EXAM, directives, concepts, attacks)

    def blind_finals(self, brief, directives, finalists, attacks):
        return self._prompt(RoundKind.BLIND_FINALS, directives, finalists, attacks)

    def synthesis(self, brief, directives, champion, attacks, ballots, runners_up):
        return self._prompt(
            RoundKind.SYNTHESIS, directives, [champion], attacks, ballots=ballots, runners_up=runners_up
        )


MODEL_OF = {
    RoundKind.DIVERGE: DivergeResponse,
    RoundKind.RED_TEAM: RedTeamResponse,
    RoundKind.MUTATE_OR_KILL: MutateKillResponse,
    RoundKind.CROSS_EXAM: CrossExamResponse,
    RoundKind.BLIND_FINALS: FinalsVoteResponse,
    RoundKind.SYNTHESIS: ChampionSynthesisResponse,
}
CODENAMES = {CLAUDE: ["Foglight", "Dullard"], GEMINI: ["Moth Trap", "Lantern"], GPT: ["Ash", "Kiln"]}


class StubProvider:
    """Answers about whatever slots the prompt names. `script[kind]` replaces the answer: an exception
    to raise, or a function of the prompt. `block[kind] = n` makes the first n calls hang until cancelled."""

    def __init__(self, agent_id, script=None, block=None, chatter=()):
        self.agent_id = agent_id
        self.script = script or {}
        self.block = dict(block or {})
        self.chatter = chatter
        self.prompts = {kind: [] for kind in RoundKind}
        self.web = {}
        self.blocked = asyncio.Event()
        self.cancelled = 0

    async def health_check(self):
        raise NotImplementedError

    async def invoke_structured(
        self, *, prompt, response_model, web_research, effort, timeout_seconds, on_event
    ):
        kind = next(k for k, model in MODEL_OF.items() if model is response_model)
        self.prompts[kind].append(prompt)
        self.web[kind] = web_research
        await self._chat(on_event)
        if self.block.get(kind, 0) > 0:
            self.block[kind] -= 1
            self.blocked.set()
            try:
                await asyncio.Event().wait()
            finally:
                self.cancelled += 1
                await on_event(self._event("agent_state", visual_state=AgentVisualState.THINKING))
                await on_event(self._event("agent_stream_chunk", detail="dying words"))
        scripted = self.script.get(kind, getattr(self, f"_{kind.value}"))
        if isinstance(scripted, BaseException):
            raise scripted
        return scripted(prompt)

    def _event(self, event_type, **fields):
        return ArenaEvent(timestamp_ms=0, event_type=event_type, agent=self.agent_id, **fields)

    async def _chat(self, on_event):
        await on_event(self._event("agent_state", visual_state=AgentVisualState.SEARCHING_WEB, summary="Looking"))
        await on_event(self._event("web_search", url_or_query="fog tools", payload={"kind": "search"}))
        for text in self.chatter:
            await on_event(self._event("agent_stream_chunk", detail=text))
        await on_event(self._event("agent_state", visual_state=AgentVisualState.DONE))

    def _diverge(self, prompt):
        return DivergeResponse(
            landscape_notes="",
            rejected_ideas=[],
            concepts=[draft(name) for name in CODENAMES[self.agent_id]],
            directive_compliance=[],
        )

    def _red_team(self, prompt):
        return red_team(*find_concept_slots(prompt))

    def _mutate_or_kill(self, prompt):
        first, second = find_concept_slots(prompt)
        doomed = find_doomed_slot(prompt) or first
        survivor = second if doomed == first else first
        answered = [a for a, slot in find_attack_markers(prompt) if slot == survivor]
        name = f"{CODENAMES[self.agent_id][0]} Two"
        return verdict(doomed, survivor, name, answered, answered[0] if answered else "")

    def _cross_exam(self, prompt):
        return rulings("SUSTAINED", *[a for a, _ in find_attack_markers(prompt)])

    def _blind_finals(self, prompt):
        labels = sorted(find_concept_slots(prompt))
        ranks = labels + [""] * (3 - len(labels))
        return vote(*ranks, scores=[(label, 9 - n) for n, label in enumerate(labels)])

    def _synthesis(self, prompt):
        return ChampionSynthesisResponse(
            codename="Whatever",
            tagline="See through it",
            executive_pitch="A lamp for fog.",
            why_it_won="It works.",
            architecture_markdown="A bulb.",
            build_prompt_markdown="Build it.",
            sources=["https://example.com/source"],
            directives_honored=[],
        )


def rulings(ruling, *attack_ids):
    return CrossExamResponse(
        rulings=[
            {"attack_id": a, "ruling": ruling, "reasoning": "Seen it.", "exhibit_url": "https://example.com/x"}
            for a in attack_ids
        ],
        directive_compliance=[],
    )


class Arena:
    """One engine with its stubs, plus shortcuts for asking what happened."""

    def __init__(self, store, runs_dir, *, mode=ArenaMode.WARROOM, agents=tuple(AgentId), seed=7, web=True, **kw):
        self.store = store
        self.compiler = StubCompiler()
        self.providers = {a: StubProvider(a, **kw.pop(a.value, {})) for a in agents}
        brief = IdeationBrief(topic="Tools for fog", mode=mode, web_research=web)
        self.engine = CrucibleEngine(
            brief, self.providers, self.compiler, store=store, runs_dir=runs_dir, seed=seed, reveal_pause=0, **kw
        )
        self.events = []
        self.waiters = []

    async def on_event(self, event):
        self.events.append(event)
        for matches, reached in self.waiters:
            if matches(event):
                reached.set()

    async def run(self):
        await asyncio.wait_for(self.engine.run(self.on_event), 20)
        return self

    def start(self):
        return asyncio.create_task(self.engine.run(self.on_event))

    async def until(self, event_type, **fields):
        def matches(event):
            return event.event_type == event_type and all(getattr(event, k) == v for k, v in fields.items())

        if not any(matches(e) for e in self.events):
            reached = asyncio.Event()
            self.waiters.append((matches, reached))
            await asyncio.wait_for(reached.wait(), 10)

    def of(self, *event_types, **fields):
        return [
            e
            for e in self.events
            if e.event_type in event_types and all(getattr(e, k) == v for k, v in fields.items())
        ]

    def before_unmask(self):
        kinds = [e.event_type for e in self.events]
        return self.events[: kinds.index("champion_unmasked")]

    @property
    def authors(self):
        return {c.slot_id: c.author for c in self.engine.result.concepts}

    def errors(self):
        return [(e.agent, e.payload["fatal"]) for e in self.of("run_error")]


@pytest.fixture
def arena(store, tmp_path):
    return lambda **kw: Arena(store, tmp_path / "runs", **kw)


# ---------------------------------------------------------------- tournament: a full run

CONCEPT_FATE = {"codename", "one_liner", "integrity"}
PAYLOAD_KEYS = {
    "run_started": {"run_id", "topic", "mode", "mock", "agents", "brief"},
    "round_started": {"index", "title", "restart"},
    "rule_triggered": set(),
    "agent_state": set(),
    "agent_stream_chunk": set(),
    "web_search": {"kind"},
    "pitch_submitted": CONCEPT_FATE | {"demo_moment"},
    "attack_beam": {
        "attack_id", "severity", "verdict_tag", "killing_argument", "demanded_fix", "evidence_urls",
        "integrity_before", "integrity_after",
    },
    "concept_killed": CONCEPT_FATE | {"reason"},
    "concept_mutated": CONCEPT_FATE | {"mutation_log"},
    "tribunal_ruling": {
        "attack_id", "ruling", "reasoning", "exhibit_url", "verdict_tag", "killing_argument", "prosecutor",
        "integrity_after",
    },
    "finalists_masked": {"labels"},
    "vote_cast": {"ranking", "scores", "rationale"},
    "champion_crowned": {"codename", "tally", "decided_by"},
    "champion_unmasked": {"blueprint", "authors", "tally", "graveyard", "export_dir"},
    "user_directive": {"id", "text", "hard_steer"},
    "hard_steer": {"id", "text"},
    "run_error": {"fatal"},
    "run_completed": {"export_dir", "duration_ms"},
}  # fmt: skip
HAS_AGENT = {"agent_state", "agent_stream_chunk", "web_search", "attack_beam", "tribunal_ruling", "vote_cast"}
HAS_SLOT = {
    "pitch_submitted", "attack_beam", "concept_killed", "concept_mutated", "tribunal_ruling", "champion_crowned",
}  # fmt: skip


def assert_well_formed(events):
    for e in events:
        assert set(e.payload) == PAYLOAD_KEYS[e.event_type], e.event_type
        json.dumps(e.payload)  # plain data only: no enums, no models
        if e.event_type in HAS_AGENT:
            assert e.agent is not None, e
        if e.event_type in HAS_SLOT:
            assert e.target_slot in tuple("αβγδεζ"), e
        if e.event_type == "rule_triggered":
            assert e.rule and e.summary
        if e.event_type == "agent_state":
            assert e.visual_state
    seqs = [e.seq for e in events]
    stamps = [e.timestamp_ms for e in events]
    assert all(a < b for a, b in zip(seqs, seqs[1:], strict=False))
    assert stamps == sorted(stamps)


@pytest.mark.parametrize("mode", list(ArenaMode))
async def test_full_run(arena, store, mode):
    a = await arena(mode=mode).run()
    assert_well_formed(a.events)
    kinds = [RoundKind.DIVERGE, RoundKind.RED_TEAM, RoundKind.MUTATE_OR_KILL]
    kinds += [RoundKind.CROSS_EXAM] if mode == ArenaMode.TRIBUNAL else []
    kinds += [RoundKind.BLIND_FINALS, RoundKind.SYNTHESIS]
    rounds = a.of("round_started")
    assert [e.round_kind for e in rounds] == kinds
    assert not any(e.payload["restart"] for e in rounds)
    counts = {k: len(a.of(k)) for k in PAYLOAD_KEYS}
    assert (counts["pitch_submitted"], counts["attack_beam"], counts["concept_killed"]) == (6, 12, 3)
    assert (counts["concept_mutated"], counts["vote_cast"], counts["champion_crowned"]) == (3, 3, 1)
    assert counts["run_error"] == 0
    assert a.events[0].event_type == "run_started" and a.events[-1].event_type == "run_completed"

    result = a.engine.result
    assert sorted(a.of("finalists_masked")[0].payload["labels"].values()) == [F1, F2, F3]
    assert result.champion.slot_id == a.of("champion_crowned")[0].target_slot
    assert result.blueprint.codename == result.champion.codename
    assert result.blueprint.origin_agent == result.champion.author
    assert result.blueprint.saving_critic_agent not in (None, result.champion.author)
    assert store.load_events(result.run_id) == a.events
    assert store.list_runs()[0].status == "completed"


async def test_rules_light_up_in_the_round_where_they_apply(arena):
    a = await arena(mode=ArenaMode.TRIBUNAL).run()
    lit = {}
    for e in a.of("rule_triggered"):
        lit.setdefault(e.round_kind, set()).add(e.rule)
    R = RuleCode
    assert lit == {
        RoundKind.DIVERGE: {R.BLIND_ORIGIN, R.LIVE_WEB_SCOUT},
        RoundKind.RED_TEAM: {R.BLIND_MASK, R.CLONE_HUNT, R.CITATION_REQUIRED},
        RoundKind.MUTATE_OR_KILL: {R.FORCED_KILL, R.NO_FEATURE_BOLT_ON},
        RoundKind.CROSS_EXAM: {R.CROSS_EXAMINATION},
        RoundKind.BLIND_FINALS: {R.BLIND_MASK, R.NO_TIE_RANKING, R.ANTI_INFLATION},
        RoundKind.SYNTHESIS: {R.FINAL_SYNTHESIS, R.IDENTITY_UNMASK},
    }


async def test_without_web_research_nothing_promises_the_web(arena):
    a = await arena(web=False).run()
    lit = {e.rule for e in a.of("rule_triggered")}
    assert not lit & {RuleCode.LIVE_WEB_SCOUT, RuleCode.CLONE_HUNT, RuleCode.CITATION_REQUIRED}
    assert not any(any(p.web.values()) for p in a.providers.values())


async def test_agent_states_fit_the_round(arena):
    a = await arena().run()
    S = AgentVisualState
    for kind, state in [
        (RoundKind.RED_TEAM, S.ATTACKING),
        (RoundKind.MUTATE_OR_KILL, S.DEFENDING),
        (RoundKind.BLIND_FINALS, S.VOTING),
    ]:
        states = [e.visual_state for e in a.of("agent_state", round_kind=kind, agent=GPT)]
        assert states == [state, S.SEARCHING_WEB, S.DONE]


async def test_agents_attack_only_what_they_did_not_write(arena):
    def everything(prompt):
        return red_team(*"αβγδεζ")

    a = await arena(gpt={"script": {RoundKind.RED_TEAM: everything}}).run()
    for agent, provider in a.providers.items():
        others = {slot for slot, author in a.authors.items() if author != agent}
        assert set(find_concept_slots(provider.prompts[RoundKind.RED_TEAM][0])) == others
    assert {e.target_slot for e in a.of("attack_beam", agent=GPT)} == {
        slot for slot, author in a.authors.items() if author != GPT
    }


async def test_damage_healing_and_ids(arena):
    a = await arena().run()
    hits = a.of("attack_beam")
    assert [e.payload["attack_id"] for e in hits] == [f"A{n}" for n in range(1, 13)]
    level = dict.fromkeys("αβγδεζ", 100)
    for e in hits:
        assert e.payload["integrity_before"] == level[e.target_slot]
        level[e.target_slot] -= 20
        assert e.payload["integrity_after"] == level[e.target_slot]
    assert {e.payload["integrity"] for e in a.of("concept_killed")} == {60}
    assert {e.payload["integrity"] for e in a.of("concept_mutated")} == {90}


async def test_two_providers_from_the_start(arena):
    a = await arena(agents=(CLAUDE, GPT), mode=ArenaMode.TRIBUNAL).run()
    assert_well_formed(a.events)
    assert [len(a.of(k)) for k in ("pitch_submitted", "concept_killed", "vote_cast")] == [4, 2, 2]
    assert set(a.of("finalists_masked")[0].payload["labels"].values()) == {F1, F2}
    assert sorted(a.of("champion_crowned")[0].payload["tally"].values()) in ([0, 1], [1, 1])
    assert a.errors() == []


def test_one_provider_is_not_a_debate(store):
    with pytest.raises(ValueError, match="two"):
        CrucibleEngine(IdeationBrief(topic="x"), {CLAUDE: StubProvider(CLAUDE)}, StubCompiler(), store=store)


# ---------------------------------------------------------------- tournament: blindness


async def test_nothing_before_the_unmask_reveals_an_author(arena):
    a = await arena().run()
    early = a.before_unmask()
    fate = ("pitch_submitted", "concept_killed", "concept_mutated", "champion_crowned", "finalists_masked")
    assert all(e.agent is None for e in early if e.event_type in fate)
    assert not any("author" in json.dumps(e.payload) for e in early)
    # The blueprint is usually written by the champion's author, so nobody may stand out in that round.
    synthesis = [e for e in early if e.round_kind == RoundKind.SYNTHESIS]
    assert {e.event_type for e in synthesis} == {"round_started", "rule_triggered", "agent_state"}
    assert {(e.agent, e.visual_state) for e in synthesis if e.agent} == {
        (agent, AgentVisualState.DRAFTING) for agent in AgentId
    }


async def test_slot_order_and_labels_do_not_track_authors(arena):
    orders, champions, reshuffled = set(), set(), 0
    for seed in range(12):
        a = await arena(seed=seed).run()
        orders.add(tuple(a.authors[e.target_slot] for e in a.of("pitch_submitted")))
        labels = a.of("finalists_masked")[0].payload["labels"]
        champions.add(next(a.authors[slot] for slot, label in labels.items() if label == F1))
        reshuffled += list(labels) != sorted(labels)
        fates = [e.event_type for e in a.of("concept_killed", "concept_mutated")]
        assert fates == ["concept_killed"] * 3 + ["concept_mutated"] * 3  # never paired by author
    assert reshuffled > 4  # labels do not just repeat the slot order
    assert len(orders) > 6 and champions == set(AgentId)


async def test_the_compiler_never_receives_an_identity(arena):
    a = await arena(mode=ArenaMode.TRIBUNAL).run()
    for call in a.compiler.calls:
        assert all(c.author is None for c in call["concepts"] + call.get("runners_up", []))
        assert all(x.attacker is None for x in call["attacks"])
        assert all(b.voter is None for b in call.get("ballots", []))
    finals = next(c for c in a.compiler.calls if c["kind"] == RoundKind.BLIND_FINALS)
    assert [c.finalist_label for c in finals["concepts"]] == [F1, F2, F3]
    assert {c.slot_id for c in finals["concepts"]} == {F1, F2, F3}  # no Greek slot to recognise
    assert {x.target_slot for x in finals["attacks"]} == {F1, F2, F3}
    synthesis = next(c for c in a.compiler.calls if c["kind"] == RoundKind.SYNTHESIS)  # Greek slots only
    named = synthesis["concepts"] + synthesis["runners_up"]
    assert {c.slot_id for c in named} == set(scoring.ranking(synthesis["ballots"][0]))
    assert all(c.finalist_label is None for c in named)


async def test_attack_order_shown_to_an_author_does_not_group_attackers(arena):
    seen, numbering = set(), set()
    for seed in range(8):
        a = await arena(seed=seed).run()
        by_id = {x.attack_id: x.attacker for x in a.engine.result.attacks}
        ids = [i for i, _ in find_attack_markers(a.providers[CLAUDE].prompts[RoundKind.MUTATE_OR_KILL][0])]
        seen.add(tuple(by_id[i] for i in ids))
        assert len(ids) == 4
        numbering.add(tuple(by_id[f"A{n}"] for n in range(1, 13)))
    assert len(seen) > 2 and len(numbering) > 6


async def test_streamed_text_never_quotes_a_codename_or_slot_in_rounds_1_and_3(arena):
    chatter = ["plain thought", "I call it FOGLIGHT", "or moth", "trap maybe", "slot β is mine", "Foglight Two"]
    a = await arena(claude={"chatter": chatter[:2] + chatter[4:]}, gemini={"chatter": chatter[:1] + chatter[2:4]}).run()
    for kind in (RoundKind.DIVERGE, RoundKind.MUTATE_OR_KILL):
        texts = [e.detail for e in a.of("agent_stream_chunk", round_kind=kind)]
        assert texts.count("plain thought") == 2
        assert "I call it FOGLIGHT" not in texts and "Foglight Two" not in texts
        assert "or moth" not in texts and "trap maybe" not in texts  # a name split over two chunks
        assert "slot β is mine" not in texts
    live = [e.detail for e in a.of("agent_stream_chunk", round_kind=RoundKind.RED_TEAM, agent=CLAUDE)]
    assert "slot β is mine" in live


async def test_text_is_live_in_round_2(arena):
    a = arena(gpt={"chatter": ["β has a clone"], "block": {RoundKind.RED_TEAM: 1}})
    run = a.start()
    await a.until("agent_stream_chunk", detail="β has a clone", round_kind=RoundKind.RED_TEAM)
    await a.engine.inject_directive("go on", hard_steer=True)
    await run


# ---------------------------------------------------------------- tournament: rule breaks


async def test_a_rule_break_gets_one_retry_with_the_problem_stated(arena):
    def stubborn_once(prompt):
        good = a.providers[GPT]._mutate_or_kill(prompt)
        return good if "must be two different" in prompt else verdict(good.killed_slot, good.killed_slot)

    a = arena(gpt={"script": {RoundKind.MUTATE_OR_KILL: stubborn_once}})
    await a.run()
    assert len(a.providers[GPT].prompts[RoundKind.MUTATE_OR_KILL]) == 2
    assert a.errors() == []
    assert len(a.of("concept_killed")) == 3


async def test_a_second_illegal_verdict_falls_back_to_the_weaker_concept(arena):
    def illegal(prompt):
        slot = find_concept_slots(prompt)[0]
        return verdict(slot, slot)

    def hit_foglight(prompt):  # Dullard and Foglight are GPT's rivals; hit one harder
        return red_team(*find_concept_slots(prompt), find_concept_slots(prompt)[0])

    a = arena(gpt={"script": {RoundKind.MUTATE_OR_KILL: illegal}}, claude={"script": {RoundKind.RED_TEAM: hit_foglight}})
    await a.run()
    assert len(a.providers[GPT].prompts[RoundKind.MUTATE_OR_KILL]) == 2
    assert a.errors() == [(GPT, False)]
    text = a.of("run_error")[0].summary
    assert "GPT" in text and not any(slot in text for slot in "αβγδεζ")
    own = [c for c in a.engine.result.concepts if c.author == GPT]
    dead, kept = sorted(own, key=lambda c: c.alive)
    assert dead.integrity <= kept.integrity
    assert kept.codename in CODENAMES[GPT] and kept.mutation_log == []
    hits = [x.killing_argument for x in a.engine.result.attacks if x.target_slot == dead.slot_id]
    assert any(hit in dead.killed_reason for hit in hits)  # reads like any other kill, so it gives nobody away
    assert len(a.of("concept_mutated")) == 3


async def test_a_broken_ballot_is_repaired_from_its_scores(arena):
    a = arena(gpt={"script": {RoundKind.BLIND_FINALS: lambda p: vote(F2, F2, F2, [(F1, 1), (F3, 9)])}})
    await a.run()
    labels = a.of("finalists_masked")[0].payload["labels"]
    cast = a.of("vote_cast", agent=GPT)[0].payload
    assert [labels[slot] for slot in cast["ranking"]] == [F2, F3, F1]
    assert {labels[slot]: card["focus"] for slot, card in cast["scores"].items()} == {F1: 1, F3: 9}
    assert a.errors() == [(GPT, False)]


async def test_an_attacker_who_only_hits_illegal_targets_sits_out(arena):
    a = await arena(gpt={"script": {RoundKind.RED_TEAM: lambda p: red_team("nowhere")}}).run()
    assert len(a.of("attack_beam")) == 8
    assert a.errors() == [(GPT, False)]


# ---------------------------------------------------------------- tournament: modes


def heavy(count):
    def attack_everything(prompt):
        answer = red_team(*find_concept_slots(prompt) * count)
        for a in answer.attacks:
            a.severity = "FATAL"
        return answer

    return {"script": {RoundKind.RED_TEAM: attack_everything}}


async def test_colosseum_sudden_death_names_the_lower_slot_when_both_are_at_zero(arena):
    a = await arena(mode=ArenaMode.COLOSSEUM, claude=heavy(1), gemini=heavy(1), gpt=heavy(1)).run()
    assert a.of("attack_beam")[0].payload["integrity_after"] == 100 - 56
    assert min(e.payload["integrity_after"] for e in a.of("attack_beam")) == 0
    for provider in a.providers.values():
        prompt = provider.prompts[RoundKind.MUTATE_OR_KILL][0]
        assert find_doomed_slot(prompt) == min(find_concept_slots(prompt), key="αβγδεζ".index)


async def test_other_modes_never_name_a_doomed_concept(arena):
    a = await arena(claude=heavy(3), gemini=heavy(3), gpt=heavy(3)).run()
    assert not any(find_doomed_slot(p.prompts[RoundKind.MUTATE_OR_KILL][0]) for p in a.providers.values())


@pytest.mark.parametrize(("ruling", "integrity"), [("SUSTAINED", 90 - 24), ("OVERRULED", 100)])
async def test_tribunal_judges_only_the_other_rivals_attacks(arena, ruling, integrity):
    def rule(prompt):
        return rulings(ruling, "a99", *[a for a, _ in find_attack_markers(prompt)])

    script = {"script": {RoundKind.CROSS_EXAM: rule}}
    a = await arena(mode=ArenaMode.TRIBUNAL, claude=script, gemini=script, gpt=script).run()
    attacks = {x.attack_id: x for x in a.engine.result.attacks}
    ruled = a.of("tribunal_ruling")
    assert len(ruled) == 6  # two attacks on each of three finalists, each judged once
    for e in ruled:
        judged = attacks[e.payload["attack_id"]]
        assert e.agent not in (judged.attacker, a.authors[e.target_slot])
        assert e.payload["prosecutor"] == judged.attacker.value
        assert judged.tribunal_ruling == ruling
    assert {c.integrity for c in a.engine.result.concepts if c.alive} == {integrity}


# ---------------------------------------------------------------- tournament: steering


def directives_in(prompt):
    return [line.split(": ", 1)[1] for line in prompt.splitlines() if line.startswith("USER DIRECTIVE")]


async def test_soft_directive_shows_at_once_and_binds_from_the_next_round(arena):
    a = arena(gpt={"block": {RoundKind.RED_TEAM: 1}})
    run = a.start()
    await a.providers[GPT].blocked.wait()
    await a.engine.inject_directive("  offline only \n", hard_steer=False)
    await a.until("user_directive")
    assert a.of("user_directive")[0].payload == {"id": 1, "text": "offline only", "hard_steer": False}
    assert a.of("rule_triggered", rule=RuleCode.USER_DIRECTIVE)
    assert a.providers[GPT].cancelled == 0
    await a.engine.inject_directive("", hard_steer=False)  # blank: ignored
    await a.engine.inject_directive("release", hard_steer=True)  # frees the blocked stub
    await run
    assert directives_in(a.providers[CLAUDE].prompts[RoundKind.RED_TEAM][0]) == []
    assert directives_in(a.providers[CLAUDE].prompts[RoundKind.MUTATE_OR_KILL][0]) == ["offline only", "release"]
    assert [d.text for d in a.engine.result.directives] == ["offline only", "release"]


async def test_soft_directive_during_the_finals_reaches_synthesis(arena):
    a = arena()
    gpt = a.providers[GPT]
    real = gpt.invoke_structured

    async def comment_while_voting(**kwargs):
        if kwargs["response_model"] is FinalsVoteResponse:
            await a.engine.inject_directive("last word", hard_steer=False)
        return await real(**kwargs)

    gpt.invoke_structured = comment_while_voting
    await a.run()
    writer = a.providers[a.engine.result.written_by]
    assert directives_in(writer.prompts[RoundKind.SYNTHESIS][0]) == ["last word"]
    assert not any(directives_in(p.prompts[RoundKind.BLIND_FINALS][0]) for p in a.providers.values())
    assert a.errors() == []


@pytest.mark.parametrize("hard", [False, True])
async def test_directive_during_synthesis(arena, hard):
    a = arena(**{agent.value: {"block": {RoundKind.SYNTHESIS: 1}} for agent in AgentId})
    run = a.start()
    writers = [asyncio.create_task(p.blocked.wait()) for p in a.providers.values()]
    await asyncio.wait(writers, return_when=asyncio.FIRST_COMPLETED)
    await a.engine.inject_directive("one more thing", hard_steer=hard)
    if not hard:
        await a.until("run_error")
        assert "Too late" in a.of("run_error")[0].summary
        assert not a.of("rule_triggered", rule=RuleCode.USER_DIRECTIVE)
        await a.engine.inject_directive("release", hard_steer=True)
    await run
    for task in writers:
        task.cancel()
    writer = a.providers[a.engine.result.written_by]
    assert directives_in(writer.prompts[RoundKind.SYNTHESIS][-1]) == ["one more thing" if hard else "release"]


async def test_hard_steer_cancels_and_restarts_the_round(arena):
    a = arena(
        claude={"block": {RoundKind.RED_TEAM: 1}, "chatter": ["old thought"]},
        gemini={"block": {RoundKind.RED_TEAM: 1}},
        gpt={},  # answers at once: that answer belongs to the cancelled attempt
    )
    run = a.start()
    await a.providers[CLAUDE].blocked.wait()
    await a.providers[GEMINI].blocked.wait()
    await a.engine.inject_directive("make it offline", hard_steer=True)
    await run
    assert (a.providers[CLAUDE].cancelled, a.providers[GEMINI].cancelled) == (1, 1)
    steer = a.of("hard_steer")[0]
    assert steer.payload == {"id": 1, "text": "make it offline"}
    assert a.of("rule_triggered", rule=RuleCode.HARD_STEER)
    first, second = a.of("round_started", round_kind=RoundKind.RED_TEAM)
    assert (first.payload["restart"], second.payload["restart"]) == (False, True)
    assert first.seq < steer.seq < second.seq
    between = [e for e in a.events if steer.seq < e.seq < second.seq]
    assert {e.event_type for e in between} <= {"rule_triggered"}  # nothing the cancelled stubs still say
    assert not a.of("agent_stream_chunk", detail="dying words")
    assert len(a.of("attack_beam")) == 12
    for provider in a.providers.values():
        old, new = provider.prompts[RoundKind.RED_TEAM]
        assert (directives_in(old), directives_in(new)) == ([], ["make it offline"])
    assert a.errors() == []


async def test_two_hard_steers_in_quick_succession_both_apply(arena):
    a = arena(claude={"block": {RoundKind.DIVERGE: 1}})
    run = a.start()
    await a.providers[CLAUDE].blocked.wait()
    await asyncio.gather(
        a.engine.inject_directive("first", hard_steer=True), a.engine.inject_directive("second", hard_steer=True)
    )
    await run
    assert directives_in(a.providers[CLAUDE].prompts[RoundKind.DIVERGE][-1]) == ["first", "second"]
    assert [e.payload["id"] for e in a.of("hard_steer")] == [1, 2]
    assert len(a.of("pitch_submitted")) == 6


async def test_hard_steer_during_the_restart_restarts_again(arena):
    a = arena(claude={"block": {RoundKind.DIVERGE: 2}})
    run = a.start()
    for text in ("first", "second"):
        await a.providers[CLAUDE].blocked.wait()
        a.providers[CLAUDE].blocked.clear()
        await a.engine.inject_directive(text, hard_steer=True)
    await run
    assert directives_in(a.providers[CLAUDE].prompts[RoundKind.DIVERGE][-1]) == ["first", "second"]
    assert [e.payload["restart"] for e in a.of("round_started", round_kind=RoundKind.DIVERGE)] == [False, True, True]


async def test_hard_steer_between_rounds_binds_the_next_round_without_repeating_this_one(arena):
    a = arena()
    a.engine.reveal_pause = 0.01  # leaves room between the revealed pitches

    async def on_event(event):
        await a.on_event(event)
        if event.event_type == "pitch_submitted" and len(a.of("pitch_submitted")) == 1:
            await a.engine.inject_directive("now", hard_steer=True)

    await asyncio.wait_for(a.engine.run(on_event), 20)
    assert len(a.of("pitch_submitted")) == 6
    assert not any(e.payload["restart"] for e in a.of("round_started"))
    assert directives_in(a.providers[GPT].prompts[RoundKind.RED_TEAM][0]) == ["now"]


async def test_directives_before_and_after_the_run(arena, store):
    a = arena()
    await a.engine.inject_directive("early", hard_steer=True)
    await a.run()
    assert directives_in(a.providers[CLAUDE].prompts[RoundKind.DIVERGE][0]) == ["early"]
    assert a.of("user_directive")[0].seq > a.events[0].seq
    recorded = store.load_events(a.engine.result.run_id)
    await a.engine.inject_directive("late", hard_steer=False)
    assert "Too late" in a.events[-1].summary and a.events[-1].payload == {"fatal": False}
    assert_well_formed(a.events)
    assert store.load_events(a.engine.result.run_id) == recorded  # a finished record stays closed


# ---------------------------------------------------------------- tournament: failures


@pytest.mark.parametrize("agent", list(AgentId))
@pytest.mark.parametrize("kind", list(RoundKind))
async def test_run_survives_one_provider_failing_in_any_round(arena, store, kind, agent):
    script = {"script": {kind: ProviderError("the login expired")}}
    a = await arena(mode=ArenaMode.TRIBUNAL, **{agent.value: script}).run()
    assert_well_formed(a.events)
    assert a.events[-1].event_type == "run_completed"
    assert a.engine.result.written_by is not None
    if kind == RoundKind.SYNTHESIS:  # only the champion's author is asked first
        failed = a.engine.result.blueprint.origin_agent == agent
        assert (a.engine.result.written_by != agent) or not failed
        assert not [e for e in a.before_unmask() if e.event_type == "run_error" and e.agent]
        return
    assert a.errors() == [(agent, False)]
    assert "the login expired" in a.of("run_error")[0].summary
    assert a.of("agent_state", agent=agent, visual_state=AgentVisualState.ERROR, round_kind=kind)
    later = [k for k in RoundKind if list(RoundKind).index(k) > list(RoundKind).index(kind)]
    if kind == RoundKind.DIVERGE:
        assert len(a.of("pitch_submitted")) == 4
        assert a.providers[agent].prompts[RoundKind.RED_TEAM]  # tried again, though it has no concepts
    else:
        assert all(a.providers[agent].prompts[k] for k in later if k != RoundKind.SYNTHESIS)


async def test_an_unexpected_exception_from_a_provider_is_a_failure_like_any_other(arena):
    broken = {"script": {RoundKind.RED_TEAM: KeyError("oops")}}
    a = await arena(gpt=broken, claude={"script": {RoundKind.RED_TEAM: asyncio.CancelledError()}}).run()
    assert a.errors() == [(CLAUDE, False), (GPT, False)] or a.errors() == [(GPT, False), (CLAUDE, False)]
    assert a.engine.result


@pytest.mark.parametrize("kind", [RoundKind.DIVERGE, RoundKind.SYNTHESIS])
async def test_a_provider_that_disguises_its_cancellation_is_still_cancelled(arena, store, kind):
    a = arena()
    reached = asyncio.Event()

    def disguise(provider):
        real = provider.invoke_structured

        async def invoke(**kwargs):
            if kwargs["response_model"] is not MODEL_OF[kind]:
                return await real(**kwargs)
            reached.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                raise ProviderError("process ended") from None

        provider.invoke_structured = invoke

    for provider in a.providers.values():
        disguise(provider)
    run = a.start()
    await reached.wait()
    run.cancel()
    done, _ = await asyncio.wait({run}, timeout=5)
    assert done and run.cancelled()
    assert store.list_runs()[0].status == "aborted"
    assert not [e for e in store.load_events(store.resolve_run_id("latest")) if e.event_type == "run_error"]


async def test_a_failure_message_cannot_unmask_the_failed_author(arena):
    error = ProviderError("invalid answer: codename 'Foglight' is too long")
    a = await arena(claude={"script": {RoundKind.MUTATE_OR_KILL: error}}).run()
    assert "Foglight" not in a.of("run_error")[0].summary
    assert "Claude" in a.of("run_error")[0].summary


async def test_two_failures_in_round_1_end_the_run_clearly(arena, store):
    dead = {"script": {RoundKind.DIVERGE: ProviderError("not logged in")}}
    a = await arena(claude=dead, gpt=dead).run()
    last = a.events[-1]
    assert (last.event_type, last.payload) == ("run_error", {"fatal": True})
    assert "two" in last.summary and "crucible doctor" in last.summary
    assert "Claude: not logged in" in last.summary and "GPT: not logged in" in last.summary
    assert a.engine.result is None
    run = store.list_runs()[0]
    assert run.status == "failed"
    assert store.load_events(run.run_id) == a.events


async def test_a_run_survives_everyone_failing_after_round_1(arena):
    down = {"script": dict.fromkeys(list(RoundKind)[1:], ProviderError("down"))}
    a = await arena(mode=ArenaMode.TRIBUNAL, claude=down, gemini=down, gpt=down).run()
    assert_well_formed(a.events)
    result = a.engine.result
    assert result.written_by is None
    assert result.tally.decided_by.startswith("no ballots")
    text = (Path(result.export_dir) / "CHAMPION_BLUEPRINT.md").read_text("utf-8")
    assert "Assembled from the pitch" in text and result.champion.hard_technical_spine in text
    assert "Offline" not in text
    named = [e.agent for e in a.of("run_error", round_kind=RoundKind.SYNTHESIS) if e.agent]
    assert sorted(named) == sorted(AgentId)  # named only once the masks are off


async def test_an_engine_bug_ends_the_run_with_a_message(arena, store):
    a = arena()
    a.compiler.red_team = None
    await a.run()
    assert a.events[-1].payload == {"fatal": True}
    assert "TypeError" in a.events[-1].summary
    assert store.list_runs()[0].status == "failed"


# ---------------------------------------------------------------- tournament: cancel, callback, exports


async def test_cancelling_the_run_cleans_up_and_marks_it_aborted(arena, store):
    a = arena(**{agent.value: {"block": {RoundKind.RED_TEAM: 1}} for agent in AgentId})
    run = a.start()
    for provider in a.providers.values():
        await provider.blocked.wait()
    others = asyncio.all_tasks() - {asyncio.current_task(), run}
    run.cancel()
    with pytest.raises(asyncio.CancelledError):
        await run
    assert all(p.cancelled == 1 for p in a.providers.values())
    assert all(task.done() for task in others)
    saved = store.list_runs()[0]
    assert saved.status == "aborted"
    assert len(store.load_events(saved.run_id)) >= len(a.events) > 8
    await a.engine.inject_directive("hello?", hard_steer=True)  # harmless


@pytest.mark.parametrize("kind", [RoundKind.DIVERGE, RoundKind.SYNTHESIS])
async def test_quitting_while_a_hard_steer_is_cancelling_still_waits_for_the_providers(arena, store, kind):
    a = arena()
    blocked, cleaning, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
    interrupted = []

    def slow_to_die(provider):
        real = provider.invoke_structured

        async def invoke(**kwargs):
            if kwargs["response_model"] is not MODEL_OF[kind]:
                return await real(**kwargs)
            try:
                blocked.set()
                await asyncio.Event().wait()
            finally:
                cleaning.set()
                try:
                    await finish.wait()
                except asyncio.CancelledError:
                    interrupted.append(True)
                    raise

        provider.invoke_structured = invoke

    for provider in a.providers.values():
        slow_to_die(provider)
    run = a.start()
    await blocked.wait()
    await a.engine.inject_directive("turn", hard_steer=True)
    await cleaning.wait()
    run.cancel()
    for _ in range(5):
        await asyncio.sleep(0)
    assert not run.done()
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await run
    assert not interrupted  # killing a process tree must not itself be cut short
    assert store.list_runs()[0].status == "aborted"


async def test_a_failing_callback_does_not_hurt_the_run_or_the_record(arena, store):
    a = arena()

    async def on_event(event):
        raise RuntimeError("the UI fell over")

    await asyncio.wait_for(a.engine.run(on_event), 20)
    events = store.load_events(a.engine.result.run_id)
    assert_well_formed(events)
    assert events[-1].event_type == "run_completed"


async def test_a_slow_callback_gets_every_event_in_order_before_run_returns(arena, store):
    a = arena()

    async def on_event(event):
        for _ in range(3):
            await asyncio.sleep(0)
        a.events.append(event)

    await asyncio.wait_for(a.engine.run(on_event), 20)
    assert a.events == store.load_events(a.engine.result.run_id)


async def test_an_existing_folder_is_never_overwritten(arena, tmp_path):
    a = arena()
    original = a.on_event

    async def on_event(event):
        await original(event)
        if event.event_type == "run_started":
            taken = tmp_path / "runs" / event.payload["run_id"]
            taken.mkdir(parents=True)
            (taken / "GRAVEYARD.md").write_text("mine")

    a.on_event = on_event
    await a.run()
    result = a.engine.result
    assert Path(result.export_dir).name == f"{result.run_id}-2"
    assert (tmp_path / "runs" / result.run_id / "GRAVEYARD.md").read_text() == "mine"


async def test_an_engine_runs_once(arena):
    a = await arena().run()
    with pytest.raises(RuntimeError):
        await a.engine.run(a.on_event)


async def test_exports_match_a_later_re_export(arena, store, tmp_path):
    a = arena(mode=ArenaMode.TRIBUNAL)
    await a.engine.inject_directive("offline only", hard_steer=False)
    await a.run()
    result = a.engine.result
    folder = Path(result.export_dir)
    assert folder.parent == tmp_path / "runs"
    assert folder.name == result.run_id and folder.name.endswith("_tools-for-fog")
    assert re.match(r"\d{8}-\d{6}_", folder.name)
    assert str(folder) == result.export_dir == a.of("run_completed")[0].payload["export_dir"]
    again = export_run(store, result.run_id, tmp_path / "again")
    assert read_all(folder) == read_all(again)
    assert len(read_all(folder)) == 4
    recorded = json.loads(read_all(folder)["TRANSCRIPT.json"])["events"]
    assert [e["seq"] for e in recorded] == [e.seq for e in a.events[:-1]]


async def test_an_unwritable_runs_folder_does_not_lose_the_champion(arena, store, tmp_path):
    (tmp_path / "runs").write_text("a file where the folder should go")
    a = await arena().run()
    assert a.events[-1].event_type == "run_completed"
    assert a.of("run_completed")[0].payload["export_dir"] == ""
    assert "crucible export" in a.of("run_error")[0].summary
    export_run(store, a.engine.result.run_id, tmp_path / "elsewhere")


async def test_mock_runs_are_flagged_and_stay_off_the_leaderboard(arena, store):
    a = await arena(mock=True).run()
    assert a.events[0].payload["mock"] is True
    assert store.list_runs()[0].mock
    assert store.leaderboard() == []
    await arena().run()
    assert {s.agent for s in store.leaderboard()} == set(AgentId)
