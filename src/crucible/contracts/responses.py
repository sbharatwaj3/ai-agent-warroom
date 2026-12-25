"""What each model must return per round, plus the JSON Schema dialect all three CLIs accept."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .models import Ruling, Severity, VerdictTag


class BriefReading(BaseModel):
    """How one model read the user's prompt. Shown to the viewer, never sent to another model."""

    ask: str = Field(description="What they want, in one plain sentence of at most 25 words.")
    audience: str = Field(description="Who it is for, in at most 12 words.")
    must: list[str] = Field(description="What the answer has to do or respect. At most 4, each under 12 words.")
    avoid: list[str] = Field(description="What would make them reject it. At most 4, each under 12 words.")
    unclear: list[str] = Field(description="What the prompt leaves open and matters most. At most 2 short questions.")


class ConceptDraft(BaseModel):
    codename: str
    one_liner: str
    demo_moment: str = Field(description="A concrete 60-second scene: who, where, what they see happen.")
    why_existing_tools_fail: str
    cited_existing_tools: list[str] = Field(description="Real tools, repos or papers, each 'Name - URL'.")
    hard_technical_spine: str
    day_30_retention_hook: str
    kill_list_compliance: str
    novelty_bet: str


class DivergeResponse(BaseModel):
    landscape_notes: str = Field(description="What the search found that shaped these concepts.")
    rejected_ideas: list[str] = Field(description="Obvious ideas considered and discarded, with the reason.")
    concepts: list[ConceptDraft] = Field(min_length=2, max_length=2)
    directive_compliance: list[str] = Field(description="One entry per user directive; empty if none.")


class AttackDraft(BaseModel):
    target_slot: str
    severity: Severity
    verdict_tag: VerdictTag
    evidence_urls: list[str]
    killing_argument: str
    demanded_fix: str = Field(description="The one change that would neutralise this attack.")


class RedTeamResponse(BaseModel):
    attacks: list[AttackDraft] = Field(min_length=1)
    directive_compliance: list[str]


class MutationStep(BaseModel):
    attack_id: str
    change: str


class MutateKillResponse(BaseModel):
    killed_slot: str
    killed_reason: str
    survivor_slot: str
    survivor: ConceptDraft
    mutations: list[MutationStep]
    most_useful_attack_id: str = Field(description="The attack that most improved the survivor.")
    directive_compliance: list[str]


class RulingDraft(BaseModel):
    attack_id: str
    ruling: Ruling
    reasoning: str
    exhibit_url: str = Field(description="URL that settles it, or an empty string.")


class CrossExamResponse(BaseModel):
    rulings: list[RulingDraft]
    directive_compliance: list[str]


class SlotScores(BaseModel):
    slot: str
    originality: int = Field(ge=1, le=10)
    utility: int = Field(ge=1, le=10)
    spine: int = Field(ge=1, le=10)
    focus: int = Field(ge=1, le=10)


class FinalsVoteResponse(BaseModel):
    first_place_slot: str
    second_place_slot: str
    third_place_slot: str = Field(description="Empty string only if there are two finalists.")
    scores: list[SlotScores]
    decisive_rationale: str
    must_fix_before_build: str = Field(description="The biggest remaining flaw in your first choice.")
    directive_compliance: list[str]


class ChampionSynthesisResponse(BaseModel):
    codename: str
    tagline: str
    executive_pitch: str
    why_it_won: str
    architecture_markdown: str
    build_prompt_markdown: str
    sources: list[str]
    directives_honored: list[str]


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON Schema with refs inlined, every property required and no extras (OpenAI strict mode)."""
    raw = model.model_json_schema()
    defs = raw.pop("$defs", {})

    def clean(node: Any) -> Any:
        if isinstance(node, list):
            return [clean(v) for v in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return clean(defs[node["$ref"].rsplit("/", 1)[-1]])
        # "properties" maps user-chosen names, so a field called "title" must survive.
        out = {
            k: {name: clean(sub) for name, sub in v.items()} if k == "properties" else clean(v)
            for k, v in node.items()
            if k not in ("title", "default")
        }
        if out.get("type") == "object":
            out.setdefault("properties", {})
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out

    return clean(raw)
