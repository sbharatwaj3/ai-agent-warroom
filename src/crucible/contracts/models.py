"""Domain models shared by every layer. FROZEN after Wave 0."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Severity = Literal["FATAL", "MAJOR", "MINOR"]
VerdictTag = Literal["CLONE_FOUND", "GIMMICK_TRAP", "SHALLOW_SPINE", "SCOPE_BLOAT", "FEASIBILITY_BREAK"]
Ruling = Literal["SUSTAINED", "OVERRULED"]

GREEK_SLOTS = ("α", "β", "γ", "δ", "ε", "ζ")
AXES = ("originality", "utility", "spine", "focus")


class AgentId(str, Enum):
    """A seat at the table. A family debating itself takes its second and third seats too."""

    CLAUDE = "claude"
    CLAUDE_2 = "claude-2"
    CLAUDE_3 = "claude-3"
    GEMINI = "gemini"
    GEMINI_2 = "gemini-2"
    GEMINI_3 = "gemini-3"
    GPT = "gpt"
    GPT_2 = "gpt-2"
    GPT_3 = "gpt-3"

    @property
    def family(self) -> AgentId:
        return AgentId(self.value.partition("-")[0])

    @property
    def seat(self) -> int:
        """1, 2 or 3 within its family."""
        return int(self.value.partition("-")[2] or 1)


FAMILIES = (AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT)
_FAMILY_NAMES = {AgentId.CLAUDE: "Claude", AgentId.GEMINI: "Gemini", AgentId.GPT: "GPT"}
AGENT_NAMES = {a: _FAMILY_NAMES[a.family] + (f" {a.seat}" if a.seat > 1 else "") for a in AgentId}


class ArenaMode(str, Enum):
    WARROOM = "warroom"
    TRIBUNAL = "tribunal"
    COLOSSEUM = "colosseum"
    STUDIO = "studio"


class RoundKind(str, Enum):
    DIVERGE = "diverge"
    RED_TEAM = "red_team"
    MUTATE_OR_KILL = "mutate_or_kill"
    CROSS_EXAM = "cross_exam"  # tribunal only, between mutation and finals
    BLIND_FINALS = "blind_finals"
    SYNTHESIS = "synthesis"


class RuleCode(str, Enum):
    BLIND_ORIGIN = "BLIND_ORIGIN"
    LIVE_WEB_SCOUT = "LIVE_WEB_SCOUT"
    BLIND_MASK = "BLIND_MASK"
    CLONE_HUNT = "CLONE_HUNT"
    CITATION_REQUIRED = "CITATION_REQUIRED"
    FORCED_KILL = "FORCED_KILL"
    NO_FEATURE_BOLT_ON = "NO_FEATURE_BOLT_ON"
    CROSS_EXAMINATION = "CROSS_EXAMINATION"
    NO_TIE_RANKING = "NO_TIE_RANKING"
    ANTI_INFLATION = "ANTI_INFLATION"
    FINAL_SYNTHESIS = "FINAL_SYNTHESIS"
    USER_DIRECTIVE = "USER_DIRECTIVE"
    HARD_STEER = "HARD_STEER"
    IDENTITY_UNMASK = "IDENTITY_UNMASK"


class IdeationBrief(BaseModel):
    topic: str
    domain: str = "general"
    constraints: list[str] = Field(default_factory=list)
    kill_list: list[str] = Field(
        default_factory=lambda: [
            "Another AI chatbot",
            "Many things bundled into one",
            "Something that already exists, with a new look",
        ]
    )
    mode: ArenaMode = ArenaMode.WARROOM
    web_research: bool = True
    effort: Literal["standard", "high", "max"] = "high"
    timeout_seconds_per_turn: int = 420

    @field_validator("topic")
    @classmethod
    def _topic_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("topic must not be blank")
        return v.strip()


class UserDirective(BaseModel):
    id: int
    text: str
    hard_steer: bool = False
    injected_at_round: RoundKind
    timestamp_ms: int


class ConceptPitch(BaseModel):
    slot_id: str = ""  # assigned by the engine: "α".."ζ"
    finalist_label: str | None = None  # "FINALIST-1".. from the finals onward
    author: AgentId | None = None  # never sent to a model or the UI before the unmask
    codename: str
    one_liner: str
    demo_moment: str = ""
    why_existing_tools_fail: str
    cited_existing_tools: list[str] = Field(default_factory=list)
    hard_technical_spine: str
    day_30_retention_hook: str
    kill_list_compliance: str = ""
    novelty_bet: str
    alive: bool = True
    integrity: int = 100  # 0..100
    killed_reason: str | None = None
    mutation_log: list[str] = Field(default_factory=list)


class AttackRecord(BaseModel):
    attack_id: str = ""  # "A1", "A2", ... assigned by the engine
    attacker: AgentId | None = None  # masked in prompts
    target_slot: str
    severity: Severity
    verdict_tag: VerdictTag
    evidence_urls: list[str] = Field(default_factory=list)
    killing_argument: str
    demanded_fix: str = ""
    tribunal_ruling: Ruling | None = None
    ruling_reason: str | None = None


class RankedBallot(BaseModel):
    voter: AgentId | None = None
    first_place_slot: str
    second_place_slot: str
    third_place_slot: str = ""  # empty only when two finalists remain
    axis_scores: dict[str, dict[str, int]] = Field(default_factory=dict)  # slot -> axis -> 1..10
    decisive_rationale: str
    must_fix_before_build: str = ""


class PlainSummary(BaseModel):
    """The winner, told to the person who asked by a model that did not write it."""

    what_it_is: str = Field(description="What it is and what it does for them, in 2 or 3 short sentences.")
    example: str = Field(description="One concrete moment of using it, as a tiny story of at most 80 words.")
    steps: list[str] = Field(description="What the person does and gets, in order. 3 to 5 steps, one sentence each.")
    covers: list[str] = Field(description="Parts of their request this really answers. At most 4, short.")
    leaves_out: list[str] = Field(description="Parts of their request it does not answer. At most 4, short; empty if none.")
    first_version: str = Field(description="What gets built first and how big that is, in 1 or 2 sentences.")
    doubt: str = Field(description="The best reason it might not work out for them, in 1 or 2 sentences.")

    def markdown(self) -> str:
        parts = [self.what_it_is, "## Picture this", self.example, "## How you would use it",
                 "\n".join(f"{i}. {step}" for i, step in enumerate(self.steps, 1))]  # fmt: skip
        for title, items in (("How it answers what you asked", self.covers), ("What it leaves out", self.leaves_out)):
            if items:
                parts += [f"## {title}", "\n".join(f"- {item}" for item in items)]
        return "\n\n".join([*parts, "## What gets built first", self.first_version, "## The biggest doubt", self.doubt])


class ChampionBlueprint(BaseModel):
    champion_slot: str
    origin_agent: AgentId
    saving_critic_agent: AgentId | None = None
    codename: str
    tagline: str
    executive_pitch: str
    why_it_won: str
    architecture_markdown: str
    build_prompt_markdown: str
    sources: list[str] = Field(default_factory=list)
    directives_honored: list[str] = Field(default_factory=list)
    plain: PlainSummary | None = None  # older runs have none until somebody asks for it
