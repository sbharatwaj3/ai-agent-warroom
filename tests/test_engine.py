"""Engine tests: real SQLite in tmp_path, stub providers driven by asyncio events."""

import asyncio
import json
import subprocess
import sys

import pytest

from crucible.contracts import (
    MODE_RULES,
    AgentId,
    ArenaEvent,
    ArenaMode,
    AttackRecord,
    ChampionBlueprint,
    ConceptDraft,
    ConceptPitch,
    FinalsVoteResponse,
    IdeationBrief,
    MutateKillResponse,
    RankedBallot,
    RedTeamResponse,
    RoundKind,
    RuleCode,
    SlotScores,
    UserDirective,
)
from crucible.engine import answers, scoring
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
