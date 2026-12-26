"""Gauntlet tests for even_steven.ledger promises."""

from functools import lru_cache
from random import Random
import time


def _assert_valid_settlement(totals, payments):
    balances = [person.balance_cents for person in totals]
    positions = {person.name: i for i, person in enumerate(totals)}
    assert isinstance(payments, tuple)
    net = [0] * len(balances)
    last_pair = (-1, -1)
    for payment in payments:
        assert type(payment.cents) is int
        assert payment.cents > 0
        payer_idx = positions[payment.payer]
        receiver_idx = positions[payment.receiver]
        assert (payer_idx, receiver_idx) > last_pair
        last_pair = (payer_idx, receiver_idx)
        assert balances[payer_idx] < 0
        assert balances[receiver_idx] > 0
        net[payer_idx] -= payment.cents
        net[receiver_idx] += payment.cents
    assert net == balances


@lru_cache(None)
def _brute_force_min_payments(nonzero_sorted_balances):
    if not nonzero_sorted_balances:
        return 0
    best = len(nonzero_sorted_balances)
    for i, debt in enumerate(nonzero_sorted_balances):
        for j, credit in enumerate(nonzero_sorted_balances):
            if debt < 0 < credit:
                rest = list(nonzero_sorted_balances)
                amount = min(-debt, credit)
                rest[i] += amount
                rest[j] -= amount
                next_state = tuple(sorted(x for x in rest if x))
                best = min(best, 1 + _brute_force_min_payments(next_state))
    return best


def test_compute_totals_distributes_small_remainder_in_expense_order():
    """Promise: "Split the amount with base, extra = divmod(amount_cents, len(participants)): every participant's share grows by base, and the first `extra` participants, in the order of expense.participants, by one cent more. So the sum of shares always equals the sum paid. trip.problems is ignored." Checks splitting fewer cents than participants across a non-alphabetical order with problems present."""
    from even_steven.ledger import compute_totals
    from even_steven.model import Expense, PersonTotal, Problem, Trip

    people = ("Zoe", "Ana", "Kai", "Ben", "Eve")
    trip = Trip(
        people=people,
        expenses=(
            Expense(1, "Eve", 2, "stamp", ("Kai", "Zoe", "Ben", "Ana", "Eve")),
            Expense(2, "Zoe", 7, "gum", ("Ben", "Kai", "Ana")),
        ),
        problems=(Problem(3, "bad line", "could not parse"),),
    )
    totals = compute_totals(trip)
    assert totals == (
        PersonTotal("Zoe", 7, 1),
        PersonTotal("Ana", 0, 2),
        PersonTotal("Kai", 0, 3),
        PersonTotal("Ben", 0, 3),
        PersonTotal("Eve", 2, 0),
    )
    assert sum(t.paid_cents for t in totals) == sum(t.share_cents for t in totals)


def test_compute_totals_rejects_invalid_expenses_after_valid_ones():
    """Promise: "Raise ValueError if an expense has no participants, or its payer or a participant is not in trip.people." Checks that invalid expenses are rejected even when preceded by valid expenses or when trip.people is empty."""
    from even_steven.ledger import compute_totals
    from even_steven.model import Expense, Trip

    people = ("Ana", "Ben")
    valid = Expense(1, "Ana", 100, "lunch", people)
    invalid_cases = [
        Trip(people, (valid, Expense(2, "Ana", 50, "empty", ())), ()),
        Trip(people, (valid, Expense(2, "Ghost", 50, "who", people)), ()),
        Trip(people, (valid, Expense(2, "Ana", 50, "guest", ("Ana", "Ghost"))), ()),
        Trip((), (Expense(1, "Ana", 10, "solo", ("Ana",)),), ()),
    ]
    for trip in invalid_cases:
        try:
            compute_totals(trip)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected ValueError for trip {trip!r}")


def test_settle_uses_only_balance_and_ignores_gross_paid_and_share():
    """Promise: "settle: uses only name and balance_cents (positive gets money, negative pays)." Checks that large offsetting paid and share amounts produce the same settlement as minimal amounts and zero-balance people do not appear."""
    from even_steven.ledger import settle
    from even_steven.model import PersonTotal

    minimal = (
        PersonTotal("A", 6, 0),
        PersonTotal("B", 5, 0),
        PersonTotal("C", 4, 0),
        PersonTotal("D", 0, 9),
        PersonTotal("E", 0, 6),
        PersonTotal("Z", 0, 0),
    )
    inflated = (
        PersonTotal("A", 1_000_006, 1_000_000),
        PersonTotal("B", 500_005, 500_000),
        PersonTotal("C", 250_004, 250_000),
        PersonTotal("D", 900_000, 900_009),
        PersonTotal("E", 300_000, 300_006),
        PersonTotal("Z", 777_777, 777_777),
    )
    p_min = settle(minimal)
    p_inf = settle(inflated)
    assert p_min == p_inf
    assert len(p_min) == 3
    _assert_valid_settlement(inflated, p_inf)


