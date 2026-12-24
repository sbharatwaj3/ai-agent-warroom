"""What each round shows: its rule chips, and how agents look while they play it."""

from __future__ import annotations

from crucible.contracts import AgentVisualState, RoundKind, RuleCode

RULES: dict[RoundKind, list[tuple[RuleCode, str]]] = {
    RoundKind.DIVERGE: [
        (RuleCode.BLIND_ORIGIN, "Blind to each other"),
        (RuleCode.LIVE_WEB_SCOUT, "Live web research"),
    ],
    RoundKind.RED_TEAM: [
        (RuleCode.BLIND_MASK, "Authors hidden"),
        (RuleCode.CLONE_HUNT, "Clone hunt"),
        (RuleCode.CITATION_REQUIRED, "Prove it or drop it"),
    ],
    RoundKind.MUTATE_OR_KILL: [
        (RuleCode.FORCED_KILL, "One of each pair dies"),
        (RuleCode.NO_FEATURE_BOLT_ON, "No bolted-on features"),
    ],
    RoundKind.CROSS_EXAM: [(RuleCode.CROSS_EXAMINATION, "Attacks get tested")],
    RoundKind.BLIND_FINALS: [
        (RuleCode.BLIND_MASK, "Labels reshuffled"),
        (RuleCode.NO_TIE_RANKING, "No ties"),
        (RuleCode.ANTI_INFLATION, "No inflated scores"),
    ],
    RoundKind.SYNTHESIS: [(RuleCode.FINAL_SYNTHESIS, "One blueprint")],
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

# The states a provider may report by itself, and what each looks like to somebody watching.
WORKING = {
    AgentVisualState.THINKING,
    AgentVisualState.SEARCHING_WEB,
    AgentVisualState.DRAFTING,
    AgentVisualState.ATTACKING,
    AgentVisualState.DEFENDING,
    AgentVisualState.VOTING,
}
_WRITING: dict[RoundKind, str] = {
    RoundKind.DIVERGE: "Drafting two concepts",
    RoundKind.RED_TEAM: "Writing up its attacks",
    RoundKind.MUTATE_OR_KILL: "Burying one concept, rebuilding the other",
    RoundKind.CROSS_EXAM: "Writing its rulings",
    RoundKind.BLIND_FINALS: "Filling in its ballot",
    RoundKind.SYNTHESIS: "Writing the blueprint",
}


def status(kind: RoundKind, state: AgentVisualState) -> str:
    if state == AgentVisualState.THINKING:
        return "Thinking it through"
    return "Searching the web" if state == AgentVisualState.SEARCHING_WEB else _WRITING[kind]


# What happens after a second illegal answer.
HOUSE_RULING: dict[RoundKind, str] = {
    RoundKind.RED_TEAM: "so none of its attacks count",
    RoundKind.MUTATE_OR_KILL: "so its weaker concept dies and the other goes on unchanged",
    RoundKind.CROSS_EXAM: "so the attacks it judged stand unruled",
    RoundKind.BLIND_FINALS: "so missing ranks were filled in from its own scores",
}
