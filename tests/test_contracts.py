import json

import pytest
from pydantic import ValidationError

from crucible.contracts import (
    AgentId,
    ArenaEvent,
    ArenaMode,
    ChampionSynthesisResponse,
    ConceptPitch,
    CrossExamResponse,
    DivergeResponse,
    FinalsVoteResponse,
    IdeationBrief,
    MutateKillResponse,
    RedTeamResponse,
    RoundKind,
    RuleCode,
    attack_marker,
    concept_marker,
    doomed_marker,
    find_attack_markers,
    find_concept_slots,
    find_doomed_slot,
    strict_json_schema,
)

ENVELOPES = [
    DivergeResponse,
    RedTeamResponse,
    MutateKillResponse,
    CrossExamResponse,
    FinalsVoteResponse,
    ChampionSynthesisResponse,
]


def walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from walk(v)


@pytest.mark.parametrize("model", ENVELOPES)
def test_strict_schema_satisfies_all_three_clis(model):
    schema = strict_json_schema(model)
    json.dumps(schema)
    assert schema["type"] == "object"
    for node in walk(schema):
        assert "$ref" not in node and "$defs" not in node
        if node.get("type") == "object":
            assert node["additionalProperties"] is False
            assert set(node["required"]) == set(node["properties"])


def test_strict_schema_keeps_a_property_literally_named_title():
    from pydantic import BaseModel

    class Doc(BaseModel):
        title: str
        default: str = "x"

    schema = strict_json_schema(Doc)
    assert set(schema["properties"]) == {"title", "default"}
    assert schema["properties"]["title"] == {"type": "string"}


def test_diverge_requires_exactly_two_concepts():
    with pytest.raises(ValidationError):
        DivergeResponse(landscape_notes="x", rejected_ideas=[], concepts=[], directive_compliance=[])


def test_markers_round_trip():
    prompt = "\n".join(
        [
            concept_marker("α"),
            concept_marker("FINALIST-2"),
            attack_marker("A3", "α"),
            doomed_marker("ε"),
            "Mentioning ### CONCEPT inline β is not a marker",
        ]
    )
    assert find_concept_slots(prompt) == ["α", "FINALIST-2"]
    assert find_attack_markers(prompt) == [("A3", "α")]
    assert find_doomed_slot(prompt) == "ε"
    assert find_doomed_slot("nothing") is None


def test_defaults_and_event_round_trip():
    brief = IdeationBrief(topic="t")
    assert brief.mode is ArenaMode.WARROOM and brief.web_research and len(brief.kill_list) == 3
    pitch = ConceptPitch(
        codename="c", one_liner="o", why_existing_tools_fail="w", hard_technical_spine="h",
        day_30_retention_hook="d", novelty_bet="n",
    )
    assert pitch.alive and pitch.integrity == 100 and pitch.author is None
    ev = ArenaEvent(
        timestamp_ms=1, event_type="attack_beam", agent=AgentId.GPT, target_slot="α",
        round_kind=RoundKind.RED_TEAM, rule=RuleCode.CLONE_HUNT, payload={"k": 1},
    )
    assert ArenaEvent.model_validate_json(ev.model_dump_json()) == ev


def test_unknown_event_type_is_rejected():
    with pytest.raises(ValidationError):
        ArenaEvent(timestamp_ms=1, event_type="nope")


def test_blank_topic_is_rejected():
    with pytest.raises(ValidationError):
        IdeationBrief(topic="   ")


def test_mode_rules_are_distinct_and_weights_sum_to_one():
    from crucible.contracts import AXES, MODE_RULES

    assert set(MODE_RULES) == set(ArenaMode)
    for rules in MODE_RULES.values():
        assert set(rules.weights) == set(AXES)
        assert abs(sum(rules.weights.values()) - 1) < 1e-9
    assert len({tuple(r.weights.items()) for r in MODE_RULES.values()}) == 4


def test_every_verdict_tag_has_plain_words_short_enough_for_a_card():
    from typing import get_args

    from crucible.contracts import TAG_WORDS, VerdictTag

    assert set(TAG_WORDS) == set(get_args(VerdictTag))
    assert max(map(len, TAG_WORDS.values())) <= 12
