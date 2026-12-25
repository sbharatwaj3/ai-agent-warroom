"""Real prompts, engine, store and TUI; only the models are mocked."""

import json
import re
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from crucible import cli, runtime
from crucible.contracts import ArenaEvent, ArenaMode, IdeationBrief
from crucible.engine.replay import ReplaySession
from crucible.engine.store import Store
from crucible.tui import WarRoomApp

runner = CliRunner()


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("CRUCIBLE_DB", str(tmp_path / "crucible.db"))
    monkeypatch.chdir(tmp_path)


async def collect(session):
    events = []

    async def sink(event):
        events.append(event)

    await session.run(sink)
    return events


@pytest.mark.parametrize("mode", list(ArenaMode))
async def test_full_mock_tournament_then_identical_replay(mode, tmp_path):
    engine = runtime.build_session(IdeationBrief(topic="tools for tired developers", mode=mode), mock=True, speed=0)
    events = await collect(engine)
    kinds = [e.event_type for e in events]
    assert kinds.count("pitch_submitted") == 6
    assert kinds.count("concept_killed") == 3
    assert kinds.count("vote_cast") == 3
    assert ("tribunal_ruling" in kinds) == (mode is ArenaMode.TRIBUNAL)
    assert kinds[-1] == "run_completed" and "run_error" not in kinds

    folder = tmp_path / "crucible_runs"
    files = {p.name for p in next(folder.iterdir()).iterdir()}
    assert files == {"CHAMPION_BLUEPRINT.md", "BUILD_PROMPT.md", "GRAVEYARD.md", "TRANSCRIPT.json"}

    replay = ReplaySession(Store(), engine.result.run_id, speed=10)
    replay.jump_to_round(events[-2].round_kind)  # deliver everything without waiting
    replayed = await collect(replay)
    assert [e.model_dump() for e in replayed] == [e.model_dump() for e in events]


@pytest.mark.parametrize("mode", list(ArenaMode))
@pytest.mark.parametrize("size", [(100, 30), (160, 44)])
async def test_tui_drives_a_whole_run_to_the_reveal(mode, size):
    session = runtime.build_session(IdeationBrief(topic="x [bold]y", mode=mode), mock=True, speed=0)
    app = WarRoomApp(session)
    app.explain = False  # straight to the end: no waiting for scenes
    async with app.run_test(size=size) as pilot:
        for _ in range(400):
            await pilot.pause(0.02)
            if session.result and type(app.screen).__name__ == "RevealScreen":
                break
        assert type(app.screen).__name__ == "RevealScreen"


def test_headless_stdout_is_pure_markdown():
    result = runner.invoke(cli.app, ["run", "a topic", "--mock", "--headless", "--speed", "0"])
    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("> **Mock run.**") and "\n# " in result.stdout
    assert "Attack" in result.stderr


def test_history_export_and_replay_commands(tmp_path):
    assert runner.invoke(cli.app, ["run", "a topic", "--mock", "--headless", "--speed", "0"]).exit_code == 0
    history = runner.invoke(cli.app, ["history"])
    assert history.exit_code == 0 and "losing touch" in history.output and "mock" in history.output
    shown_id = re.search(r"\d{8}-\d{6}", history.output).group()  # what a person can copy from the table
    assert Store().resolve_run_id(shown_id)
    out = tmp_path / "exported"
    exported = runner.invoke(cli.app, ["export", "latest", "--out", str(out)])
    assert exported.exit_code == 0, exported.output
    transcript = next(out.rglob("TRANSCRIPT.json"))
    assert json.loads(transcript.read_text(encoding="utf-8"))["brief"]["topic"] .startswith("I keep losing touch")


@pytest.mark.parametrize("command", [["replay", "latest"], ["export", "nope"]])
def test_missing_runs_explain_themselves(command):
    result = runner.invoke(cli.app, command)
    assert result.exit_code == 1
    assert "warroom run" in result.output and "Traceback" not in result.output


def test_empty_history_invites_a_first_run():
    result = runner.invoke(cli.app, ["history"])
    assert result.exit_code == 0 and "warroom run" in result.output


def test_blank_topic_is_a_usage_error():
    result = runner.invoke(cli.app, ["run", "  ", "--mock", "--headless"])
    assert result.exit_code == 2 and "Traceback" not in result.output


def test_kill_flags_extend_the_default_kill_list():
    brief = cli.build_brief("t", domain="general", constraint=["c"], kill=["No crypto"], mode=ArenaMode.STUDIO)
    assert brief.kill_list[-1] == "No crypto" and len(brief.kill_list) == 4


def test_a_failure_line_names_the_model_once():
    event = ArenaEvent(timestamp_ms=0, event_type="run_error", agent="claude", summary="Claude sits out this round",
                       payload={"fatal": False})
    assert runtime.describe(event).count("Claude") == 1


async def test_files_for_people_never_mention_attack_numbers(tmp_path):
    await collect(runtime.build_session(IdeationBrief(topic="t", mode="tribunal"), mock=True, speed=0))
    folder = next((tmp_path / "crucible_runs").iterdir())
    for name in ("CHAMPION_BLUEPRINT.md", "GRAVEYARD.md"):
        text = (folder / name).read_text(encoding="utf-8")
        assert not re.search(r"\bA\d+:", text), name
    assert re.search(r"After (Claude|Gemini|GPT)'s attack", (folder / "CHAMPION_BLUEPRINT.md").read_text(encoding="utf-8"))


def test_python_dash_m_works_without_the_generated_launcher():
    done = subprocess.run([sys.executable, "-m", "crucible", "history"], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0 and "No runs yet" in done.stdout
