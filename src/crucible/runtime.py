"""Wires engine, providers, prompts and store together, and runs a session without a TUI."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from rich.console import Console
from rich.markup import escape

from .contracts import AGENT_NAMES, TAG_WORDS, AgentId, ArenaEvent, ArenaMode, IdeationBrief, RunSession
from .engine.store import Store
from .engine.tournament import CrucibleEngine
from .prompts import TemplateCompiler
from .providers.mock_content import DEMO_BRIEF
from .providers.registry import Pick, build_providers

COLOURS = {AgentId.CLAUDE: "#E08A63", AgentId.GEMINI: "#06B6D4", AgentId.GPT: "#10B981"}


def build_session(
    brief: IdeationBrief,
    *,
    picks: Sequence[Pick] | None = None,
    mock: bool = False,
    speed: float = 1.0,
    gate: asyncio.Event | None = None,
) -> CrucibleEngine:
    pause = {"reveal_pause": 0} if mock and speed == 0 else {}
    providers = build_providers(mock=mock, speed=speed, picks=picks, gate=gate)
    return CrucibleEngine(
        brief, providers, TemplateCompiler(), store=Store(), mock=mock, read_brief=True, **pause
    )


def demo_brief(mode: ArenaMode) -> IdeationBrief:
    """The demo is scripted, so it always answers the same question."""
    return DEMO_BRIEF.model_copy(update={"mode": mode})


def describe(event: ArenaEvent) -> str | None:
    """One Rich-markup progress line, or None for events that only matter to the TUI."""
    p = event.payload
    who = ""
    if event.agent:
        who = f"[{COLOURS[event.agent.family]}]{AGENT_NAMES[event.agent]:<6}[/] "
    slot = f"[bold]{event.target_slot}[/]"
    match event.event_type:
        case "round_started":
            again = "  (restarted)" if p["restart"] else ""
            return f"\n[bold]Round {p['index']} of 5  {escape(p['title'])}[/]{again}"
        case "brief_read":
            return f"  {who}read your prompt as: {escape(p['ask'])}"
        case "web_search":
            return f"  {who}[dim]{p['kind']}  {escape(event.url_or_query or '')}[/]"
        case "pitch_submitted":
            return f"  {slot} [bold]{escape(p['codename'])}[/]  {escape(p['one_liner'])}"
        case "attack_beam":
            tag = TAG_WORDS[p["verdict_tag"]]
            return f"  {who}hits {slot}  [red]{tag}[/] ({p['severity'].lower()})  integrity {p['integrity_after']}"
        case "concept_killed":
            return f"  {slot} [red]dies[/]  {escape(p['codename'])}: {escape(p['reason'])}"
        case "concept_mutated":
            return f"  {slot} [green]survives[/] as [bold]{escape(p['codename'])}[/]"
        case "tribunal_ruling":
            return f"  {who}rules {p['ruling'].lower()} on {slot}  [dim]{escape(p['reasoning'])}[/]"
        case "vote_cast":
            return f"  {who}ranks {' > '.join(p['ranking'])}"
        case "champion_crowned":
            return f"  [bold]Champion: {slot} {escape(p['codename'])}[/]  [dim]{escape(p['decided_by'])}[/]"
        case "user_directive" | "hard_steer":
            return f"  You: {escape(p['text'])}"
        case "run_error":
            return f"  [red]{'Stopped' if p['fatal'] else 'Problem'}:[/] {escape(event.summary)}"
        case "run_completed":
            return f"\nSaved to {escape(str(p['export_dir']))}"
    return None


async def run_headless(session: RunSession, console: Console) -> None:
    async def on_event(event: ArenaEvent) -> None:
        if line := describe(event):
            console.print(line, highlight=False)

    await session.run(on_event)
