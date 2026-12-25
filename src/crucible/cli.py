"""The `crucible` command."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Column, Table

from . import runtime
from .contracts import ArenaMode, IdeationBrief
from .engine.replay import ReplaySession
from .engine.store import Store, export_run
from .providers.registry import build_providers, run_doctor

app = typer.Typer(
    help="Claude, Gemini and GPT fight over your idea until one is worth building.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_show_locals=False,
)
RunId = Annotated[str, typer.Argument(help="Run id, a unique prefix of one, or 'latest'.")]


def build_brief(topic: str, *, constraint: list[str], kill: list[str], **fields) -> IdeationBrief:
    brief = IdeationBrief(topic=topic, constraints=constraint, **fields)
    brief.kill_list += kill
    return brief


def _find_run(store: Store, run_id: str) -> str:
    try:
        return store.resolve_run_id(run_id)
    except LookupError as e:
        typer.echo(f"{e} See `crucible history`, or start one with `crucible run`.", err=True)
        raise typer.Exit(1) from None


@app.command()
def doctor() -> None:
    """Check that all three CLIs are installed, logged in and answering."""
    console = Console()
    with console.status("Asking each model for a one-word answer"):
        report = asyncio.run(run_doctor(build_providers()))
    table = Table("Model", "Status", "Time", "Binary", box=None, pad_edge=False)
    for h in report:
        status = "[green]ready[/]" if h.ok else "[red]not ready[/]"
        table.add_row(runtime.NAMES[h.agent.value], status, f"{h.latency_ms / 1000:.1f}s", h.binary_found or "not found")
    console.print(table)
    for h in report:
        if not h.ok:
            console.print(f"\n{runtime.NAMES[h.agent.value]}: {h.error}", markup=False)
            if h.fix:
                console.print(f"  Fix: {h.fix}", markup=False)
    ready = sum(h.ok for h in report)
    if ready == 2:
        console.print("\nTwo models are enough for a smaller tournament.")
    raise typer.Exit(0 if ready == len(report) else 1)


@app.command()
def run(
    topic: Annotated[str | None, typer.Argument(help="What to ideate on. Leave out to fill in a brief.")] = None,
    domain: Annotated[str, typer.Option(help="Field the idea lives in.")] = "general",
    constraint: Annotated[list[str] | None, typer.Option("--constraint", "-c", help="Must hold. Repeatable.")] = None,
    kill: Annotated[list[str] | None, typer.Option("--kill", "-k", help="Forbidden pattern. Repeatable.")] = None,
    mode: Annotated[ArenaMode, typer.Option(help="Ruleset and staging.")] = ArenaMode.WARROOM,
    effort: Annotated[str, typer.Option(help="standard, high or max.")] = "high",
    no_web: Annotated[bool, typer.Option("--no-web", help="Turn off live web research.")] = False,
    timeout: Annotated[int, typer.Option(min=30, help="Seconds each model gets per turn.")] = 420,
    headless: Annotated[bool, typer.Option("--headless", help="No TUI: progress to stderr, blueprint to stdout.")] = False,
    mock: Annotated[bool, typer.Option("--mock", help="Scripted demo. Calls no models.")] = False,
    speed: Annotated[float, typer.Option(min=0, help="Pace of a mock run; 0 is instant.")] = 1.0,
) -> None:
    """Run a tournament."""
    brief = None
    if topic is not None:
        try:
            brief = build_brief(
                topic, constraint=constraint or [], kill=kill or [], domain=domain, mode=mode, effort=effort,
                web_research=not no_web, timeout_seconds_per_turn=timeout,
            )
        except ValidationError as e:
            first = e.errors()[0]
            typer.echo(f"{first['loc'][0]}: {first['msg']}", err=True)
            raise typer.Exit(2) from None

    if headless or not sys.stdout.isatty():
        if brief is None:
            typer.echo("Give a topic: crucible run \"your topic\" --headless", err=True)
            raise typer.Exit(2)
        _headless(brief, mock, speed)
        return

    from .tui import WarRoomApp

    if brief is None:
        WarRoomApp(launch=lambda b: runtime.build_session(b, mock=mock, speed=speed), mode=mode).run()
    else:
        WarRoomApp(runtime.build_session(brief, mock=mock, speed=speed), mode=mode).run()


def _headless(brief: IdeationBrief, mock: bool, speed: float) -> None:
    session = runtime.build_session(brief, mock=mock, speed=speed)
    try:
        asyncio.run(runtime.run_headless(session, Console(stderr=True)))
    except KeyboardInterrupt:
        typer.echo("Stopped. What happened so far is saved; see `crucible history`.", err=True)
        raise typer.Exit(130) from None
    if session.result is None:
        raise typer.Exit(1)
    typer.echo((Path(session.result.export_dir) / "CHAMPION_BLUEPRINT.md").read_text(encoding="utf-8"))


@app.command()
def replay(
    run_id: RunId = "latest",
    speed: Annotated[float, typer.Option(min=1, max=10, help="1 to 10.")] = 4.0,
    mode: Annotated[ArenaMode | None, typer.Option(help="Stage it differently.")] = None,
) -> None:
    """Watch a saved run again."""
    from .tui import WarRoomApp

    store = Store()
    session = ReplaySession(store, _find_run(store, run_id), speed=speed, mode=mode)
    WarRoomApp(session, mode=session.mode).run()


@app.command()
def history() -> None:
    """List past runs and the all-time leaderboard."""
    console = Console()
    store = Store()
    runs = store.list_runs()
    if not runs:
        console.print("No runs yet. Start one with: crucible run \"your topic\"")
        return
    table = Table(Column("Run", no_wrap=True), "Topic", "Mode", "Champion", "Origin", box=None, pad_edge=False)
    for r in runs:
        origin = runtime.NAMES[r.winner.value] if r.winner else ""
        outcome = r.champion or {"running": "unfinished"}.get(r.status, r.status)
        table.add_row(r.run_id.split("_")[0], r.topic, r.mode.value + (" (mock)" if r.mock else ""), outcome, origin)
    console.print(table)
    board = Table("Model", "Runs", "Wins", "Win rate", "Kills", "Fatal hits", "Ideas saved", box=None, pad_edge=False)
    rows = store.leaderboard()
    if any(row.runs for row in rows):
        for row in rows:
            counts = (row.concepts_killed, row.fatal_attacks_landed, row.champions_saved)
            board.add_row(runtime.NAMES[row.agent.value], str(row.runs), str(row.wins), f"{row.win_rate:.0%}",
                          *map(str, counts))
        console.print()
        console.print(board)


@app.command()
def export(
    run_id: RunId = "latest",
    out: Annotated[Path, typer.Option(help="Folder to write into.")] = Path("crucible_runs"),
) -> None:
    """Write a saved run's Markdown files again."""
    store = Store()
    found = _find_run(store, run_id)
    try:
        folder = export_run(store, found, out / found)
    except LookupError as e:
        typer.echo(f"{e} Start a new one with `crucible run`.", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Saved to {folder}")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    app()
