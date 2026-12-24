"""What each round shows: its rule chips, and how agents look while they play it."""

from __future__ import annotations

from crucible.contracts import AgentVisualState, RoundKind, RuleCode

RULES: dict[RoundKind, list[tuple[RuleCode, str]]] = {
    RoundKind.DIVERGE: [
        (RuleCode.BLIND_ORIGIN, "Authors stay secret"),
        (RuleCode.LIVE_WEB_SCOUT, "Live web scouting"),
    ],
    RoundKind.RED_TEAM: [
        (RuleCode.BLIND_MASK, "Blind mask on"),
        (RuleCode.CLONE_HUNT, "Clone hunt on the live web"),
        (RuleCode.CITATION_REQUIRED, "Attacks need evidence"),
    ],
    RoundKind.MUTATE_OR_KILL: [
        (RuleCode.FORCED_KILL, "Forced kill: one of each pair dies"),
        (RuleCode.NO_FEATURE_BOLT_ON, "Fix it without bolting on features"),
    ],
    RoundKind.CROSS_EXAM: [(RuleCode.CROSS_EXAMINATION, "Every attack is cross-examined")],
    RoundKind.BLIND_FINALS: [
        (RuleCode.BLIND_MASK, "Finalists masked again"),
        (RuleCode.NO_TIE_RANKING, "Strict ranking, no ties"),
        (RuleCode.ANTI_INFLATION, "No inflated scores"),
    ],
    RoundKind.SYNTHESIS: [(RuleCode.FINAL_SYNTHESIS, "One champion, one blueprint")],
}
WEB_RULES = {RuleCode.LIVE_WEB_SCOUT, RuleCode.CLONE_HUNT, RuleCode.CITATION_REQUIRED}

OPENING: dict[RoundKind, tuple[AgentVisualState, str]] = {
    RoundKind.DIVERGE: (AgentVisualState.THINKING, "Scouting the landscape"),
    RoundKind.RED_TEAM: (AgentVisualState.ATTACKING, "Looking for the weak spot"),
    RoundKind.MUTATE_OR_KILL: (AgentVisualState.DEFENDING, "Choosing which idea dies"),
    RoundKind.CROSS_EXAM: (AgentVisualState.THINKING, "Weighing the charges"),
    RoundKind.BLIND_FINALS: (AgentVisualState.VOTING, "Ranking the finalists"),
    RoundKind.SYNTHESIS: (AgentVisualState.DRAFTING, "The champion's blueprint is being written"),
}

# What happens after a second illegal answer.
HOUSE_RULING: dict[RoundKind, str] = {
    RoundKind.RED_TEAM: "so none of its attacks count",
    RoundKind.MUTATE_OR_KILL: "so its weaker concept dies and the other goes on unchanged",
    RoundKind.CROSS_EXAM: "so the attacks it judged stand unruled",
    RoundKind.BLIND_FINALS: "so missing ranks were filled in from its own scores",
}
