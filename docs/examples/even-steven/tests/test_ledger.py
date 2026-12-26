"""Examples, settlement invariants and an independent minimum-payment check."""

from functools import lru_cache
from random import Random
from unittest import TestCase

from even_steven.ledger import EXACT_LIMIT, compute_totals, settle
from even_steven.model import Expense, Payment, PersonTotal, Problem, Trip


PEOPLE = ("Ana", "Ben", "Cleo")


def _totals(balances):
    return tuple(
        PersonTotal(chr(65 + i), max(0, amount), max(0, -amount))
        for i, amount in enumerate(balances)
    )


@lru_cache(None)
def _minimum(balances):
    """Try every debtor-creditor pair that can clear at least one balance.

    A minimum settlement has no cycle (shifting money around one can
    eliminate an edge), so some person makes or receives just one payment.
    """
    if not balances:
        return 0
    best = len(balances)
    for i, debt in enumerate(balances):
        for j, credit in enumerate(balances):
            if debt < 0 < credit:
                rest = list(balances)
                amount = min(-debt, credit)
                rest[i] += amount
                rest[j] -= amount
                best = min(best, 1 + _minimum(tuple(sorted(x for x in rest if x))))
    return best


class LedgerTests(TestCase):
    def check_settlement(self, balances, count):
        totals = list(_totals(balances))
        original = totals.copy()
        payments = settle(totals)
        self.assertEqual(totals, original)
        self.assertEqual(payments, settle(tuple(original)))
        self.assertIsInstance(payments, tuple)
        self.assertEqual(len(payments), count)
        positions = {person.name: i for i, person in enumerate(totals)}
        received = [0] * len(balances)
        order = []
        for payment in payments:
            i, j = positions[payment.payer], positions[payment.receiver]
            order.append((i, j))
            self.assertLess(balances[i], 0)
            self.assertGreater(balances[j], 0)
            self.assertIs(type(payment.cents), int)
            self.assertGreater(payment.cents, 0)
            received[i] -= payment.cents
            received[j] += payment.cents
        self.assertEqual(order, sorted(order))
        self.assertEqual(received, list(balances))
        return payments

    def test_trip(self):
        trip = Trip(PEOPLE, (
            Expense(1, "Ana", 8450, "dinner", PEOPLE),
            Expense(2, "Ben", 3000, "petrol", PEOPLE[:2]),
            Expense(3, "Cleo", 12000, "the cabin", ("Ana", "Cleo")),
        ), ())
        totals = compute_totals(trip)
        self.assertEqual(totals, (
            PersonTotal("Ana", 8450, 10317),
            PersonTotal("Ben", 3000, 4317),
            PersonTotal("Cleo", 12000, 8816),
        ))
        self.assertEqual(settle(totals), (
            Payment("Ana", "Cleo", 1867), Payment("Ben", "Cleo", 1317),
        ))

    def test_remainders(self):
        for amount, expected in [(100, (34, 33, 33)), (1, (1, 0, 0))]:
            expense = Expense(1, "Ana", amount, "food", PEOPLE)
            totals = compute_totals(Trip(PEOPLE, (expense,), ()))
            self.assertEqual(tuple(t.share_cents for t in totals), expected)

    def test_participant_order_outside_payer_and_unused_person(self):
        big = 10**80
        trip = Trip(PEOPLE + ("李",), (
            Expense(1, "Ben", big + 1, "ride", ("李", "Ana")),
            Expense(2, "Ben", 1, "tip", ("李", "Ana")),
        ), (Problem(3, "?", "unknown"),))
        totals = compute_totals(trip)
        self.assertEqual(totals, (
            PersonTotal("Ana", 0, big // 2), PersonTotal("Ben", big + 2, 0),
            PersonTotal("Cleo", 0, 0), PersonTotal("李", 0, big // 2 + 2),
        ))
        self.assertEqual(settle(totals), (
            Payment("Ana", "Ben", big // 2), Payment("李", "Ben", big // 2 + 2),
        ))

    def test_invalid_expenses(self):
        for payer, participants in [("Ana", ()), ("X", PEOPLE), ("Ana", ("Ana", "X"))]:
            with self.subTest(payer=payer, participants=participants):
                expense = Expense(1, payer, 1, "snack", participants)
                with self.assertRaises(ValueError):
                    compute_totals(Trip(PEOPLE, (expense,), ()))

    def test_empty_and_balanced(self):
        self.assertEqual(compute_totals(Trip((), (), ())), ())
        self.assertEqual(settle(()), ())
        self.assertEqual(settle(_totals([0, 0])), ())
        with self.assertRaises(ValueError):
            settle(_totals([5, -4]))

    def test_exact_match_before_greedy(self):
        payments = self.check_settlement([6, 5, 4, -9, -6], 3)
        self.assertIn(Payment("E", "A", 6), payments)

    def test_partition_after_pairing(self):
        self.check_settlement([3, 3, 4, -5, -5, 10, -4, -6], 5)

    def test_match_and_heap_ties_use_input_positions(self):
        totals = tuple(PersonTotal(name, max(0, b), max(0, -b))
                       for name, b in zip("zyxwvuts", [7, 7, -7, -7, -4, -4, 3, 5]))
        self.assertEqual(settle(totals), (
            Payment("x", "z", 7), Payment("w", "y", 7),
            Payment("v", "s", 4), Payment("u", "t", 3), Payment("u", "s", 1),
        ))

    def test_limit_applies_after_pairing(self):
        self.assertEqual(EXACT_LIMIT, 16)
        # The two -5 balances must be grouped together. The other three
        # debtors can each form a separate group, giving 16 - 4 payments.
        remaining = [3, 3, -5, -5, 10, -6] + [100] * 8 + [-400, -400]
        self.check_settlement([11, -11, 0] + remaining, 13)

    def test_receiver_tie_and_final_sort_order(self):
        payments = self.check_settlement([4, 4, -3, -5], 3)
        self.assertEqual(payments, (
            Payment("C", "B", 3), Payment("D", "A", 4), Payment("D", "B", 1),
        ))

    def test_many_repeated_matches(self):
        self.check_settlement([-9] * 2000 + [9] * 2000, 2000)

    def test_above_limit_uses_one_group(self):
        balances = [3, 3, -5, -5, 10, -6] + [100] * 10 + [-1000]
        self.check_settlement(balances, 15)

    def test_random_minimum(self):
        rng = Random(127)
        for _ in range(100):
            balances = [rng.randint(-8, 8) for _ in range(rng.randrange(1, 8))]
            balances.append(-sum(balances))
            with self.subTest(balances=balances):
                self.check_settlement(balances, _minimum(tuple(filter(None, balances))))
