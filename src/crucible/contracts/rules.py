"""Numbers that define each mode's ruleset. The engine scores with them and the prompts quote them."""

from __future__ import annotations

from dataclasses import dataclass

from .models import ArenaMode, RoundKind, Severity, VerdictTag

ROUND_TITLES: dict[RoundKind, str] = {
    RoundKind.DIVERGE: "Blind pitches",
    RoundKind.RED_TEAM: "Red team",
    RoundKind.MUTATE_OR_KILL: "Kill one, mutate one",
    RoundKind.CROSS_EXAM: "Cross-examination",
    RoundKind.BLIND_FINALS: "Blind finals",
    RoundKind.SYNTHESIS: "Champion blueprint",
}
# What people read. The codes stay in prompts, events and transcripts.
TAG_WORDS: dict[VerdictTag, str] = {
    "CLONE_FOUND": "clone found",
    "GIMMICK_TRAP": "gimmick",
    "SHALLOW_SPINE": "too shallow",
    "SCOPE_BLOAT": "bloated",
    "FEASIBILITY_BREAK": "won't work",
}
ROUND_INDEX: dict[RoundKind, int] = {
    RoundKind.DIVERGE: 1,
    RoundKind.RED_TEAM: 2,
    RoundKind.MUTATE_OR_KILL: 3,
    RoundKind.CROSS_EXAM: 3,
    RoundKind.BLIND_FINALS: 4,
    RoundKind.SYNTHESIS: 5,
}
BASE_DAMAGE: dict[Severity, int] = {"FATAL": 40, "MAJOR": 20, "MINOR": 8}
MUTATION_HEAL = 30
SUSTAINED_DAMAGE = 12
OVERRULED_HEAL = 12


@dataclass(frozen=True)
class ModeRules:
    weights: dict[str, float]  # axis -> weight, sums to 1
    damage_scale: float = 1.0
    sudden_death: bool = False  # a concept at 0 integrity is the one its author must kill
    cross_exam: bool = False

    def damage(self, severity: Severity) -> int:
        return round(BASE_DAMAGE[severity] * self.damage_scale)


_BALANCED = {"originality": 0.30, "utility": 0.30, "spine": 0.25, "focus": 0.15}

MODE_RULES: dict[ArenaMode, ModeRules] = {
    ArenaMode.WARROOM: ModeRules(_BALANCED),
    ArenaMode.TRIBUNAL: ModeRules(
        {"originality": 0.25, "utility": 0.25, "spine": 0.35, "focus": 0.15}, cross_exam=True
    ),
    ArenaMode.COLOSSEUM: ModeRules(
        {"originality": 0.45, "utility": 0.25, "spine": 0.20, "focus": 0.10},
        damage_scale=1.4,
        sudden_death=True,
    ),
    ArenaMode.STUDIO: ModeRules({"originality": 0.25, "utility": 0.30, "spine": 0.20, "focus": 0.25}),
}
