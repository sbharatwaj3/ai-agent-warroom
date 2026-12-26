"""A finished run as data, and the four files people keep from it."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from pydantic import BaseModel

from crucible.contracts import (
    AGENT_NAMES,
    TAG_WORDS,
    AgentId,
    ArenaEvent,
    AttackRecord,
    ChampionBlueprint,
    ConceptPitch,
    IdeationBrief,
    RankedBallot,
    UserDirective,
)

from .scoring import Tally, killing_attack, ranking

MOCK_NOTICE = "> **Mock run.** Scripted stand-ins wrote this, not real models. Do not act on it.\n\n"


class RunResult(BaseModel):
    """Everything about a completed run except its event stream."""

    run_id: str
    brief: IdeationBrief
    mock: bool
    agents: list[AgentId]
    models: dict[AgentId, str] = {}  # the version each one ran, where known
    started_at: str
    duration_ms: int
    concepts: list[ConceptPitch]
    attacks: list[AttackRecord]
    ballots: list[RankedBallot]
    tally: Tally
    directives: list[UserDirective]
    saving_attack_id: str | None
    written_by: AgentId | None  # who wrote the blueprint; None when it was assembled from the pitch
    blueprint: ChampionBlueprint
    export_dir: str = ""

    def concept(self, slot: str) -> ConceptPitch:
        return next(c for c in self.concepts if c.slot_id == slot)

    @property
    def champion(self) -> ConceptPitch:
        return self.concept(self.blueprint.champion_slot)


def blueprint_from_pitch(
    champion: ConceptPitch, brief: IdeationBrief, directives: list[UserDirective], attacks: list[AttackRecord]
) -> dict:
    """The written part of a ChampionBlueprint, for when no model could write one."""
    on_champion = [a for a in attacks if a.target_slot == champion.slot_id]
    rules = [_line(text) for text in (*brief.constraints, *(d.text for d in directives))]
    objections = [_line(a.killing_argument) for a in on_champion]
    prompt = [
        f"Build {champion.codename}: {champion.one_liner}",
        f"The moment to make real: {champion.demo_moment}",
        f"Technical core: {champion.hard_technical_spine}",
        f"Why people come back: {champion.day_30_retention_hook}",
    ]
    prompt += ["Hard constraints:", _bullets(rules)] if rules else []
    prompt += ["Critics raised these objections. Design against them:", _bullets(objections)] if objections else []
    cited = champion.cited_existing_tools + [url for a in on_champion for url in a.evidence_urls]
    return {
        "tagline": champion.one_liner,
        "executive_pitch": champion.demo_moment,
        "why_it_won": f"{champion.novelty_bet}\n\n{champion.why_existing_tools_fail}",
        "architecture_markdown": (
            f"{champion.hard_technical_spine}\n\n**Why people come back.** {champion.day_30_retention_hook}"
        ),
        "build_prompt_markdown": "\n\n".join(prompt),
        "sources": list(dict.fromkeys(cited)),
        "directives_honored": [],
    }


def slugify(topic: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", topic).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text)[:48].strip("-") or "untitled"


def write_files(result: RunResult, events: list[ArenaEvent], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    notice = MOCK_NOTICE if result.mock else ""
    files = {
        "CHAMPION_BLUEPRINT.md": notice + _blueprint(result),
        "BUILD_PROMPT.md": notice + result.blueprint.build_prompt_markdown,
        "GRAVEYARD.md": notice + _graveyard(result),
        "TRANSCRIPT.json": _transcript(result, events),
    }
    for name, text in files.items():
        (folder / name).write_text(text.strip() + "\n", encoding="utf-8", newline="\n")


def _blueprint(result: RunResult) -> str:
    blueprint = result.blueprint
    parts = [f"# {_line(blueprint.codename)}", f"*{_line(blueprint.tagline)}*"]
    if result.written_by is None:
        parts.append(
            "> **Assembled from the pitch.** No model could write the full blueprint, so this is the "
            "champion's own pitch and the debate around it, laid out as is."
        )
    if blueprint.plain:
        parts.append(blueprint.plain.markdown())
    parts += ["## What you asked", _quote(result.brief.topic)]
    if blueprint.plain:
        parts.append("# The full spec\n\nEverything from here on is written for whoever builds it, person or AI.")
    parts += [
        blueprint.executive_pitch,
        "## Why it won",
        blueprint.why_it_won,
        "## How the vote went",
        *_vote(result),
        "## The critique that saved it",
        *_saving_critique(result),
        "## Architecture",
        blueprint.architecture_markdown,
        "## Sources",
        _bullets(blueprint.sources) or "None were cited.",
        "## Directives honoured",
        *_directives(result),
        "## About this run",
        _metadata(result),
    ]
    return "\n\n".join(part.strip() for part in parts)


def _vote(result: RunResult) -> list[str]:
    rows = ["| Place | Finalist | By | Points |", "| --- | --- | --- | --- |"]
    for place, slot in enumerate(result.tally.order, start=1):
        concept = result.concept(slot)
        name = f"{_cell(concept.codename)}: {_cell(concept.one_liner)}"
        rows.append(f"| {place} | {name} | {_name(concept.author)} | {result.tally.points[slot]} |")
    votes = []
    for ballot in result.ballots:
        order = " > ".join(_line(result.concept(slot).codename) for slot in ranking(ballot))
        votes.append(f"**{_name(ballot.voter)}** ranked {order}. {_line(ballot.decisive_rationale)}")
        if ballot.must_fix_before_build:
            votes[-1] += f" Fix before building: {_line(ballot.must_fix_before_build)}"
    decided = f"Decided by {result.tally.decided_by}. Votes for a model's own idea do not count."
    return ["\n".join(rows), decided, _bullets(votes)]


def _saving_critique(result: RunResult) -> list[str]:
    changes = _bullets([_credited(change, result) for change in result.champion.mutation_log])
    attack = next((a for a in result.attacks if a.attack_id == result.saving_attack_id), None)
    if attack is None:
        opening = ["No single critique can be credited with reshaping it."]
    else:
        opening = [f"{_name(attack.attacker)} landed it ({_verdict(attack)}):", _quote(attack.killing_argument)]
    return opening + (["What changed because of the attacks:", changes] if changes else [])


def _credited(change: str, result: RunResult) -> str:
    """'A2: The design was...' means nothing outside the arena, so say whose attack A2 was."""
    attack_id, _, words = change.partition(": ")
    attack = next((a for a in result.attacks if a.attack_id == attack_id), None)
    return f"After {_name(attack.attacker)}'s attack ({_verdict(attack)}): {words}" if attack else change


def _directives(result: RunResult) -> list[str]:
    if not result.directives:
        return ["None were given."]
    asked = _bullets([f"#{d.id}: {_line(d.text)}" for d in result.directives])
    answered = _bullets(result.blueprint.directives_honored) or "The blueprint does not say how."
    return ["You asked for:", asked, "How the blueprint answers:", answered]


def _metadata(result: RunResult) -> str:
    brief, seconds = result.brief, result.duration_ms // 1000
    return _bullets(
        [
            f"Topic: {_line(brief.topic)}",
            f"Domain: {_line(brief.domain)}",
            *(f"Constraint: {_line(c)}" for c in brief.constraints),
            f"Mode: {brief.mode.value}, web research {'on' if brief.web_research else 'off'}",
            f"Debaters: {', '.join(_versioned(a, result) for a in result.agents)}",
            f"Idea by {_name(result.blueprint.origin_agent)}, blueprint by "
            + (_name(result.written_by) if result.written_by else "the engine"),
            f"Started {result.started_at}, took {seconds // 60} min {seconds % 60} s",
            f"Run id: {result.run_id}",
        ]
    )


def _graveyard(result: RunResult) -> str:
    dead = [c for c in result.concepts if not c.alive]
    parts = ["# Graveyard", f"Ideas that died on the way to an answer for: {_line(result.brief.topic)}"]
    for concept in dead:
        killer = killing_attack(concept.slot_id, result.attacks)
        parts += [
            f"## {_line(concept.codename)}",
            f"*{_line(concept.one_liner)}*",
            f"Proposed by {_name(concept.author)}. It died with {concept.integrity} of 100 integrity left.",
            f"**What it was.** {concept.demo_moment}",
            f"**Its bet.** {concept.novelty_bet}",
        ]
        if killer:
            parts += [f"**Killed by {_name(killer.attacker)}** ({_verdict(killer)}):", _quote(killer.killing_argument)]
            parts += [_bullets(killer.evidence_urls)] if killer.evidence_urls else []
        else:
            parts.append("**Nobody landed a blow.** Its own author let it go.")
        parts.append(f"**Why it was buried.** {concept.killed_reason or 'No reason given.'}")
        others = [a for a in result.attacks if a.target_slot == concept.slot_id and a is not killer]
        if others:
            hits = [f"{_name(a.attacker)} ({_verdict(a)}): {_line(a.killing_argument)}" for a in others]
            parts += ["Also held against it:", _bullets(hits)]
    return "\n\n".join(part.strip() for part in parts)


def _transcript(result: RunResult, events: list[ArenaEvent]) -> str:
    """run_completed announces that these files exist, so it and anything later stay out of them."""
    kinds = [e.event_type for e in events]
    end = kinds.index("run_completed") if "run_completed" in kinds else len(events)
    data = result.model_dump(mode="json")
    data["events"] = [e.model_dump(mode="json") for e in events[:end]]
    return json.dumps(data, ensure_ascii=False, indent=2)


def _name(agent: AgentId | None) -> str:
    return AGENT_NAMES[agent] if agent else "Unknown"


def _versioned(agent: AgentId, result: RunResult) -> str:
    version = result.models.get(agent)
    return f"{_name(agent)} ({version})" if version else _name(agent)


def _verdict(attack: AttackRecord) -> str:
    verdict = f"{attack.severity.lower()}, {TAG_WORDS[attack.verdict_tag]}"
    return f"{verdict}, {attack.tribunal_ruling.lower()}" if attack.tribunal_ruling else verdict


def _line(text: str) -> str:
    return " ".join(text.split())


def _cell(text: str) -> str:
    return _line(text).replace("|", "\\|")


def _quote(text: str) -> str:
    return "\n".join(f"> {line}".rstrip() for line in text.strip().splitlines())


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)
