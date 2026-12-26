"""Split trip expenses and settle outstanding balances in whole cents."""

from collections import defaultdict, deque
from collections.abc import Sequence
from heapq import heapify, heappop, heappush

from even_steven.model import Expense, Payment, PersonTotal, Trip


def compute_totals(trip: Trip) -> tuple[PersonTotal, ...]:
    """Give leftover cents to the first participants in each expense."""
    paid = dict.fromkeys(trip.people, 0)
    shares = dict.fromkeys(trip.people, 0)
    expense: Expense
    for expense in trip.expenses:
        if not expense.participants:
            raise ValueError("Expense has no participants")
        if expense.payer not in paid:
            raise ValueError("Unknown payer")
        paid[expense.payer] += expense.amount_cents
        base, extra = divmod(expense.amount_cents, len(expense.participants))
        for position, name in enumerate(expense.participants):
            if name not in shares:
                raise ValueError("Unknown participant")
            shares[name] += base + (position < extra)
    return tuple(PersonTotal(name, paid[name], shares[name]) for name in trip.people)


EXACT_LIMIT = 16


def _partition(indices: list[int], balances: list[int]) -> list[list[int]]:
    """Find the most zero-sum groups among the unmatched people."""
    if len(indices) > EXACT_LIMIT:
        return [indices]

    size = 1 << len(indices)
    sums = [0] * size
    best = [0] * size
    choice = [0] * size
    for mask in range(1, size):
        bit = mask & -mask
        sums[mask] = sums[mask ^ bit] + balances[indices[bit.bit_length() - 1]]
        # Each zero-sum mask on a chain of removals marks a group boundary.
        remaining = mask
        score = -1
        while remaining:
            bit = remaining & -remaining
            if best[mask ^ bit] > score:
                score = best[mask ^ bit]
                choice[mask] = bit
            remaining ^= bit
        best[mask] = score + (sums[mask] == 0)

    groups = []
    mask = size - 1
    while mask:
        if sums[mask] == 0:
            groups.append([])
        bit = choice[mask]
        groups[-1].append(indices[bit.bit_length() - 1])
        mask ^= bit
    return groups


def settle(totals: Sequence[PersonTotal]) -> tuple[Payment, ...]:
    """Minimize payments when at most EXACT_LIMIT people lack exact matches."""
    balances = [person.balance_cents for person in totals]
    if sum(balances):
        raise ValueError("Balances must sum to zero")

    # Queue original positions so equal amounts are matched in input order.
    waiting = defaultdict(deque)
    transfers = []
    for i, amount in enumerate(balances):
        if not amount:
            continue
        if waiting[-amount]:
            j = waiting[-amount].popleft()
            payer, receiver = (i, j) if amount < 0 else (j, i)
            transfers.append((payer, receiver, abs(amount)))
        else:
            waiting[amount].append(i)

    unmatched = sorted(i for queue in waiting.values() for i in queue)
    for group in _partition(unmatched, balances):
        # Negative amounts put the largest debt and credit first in min-heaps.
        debts = [(balances[i], i) for i in group if balances[i] < 0]
        credits = [(-balances[i], i) for i in group if balances[i] > 0]
        heapify(debts)
        heapify(credits)
        while debts:
            debt, payer = heappop(debts)
            credit, receiver = heappop(credits)
            cents = min(-debt, -credit)
            transfers.append((payer, receiver, cents))
            if debt + cents:
                heappush(debts, (debt + cents, payer))
            if credit + cents:
                heappush(credits, (credit + cents, receiver))

    return tuple(
        Payment(totals[payer].name, totals[receiver].name, cents)
        for payer, receiver, cents in sorted(transfers)
    )
