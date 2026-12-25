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

from . import runtime, settings
from .contracts import AGENT_NAMES, ArenaMode, IdeationBrief
from .engine.replay import ReplaySession
from .engine.store import Store, default_runs_dir, export_run
from .engine.tournament import CrucibleEngine
from .providers import registry
from .providers.catalog import model_label
from .providers.registry import build_providers, run_doctor

app = typer.Typer(
    help="Several AIs argue about your question until one idea is left. Type just `warroom` to start.",
    invoke_without_command=True,
    add_completion=False,
    pretty_exceptions_show_locals=False,
)
RunId = Annotated[str, typer.Argument(help="Run id, a unique prefix of one, or 'latest'.")]


def build_brief(topic: str, *, constraint: list[str], kill: list[str], **fields) -> IdeationBrief:
    brief = IdeationBrief(topic=topic, constraints=constraint, **fields)
    brief.kill_list += kill
    return brief


@app.callback()
def home(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand:
        return
    if not sys.stdout.isatty():
        typer.echo(ctx.get_help())
        return
    _window("home")


@app.command()
def demo(mode: Annotated[ArenaMode, typer.Option(help="Which room.")] = ArenaMode.WARROOM) -> None:
    """Watch a scripted debate, step by step. Calls no models."""
    if not sys.stdout.isatty():
        _headless(runtime.build_session(runtime.demo_brief(mode), mock=True, speed=0))
        return
    _window("demo", mode)


def _window(start: str, mode: ArenaMode | None = None) -> None:
    from .desk import Desk
    from .tui import WarRoomApp

    desk = Desk()
    WarRoomApp(desk=desk, start=start, mode=mode or desk.settings.mode).run()


def _find_run(store: Store, run_id: str) -> str:
    try:
        return store.resolve_run_id(run_id)
    except LookupError as e:
        typer.echo(f"{e} See `warroom history`, or start one with `warroom run`.", err=True)
        raise typer.Exit(1) from None


@app.command()
def doctor() -> None:
    """Check which models are installed, signed in and answering."""
    console = Console()
    with console.status("Asking each model for a one-word answer"):
        report = asyncio.run(run_doctor(build_providers()))
    table = Table("Model", "Status", "Time", "Binary", box=None, pad_edge=False)
    for h in report:
        status = "[green]ready[/]" if h.ok else "[red]not ready[/]"
        table.add_row(AGENT_NAMES[h.agent], status, f"{h.latency_ms / 1000:.1f}s", h.binary_found or "not found")
    console.print(table)
    for h in report:
        if not h.ok:
            console.print(f"\n{AGENT_NAMES[h.agent]}: {h.error}", markup=False)
            if h.fix:
                console.print(f"  Fix: {h.fix}", markup=False)
    ready = sum(h.ok for h in report)
    if 0 < ready < len(report):
        console.print("\nThat is enough to start: a missing model simply sits out.")
    raise typer.Exit(0 if ready else 1)


@app.command()
def run(
    topic: Annotated[str | None, typer.Argument(help="What to ideate on. Leave out to fill in a brief.")] = None,
    domain: Annotated[str, typer.Option(help="Field the idea lives in.")] = "general",
    constraint: Annotated[list[str] | None, typer.Option("--constraint", "-c", help="Must hold. Repeatable.")] = None,
    kill: Annotated[list[str] | None, typer.Option("--kill", "-k", help="Forbidden pattern. Repeatable.")] = None,
    models: Annotated[
        str | None,
        typer.Option("--models", "-m", help="Who debates: claude,gemini or claude=opus,claude=haiku. One debates itself."),
    ] = None,
    mode: Annotated[ArenaMode, typer.Option(help="Ruleset and staging.")] = ArenaMode.WARROOM,
    effort: Annotated[str, typer.Option(help="standard, high or max.")] = "high",
    no_web: Annotated[bool, typer.Option("--no-web", help="Turn off live web research.")] = False,
    timeout: Annotated[int, typer.Option(min=30, help="Seconds each model gets per turn.")] = 420,
    headless: Annotated[bool, typer.Option("--headless", help="No TUI: progress to stderr, blueprint to stdout.")] = False,
    mock: Annotated[bool, typer.Option("--mock", help="Scripted demo. Calls no models.")] = False,
    speed: Annotated[float, typer.Option(min=0, help="Pace of a mock run; 0 is instant.")] = 1.0,
) -> None:
    """Start a debate."""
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

    window = sys.stdout.isatty() and not headless
    if brief is None:
        if not window:
            typer.echo("Give a topic: warroom run \"your topic\" --headless", err=True)
            raise typer.Exit(2)
        _window("demo" if mock else "ask", mode)
        return
    picks = _picks(models, mock)
    if mock:
        typer.echo("The demo is scripted: it answers its own question, not yours.", err=True)
        brief = runtime.demo_brief(mode)
    session = runtime.build_session(brief, picks=picks, mock=mock, speed=speed)
    if not window:
        _headless(session)
        return

    from .desk import Desk
    from .tui import WarRoomApp

    WarRoomApp(session, desk=Desk(), mode=mode).run()


def _picks(models: str | None, mock: bool) -> list[registry.Pick]:
    """What was asked for, or else everything that is installed."""
    try:
        picks = registry.parse_picks(models) if models else []
    except ValueError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(2) from None
    if mock:
        return picks
    if not picks:
        chosen = settings.load()
        picks = [registry.Pick(family, chosen.models.get(family), model_label(chosen.models.get(family)))
                 for family in registry.installed() if family not in chosen.off]
        if not picks:
            typer.echo("No model is ready. Type `warroom` and open My models to see how to add one.", err=True)
            raise typer.Exit(1)
    return registry.resolve(picks)


def _headless(session: CrucibleEngine) -> None:
    try:
        asyncio.run(runtime.run_headless(session, Console(stderr=True)))
    except KeyboardInterrupt:
        typer.echo("Stopped. What happened so far is saved; see `warroom history`.", err=True)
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
    from .desk import Desk
    from .tui import WarRoomApp

    store = Store()
    session = ReplaySession(store, _find_run(store, run_id), speed=speed, mode=mode)
    WarRoomApp(session, desk=Desk(), mode=session.mode).run()


@app.command()
def history() -> None:
    """List past runs and the all-time leaderboard."""
    console = Console()
    store = Store()
    runs = store.list_runs()
    if not runs:
        console.print("No runs yet. Start one with: warroom run \"your topic\"")
        return
    table = Table(Column("Run", no_wrap=True), "Topic", "Mode", "Champion", "Origin", box=None, pad_edge=False)
    for r in runs:
        origin = AGENT_NAMES[r.winner] if r.winner else ""
        outcome = r.champion or {"running": "unfinished"}.get(r.status, r.status)
        table.add_row(r.run_id.split("_")[0], r.topic, r.mode.value + (" (mock)" if r.mock else ""), outcome, origin)
    console.print(table)
    board = Table("Model", "Runs", "Wins", "Win rate", "Kills", "Fatal hits", "Ideas saved", box=None, pad_edge=False)
    rows = store.leaderboard()
    if any(row.runs for row in rows):
        for row in rows:
            counts = (row.concepts_killed, row.fatal_attacks_landed, row.champions_saved)
            board.add_row(AGENT_NAMES[row.agent], str(row.runs), str(row.wins), f"{row.win_rate:.0%}",
                          *map(str, counts))
        console.print()
        console.print(board)


@app.command()
def export(
    run_id: RunId = "latest",
    out: Annotated[Path | None, typer.Option(help="Folder to write into. Normally ~/warroom.")] = None,
) -> None:
    """Write a saved run's Markdown files again."""
    store = Store()
    found = _find_run(store, run_id)
    try:
        folder = export_run(store, found, (out or default_runs_dir()) / found)
    except LookupError as e:
        typer.echo(f"{e} Start a new one with `warroom run`.", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"Saved to {folder}")


def main() -> None:
    if sys.argv[1:2] == ["room"]:  # `war room`, typed as two words
        del sys.argv[1]
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    app()
