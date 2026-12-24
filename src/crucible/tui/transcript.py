"""Every event as one plain sentence, for the transcript and for anyone reading along later."""

from __future__ import annotations

from rich.style import Style
from rich.table import Table
from rich.text import Text

from crucible.contracts import AgentId, ArenaEvent

from .state import clean
from .theme import NAMES, STATE_WORDS, Theme


def sentence(e: ArenaEvent) -> str | None:
    """What happened, without who did it (the caller shows `e.agent`). None for events that say nothing new."""
    p, slot = e.payload, e.target_slot
    match e.event_type:
        case "run_started":
            return f"Run {p['run_id']} begins: {p['topic']}"
        case "round_started":
            return f"Round {p['index']}, {p['title']}" + (", restarted" if p["restart"] else "")
        case "agent_state":
            return e.summary or STATE_WORDS[e.visual_state]
        case "web_search":
            return f"{'searched' if p.get('kind') == 'search' else 'read'} {e.url_or_query}"
        case "pitch_submitted":
            return f"{slot} {p['codename']}: {p['one_liner']}"
        case "attack_beam":
            tag = p["verdict_tag"].replace("_", " ").lower()
            sources = " ".join(p["evidence_urls"])
            return f"on {slot}, {tag}, {p['severity'].lower()}: {p['killing_argument']} {sources}"
        case "concept_killed":
            return f"{slot} {p['codename']} is out: {p['reason']}"
        case "concept_mutated":
            return f"{slot} {p['codename']} changed: {' '.join(p['mutation_log'])}"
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
    """The run as two columns, time and words; repeated status lines are dropped."""
    out, last = Table.grid(padding=(0, 2)), {}
    out.add_column(width=5)
    out.add_column()
    dim, ink = Style(color=f"#{theme.dim:06x}"), Style(color=f"#{theme.text:06x}")
    for e in events:
        try:
            words = sentence(e)
        except (KeyError, TypeError, AttributeError):  # an event the arena could not read either
            continue
        if not words or (e.event_type == "agent_state" and last.get(e.agent) == words):
            continue
        last[e.agent] = words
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
