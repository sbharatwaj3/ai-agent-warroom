"""Turns a model's schema-valid answer into one that also obeys the round's rules, or says why not."""

from __future__ import annotations

import re

from crucible.contracts import (
    AXES,
    GREEK_SLOTS,
    AgentId,
    AttackDraft,
    ConceptPitch,
    CrossExamResponse,
    FinalsVoteResponse,
    MutateKillResponse,
    RankedBallot,
    RedTeamResponse,
    RulingDraft,
)

from .scoring import weighted


class RuleBreak(ValueError):
    """str(e) is told to the model, so it may name slots. Never put it in an event."""


def slot_in(text: str) -> str:
    """The slot a model meant by "CONCEPT α" or "finalist 2"; "" if it named none or several."""
    named = set(re.findall(r"FINALIST-\d|[αβγδεζ]", re.sub(r"(?i)finalist[\s_-]*(?=\d)", "FINALIST-", text)))
    return named.pop() if len(named) == 1 else ""


def read_attacks(answer: RedTeamResponse, targets: set[str]) -> list[AttackDraft]:
    kept = [a.model_copy(update={"target_slot": slot_in(a.target_slot)}) for a in answer.attacks]
    kept = [a for a in kept if a.target_slot in targets]
    if not kept:
        raise RuleBreak(f"No attack had a valid target_slot. Attack only {_listed(targets)}.")
    return kept


def read_verdict(answer: MutateKillResponse, own: set[str], must_kill: str | None) -> MutateKillResponse:
    killed, survivor = slot_in(answer.killed_slot), slot_in(answer.survivor_slot)
    if killed == survivor or {killed, survivor} - own:
        raise RuleBreak(
            f"killed_slot and survivor_slot must be two different concepts out of {_listed(own)}; "
            f"you answered {answer.killed_slot!r} and {answer.survivor_slot!r}."
        )
    if must_kill and killed != must_kill:
        raise RuleBreak(f"{must_kill} has no integrity left, so killed_slot must be {must_kill}.")
    return answer.model_copy(update={"killed_slot": killed, "survivor_slot": survivor})


def read_rulings(answer: CrossExamResponse, attack_ids: set[str]) -> list[RulingDraft]:
    kept = [r.model_copy(update={"attack_id": r.attack_id.strip().upper()}) for r in answer.rulings]
    kept = list({r.attack_id: r for r in kept if r.attack_id in attack_ids}.values())
    if not kept:
        raise RuleBreak(f"No ruling named an attack you were given. Rule on each of {_listed(attack_ids)}.")
    return kept


def read_ballot(answer: FinalsVoteResponse, labels: list[str]) -> RankedBallot:
    ranks = _ranks(answer, labels)
    if sorted(ranks) != sorted(labels):
        raise RuleBreak(f"Rank each of {_listed(labels)} exactly once, with no ties and none left out.")
    return _ballot(answer, ranks, labels)


def salvage_ballot(answer: FinalsVoteResponse, labels: list[str], weights: dict[str, float]) -> RankedBallot:
    """Keep the ranks that were legal, then order the rest by the voter's own scores."""
    legal = list(dict.fromkeys(rank for rank in _ranks(answer, labels) if rank in labels))
    scores = _scores(answer, labels)
    rest = [label for label in labels if label not in legal]
    rest.sort(key=lambda label: -weighted(scores.get(label, {}), weights))
    return _ballot(answer, legal + rest, labels)


def unmask_ballot(
    ballot: RankedBallot, voter: AgentId, slots: dict[str, str], codenames: dict[str, str]
) -> RankedBallot:
    """Back to Greek slots, with codenames in the prose: finalist labels mean nothing outside the vote."""

    def spoken(text: str) -> str:
        return re.sub(
            r"(?i)\bfinalist[\s_-]*(\d)\b", lambda m: codenames.get(f"FINALIST-{m[1]}", m[0]), text
        )

    return ballot.model_copy(
        update={
            "voter": voter,
            "first_place_slot": slots[ballot.first_place_slot],
            "second_place_slot": slots[ballot.second_place_slot],
            "third_place_slot": slots.get(ballot.third_place_slot, ""),
            "axis_scores": {slots[label]: card for label, card in ballot.axis_scores.items()},
            "decisive_rationale": spoken(ballot.decisive_rationale),
            "must_fix_before_build": spoken(ballot.must_fix_before_build),
        }
    )


def weakest(concepts: list[ConceptPitch]) -> ConceptPitch:
    return min(concepts, key=lambda c: (c.integrity, GREEK_SLOTS.index(c.slot_id)))


def _ranks(answer: FinalsVoteResponse, labels: list[str]) -> list[str]:
    places = (answer.first_place_slot, answer.second_place_slot, answer.third_place_slot)
    return [slot_in(place) for place in places[: len(labels)]]


def _scores(answer: FinalsVoteResponse, labels: list[str]) -> dict[str, dict[str, int]]:
    cards = {slot_in(s.slot): {axis: getattr(s, axis) for axis in AXES} for s in answer.scores}
    return {label: card for label, card in cards.items() if label in labels}


def _ballot(answer: FinalsVoteResponse, ranks: list[str], labels: list[str]) -> RankedBallot:
    first, second, *third = ranks
    return RankedBallot(
        first_place_slot=first,
        second_place_slot=second,
        third_place_slot=third[0] if third else "",
        axis_scores=_scores(answer, labels),
        decisive_rationale=answer.decisive_rationale,
        must_fix_before_build=answer.must_fix_before_build,
    )


def _listed(slots) -> str:
    return ", ".join(sorted(slots))
