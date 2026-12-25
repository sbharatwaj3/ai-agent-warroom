"""The event stream: the only channel from engine to TUI, SQLite and replay. FROZEN after Wave 0.

Blindness: no event before `champion_unmasked` may reveal who authored a concept. Events about a
concept's own fate (`pitch_submitted`, `concept_killed`, `concept_mutated`) carry `agent=None` and
are emitted in shuffled order once the whole round has finished. Attackers, rulers and voters ARE
visible, because the UI stages them.

Payload per event_type (every key always present):

run_started       {run_id, topic, mode, mock: bool, agents: [agent...], brief: {...},
                   models: {agent: "Opus 5.6"}}   (missing in recordings from before versions were shown)
model_reported    {model}               agent; the exact version, once its CLI has said it
brief_read        {ask, audience, must: [..], avoid: [..], unclear: [..]}   agent=who read it; for the viewer only
round_started     {index: 1..5 (cross_exam is 3), title, restart: bool}
rule_triggered    {}                    rule set; summary = short text for the chip
agent_state       {}                    agent + visual_state; summary = status line
agent_stream_chunk {}                   agent; detail = readable partial text
web_search        {kind: "search"|"fetch"}   agent; url_or_query set
pitch_submitted   {codename, one_liner, demo_moment, integrity}            target_slot
attack_beam       {attack_id, severity, verdict_tag, killing_argument, demanded_fix, evidence_urls,
                   integrity_before, integrity_after}                      agent=attacker, target_slot
concept_killed    {codename, one_liner, reason, integrity}                 target_slot
concept_mutated   {codename, one_liner, mutation_log, integrity}           target_slot
tribunal_ruling   {attack_id, ruling, reasoning, exhibit_url, verdict_tag, killing_argument,
                   prosecutor, integrity_after}                            agent=examiner, target_slot
finalists_masked  {labels: {slot: "FINALIST-n"}}
vote_cast         {ranking: [slot, ...] best first, scores: {slot: {axis: int}}, rationale}
                                                                           agent=voter
champion_crowned  {codename, tally: {slot: points}, decided_by}            target_slot
champion_unmasked {blueprint: {...ChampionBlueprint}, authors: {slot: agent}, tally: {slot: points},
                   graveyard: [{slot, codename, author, reason}], export_dir,
                   saving_attack_id: str | None}   agent=origin
user_directive    {id, text, hard_steer}
hard_steer        {id, text}
run_error         {fatal: bool}         summary = what happened and what to do; agent if one failed
run_completed     {export_dir, duration_ms}

In the synthesis round `agent` is null on agent_stream_chunk and web_search: the writer is usually the
champion's author, so naming it would unmask the champion early.

All slots in payloads and target_slot are Greek slots ("α".."ζ"), never finalist labels.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

from .models import AgentId, RoundKind, RuleCode

EventType = Literal[
    "run_started",
    "model_reported",
    "brief_read",
    "round_started",
    "rule_triggered",
    "agent_state",
    "agent_stream_chunk",
    "web_search",
    "pitch_submitted",
    "attack_beam",
    "concept_killed",
    "concept_mutated",
    "tribunal_ruling",
    "finalists_masked",
    "vote_cast",
    "champion_crowned",
    "champion_unmasked",
    "user_directive",
    "hard_steer",
    "run_error",
    "run_completed",
]


class AgentVisualState(str, Enum):
    IDLE = "IDLE"
    THINKING = "THINKING"
    SEARCHING_WEB = "SEARCHING_WEB"
    DRAFTING = "DRAFTING"
    ATTACKING = "ATTACKING"
    DEFENDING = "DEFENDING"
    VOTING = "VOTING"
    DONE = "DONE"
    ERROR = "ERROR"


class ArenaEvent(BaseModel):
    seq: int = 0
    timestamp_ms: int  # milliseconds since the run started; the engine re-stamps provider events
    event_type: EventType
    round_kind: RoundKind | None = None
    agent: AgentId | None = None
    target_slot: str | None = None
    rule: RuleCode | None = None
    visual_state: AgentVisualState | None = None
    summary: str = ""
    detail: str = ""
    url_or_query: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class ProviderHealth(BaseModel):
    agent: AgentId
    binary_found: str | None = None
    ok: bool
    latency_ms: int = 0
    error: str | None = None
    fix: str | None = None  # exact command that repairs it
    raw_preview: str = ""
