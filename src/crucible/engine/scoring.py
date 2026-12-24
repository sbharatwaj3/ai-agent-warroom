"""Who won, who landed the killing blow and whose critique saved the champion. Pure functions."""

from __future__ import annotations

from pydantic import BaseModel

from crucible.contracts import AXES, GREEK_SLOTS, AgentId, AttackRecord, RankedBallot

_WEIGHT_OF = {"MINOR": 1, "MAJOR": 2, "FATAL": 3}


class Tally(BaseModel):
    points: dict[str, int]
    order: list[str]  # best first
    decided_by: str


def ranking(ballot: RankedBallot) -> list[str]:
    places = (ballot.first_place_slot, ballot.second_place_slot, ballot.third_place_slot)
    return [slot for slot in places if slot]


def tally(
    ballots: list[RankedBallot],
    authors: dict[str, AgentId],
    attacks: list[AttackRecord],
    weights: dict[str, float],
) -> Tally:
    """Borda count over rivals' ballots only: a voter's points for its own concept do not count."""

    def rival_ballots(slot: str) -> list[RankedBallot]:
        return [b for b in ballots if b.voter != authors[slot]]

    def points(slot: str) -> int:
        return sum(len(authors) - 1 - ranking(b).index(slot) for b in rival_ballots(slot))

    def average_points(slot: str) -> float:
        """An absent voter's concept is ranked by one rival more than the others; that must not help it."""
        return round(points(slot) / max(1, len(rival_ballots(slot))), 6)

    def rival_mean(slot: str, axis_weights: dict[str, float]) -> float:
        cards = [b.axis_scores[slot] for b in rival_ballots(slot) if slot in b.axis_scores]
        if not cards:
            return 0.0
        return round(sum(weighted(card, axis_weights) for card in cards) / len(cards), 6)

    uneven = len({len(rival_ballots(slot)) for slot in authors}) > 1
    tie = "a tie on average points" if uneven else "a tie on points"
    # Each criterion is "higher is better"; the first one that separates the top two decides.
    criteria = [
        (
            "average points per rival ballot, as not everyone voted" if uneven else "points from rivals",
            average_points,
        ),
        (
            f"{tie}, broken by rivals' scores for originality and utility",
            lambda slot: rival_mean(slot, {"originality": 0.5, "utility": 0.5}),
        ),
        (
            f"{tie} and scores, broken by fewest fatal attacks left standing",
            lambda slot: -len([a for a in standing(slot, attacks) if a.severity == "FATAL"]),
        ),
        (f"{tie}, broken by rivals' weighted score over all axes", lambda s: rival_mean(s, weights)),
        ("a complete tie, settled by slot order", lambda slot: -GREEK_SLOTS.index(slot)),
    ]
    marks = {slot: [criterion(slot) for _, criterion in criteria] for slot in authors}
    order = sorted(authors, key=marks.__getitem__, reverse=True)
    decided_by = next(
        reason
        for (reason, _), best, second in zip(criteria, marks[order[0]], marks[order[1]], strict=True)
        if best != second
    )
    if not ballots:
        decided_by = f"no ballots were cast, so {decided_by}"
    return Tally(points={slot: points(slot) for slot in sorted(authors)}, order=order, decided_by=decided_by)


def weighted(card: dict[str, int], weights: dict[str, float]) -> float:
    return sum(card.get(axis, 0) * weights.get(axis, 0) for axis in AXES)


def standing(slot: str, attacks: list[AttackRecord]) -> list[AttackRecord]:
    return [a for a in attacks if a.target_slot == slot and a.tribunal_ruling != "OVERRULED"]


def heaviest(attacks: list[AttackRecord]) -> AttackRecord | None:
    """The first of equals, so the answer is stable."""
    return max(attacks, key=lambda a: _WEIGHT_OF[a.severity], default=None)


def killing_attack(slot: str, attacks: list[AttackRecord]) -> AttackRecord | None:
    return heaviest(standing(slot, attacks))


def saving_attack(
    champion_slot: str, most_useful_attack_id: str, mutated_attack_ids: list[str], attacks: list[AttackRecord]
) -> AttackRecord | None:
    on_champion = {a.attack_id: a for a in attacks if a.target_slot == champion_slot}
    if most_useful_attack_id in on_champion:
        return on_champion[most_useful_attack_id]
    return heaviest([on_champion[i] for i in mutated_attack_ids if i in on_champion])


def saving_critic(
    champion_slot: str, most_useful_attack_id: str, mutated_attack_ids: list[str], attacks: list[AttackRecord]
) -> AgentId | None:
    saved_by = saving_attack(champion_slot, most_useful_attack_id, mutated_attack_ids, attacks)
    return saved_by.attacker if saved_by else None