def test_settle_pairs_first_match_in_input_order_and_sorts_by_position():
    """Promise: "1. Drop people with balance zero. Pair off people with exactly opposite balances (first match in input order); each pair is a group of its own." and "Return all payments sorted by the payer's position in totals, then the receiver's position." Checks opposite-balance FIFO matching and position-based sorting on reverse-alphabetical names."""
    from even_steven.ledger import settle
    from even_steven.model import Payment, PersonTotal

    totals = (
        PersonTotal("Z", 5, 0),
        PersonTotal("Y", 5, 0),
        PersonTotal("X", 0, 5),
        PersonTotal("W", 0, 5),
    )
    assert settle(totals) == (
        Payment("X", "Z", 5),
        Payment("W", "Y", 5),
    )


def test_settle_achieves_minimum_at_exact_limit_within_time_budget():
    """Promise: "2. If at most EXACT_LIMIT people remain, divide them into the largest possible number of groups that each sum to zero... With 16 people left after pairing it should finish in a few seconds at most." Checks exact optimal partitioning of 16 unmatched people into 4 zero-sum groups (12 payments) and completes quickly."""
    from even_steven.ledger import EXACT_LIMIT, settle
    from even_steven.model import PersonTotal

    assert EXACT_LIMIT == 16
    # Four independent zero-sum groups of size 4, no opposite pairs:
    # sum magnitudes grow so no cross-group cancellation can beat 4 groups.
    balances = [
        1, 2, 4, -7,
        10, 20, 40, -70,
        100, 200, 400, -700,
        1000, 2000, 4000, -7000,
    ]
    totals = tuple(
        PersonTotal(f"P{i:02d}", max(0, b), max(0, -b))
        for i, b in enumerate(balances)
    )
    start = time.perf_counter()
    payments = settle(totals)
    elapsed = time.perf_counter() - start
    assert elapsed < 3.0
    assert len(payments) == 12
    _assert_valid_settlement(totals, payments)


def test_settle_above_exact_limit_is_valid_deterministic_and_non_mutating():
    """Promise: "If more than EXACT_LIMIT remain, treat them all as one group (correct, perhaps not minimal)." and "The input is not modified and the result is deterministic." Checks 17 unmatched people settle cleanly, repeat identically, and leave the input list untouched."""
    from even_steven.ledger import settle
    from even_steven.model import PersonTotal

    balances = [2**i for i in range(16)]
    balances.append(-sum(balances))
    totals_list = [
        PersonTotal(f"P{i:02d}", max(0, b), max(0, -b))
        for i, b in enumerate(balances)
    ]
    snapshot = totals_list.copy()
    first = settle(totals_list)
    second = settle(tuple(snapshot))
    assert totals_list == snapshot
    assert first == second
    assert len(first) <= len(balances) - 1
    _assert_valid_settlement(snapshot, first)


def test_settle_matches_independent_brute_force_on_seeded_random_cases():
    """Promise: "The number of payments must be the true minimum, which plain largest-to-largest matching does not guarantee." Checks 100 seeded random balance lists against an independent brute-force minimum payment solver."""
    from even_steven.ledger import settle
    from even_steven.model import PersonTotal

    rng = Random(4207)
    for _ in range(100):
        count = rng.randint(1, 8)
        balances = [rng.randint(-7, 7) for _ in range(count)]
        balances.append(-sum(balances))
        totals = tuple(
            PersonTotal(f"P{i}", max(0, b), max(0, -b))
            for i, b in enumerate(balances)
        )
        payments = settle(totals)
        _assert_valid_settlement(totals, payments)
        expected_min = _brute_force_min_payments(tuple(sorted(b for b in balances if b)))
        assert len(payments) == expected_min


def test_settle_handles_very_large_integer_balances_without_float_loss():
    """Promise: "All money is int cents; never use float." Checks that balances far beyond IEEE-754 float64 precision remain exact integer cents."""
    from even_steven.ledger import settle
    from even_steven.model import Payment, PersonTotal

    base = 10**50
    totals = (
        PersonTotal("A", base + 1, 0),
        PersonTotal("B", base + 2, 0),
        PersonTotal("C", 0, 2 * base + 3),
    )
    payments = settle(totals)
    assert payments == (
        Payment("C", "A", base + 1),
        Payment("C", "B", base + 2),
    )
    for payment in payments:
        assert type(payment.cents) is int
