"""Every event as one plain sentence, for the transcript and for anyone reading along later."""

from __future__ import annotations

from rich.style import Style
from rich.table import Table
from rich.text import Text

from crucible.contracts import AgentId, ArenaEvent

from .state import Change, clean, tag_words
from .theme import NAMES, Theme


def sentence(e: ArenaEvent) -> str | None:
    """What happened, without who did it (the caller shows `e.agent`). None for events that say nothing new."""
    p, slot = e.payload, e.target_slot
    match e.event_type:
        case "round_started":
            return f"Round {p['index']}, {p['title']}" + (", restarted" if p["restart"] else "")
        case "pitch_submitted":
            return f"{slot} {p['codename']}: {p['one_liner']}"
        case "attack_beam":
            tag = tag_words(p["verdict_tag"])
            sources = " ".join(p["evidence_urls"])
            return f"on {slot}, {tag}, {p['severity'].lower()}: {p['killing_argument']} {sources}"
        case "concept_killed":
            return f"{slot} {p['codename']}: its author gave it up. {p['reason']}"
        case "concept_mutated":
            return f"{slot} {p['codename']} was rebuilt: {' '.join(Change.parse(m).words for m in p['mutation_log'])}"
        case "tribunal_ruling":
            return f"on {slot}, {p['ruling'].lower()}: {p['reasoning']}"
        case "vote_cast":
            return f"ranked {', '.join(p['ranking'])}: {p['rationale']}"
        case "champion_crowned":
            return f"{slot} {p['codename']} wins, decided by {p['decided_by']}"
        case "champion_unmasked":
            return f"Written by {NAMES[e.agent]}" if e.agent else None
        case "user_directive":
            return f"You asked{' (now)' if p['hard_steer'] else ''}: {p['text']}"
        case "run_error":
            return f"Problem: {e.summary}"
        case "run_completed":
            return f"Saved to {p['export_dir']}"
    return None


def transcript(events: list[ArenaEvent], theme: Theme) -> Table:
    """What was said and decided, as two columns: time and words. Agents at work are the arena's to show."""
    out = Table.grid(padding=(0, 2))
    out.add_column(width=5)
    out.add_column()
    dim, ink = Style(color=f"#{theme.dim:06x}"), Style(color=f"#{theme.text:06x}")
    out.add_row("", Text("Transcript", ink + Style(bold=True)))
    for e in events:
        try:
            words = sentence(e)
        except (KeyError, TypeError, AttributeError):  # an event the arena could not read either
            continue
        if not words:
            continue
        head = e.event_type == "round_started"
        seconds = e.timestamp_ms // 1000
        line = Text()
        if e.agent and e.event_type != "champion_unmasked":
            line.append(NAMES[e.agent] + " ", _agent_style(e.agent, theme))
        line.append(clean(words), ink + Style(bold=True) if head else ink)
        if head:
            out.add_row()
        out.add_row(Text(f"{seconds // 60:02}:{seconds % 60:02}", dim), line)
    return out


def _agent_style(agent: AgentId, theme: Theme) -> Style:
    return Style(color=f"#{theme.agents[agent][0]:06x}", bold=True)
