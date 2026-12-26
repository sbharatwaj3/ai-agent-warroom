"""Shared types. All money is a whole number of cents (int)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Expense:
    """One understood line."""
    line_no: int                   # 1-based line number in the text
    payer: str                     # spelled as in Trip.people
    amount_cents: int              # > 0
    what: str                      # e.g. "dinner"; never empty
    participants: tuple[str, ...]  # who shares it: never empty, no duplicates, all in Trip.people


@dataclass(frozen=True)
class Problem:
    """One line that was left out."""
    line_no: int   # 1-based
    text: str      # the line, stripped of surrounding whitespace
    reason: str    # short explanation for the user, no trailing full stop


@dataclass(frozen=True)
class Trip:
    people: tuple[str, ...]         # unique, in order of first appearance
    expenses: tuple[Expense, ...]   # in line order
    problems: tuple[Problem, ...]   # in line order


@dataclass(frozen=True)
class PersonTotal:
    name: str
    paid_cents: int    # >= 0, everything this person paid
    share_cents: int   # >= 0, this person's part of all expenses

    @property
    def balance_cents(self) -> int:
        """Positive: gets money back. Negative: still has to pay."""
        return self.paid_cents - self.share_cents


@dataclass(frozen=True)
class Payment:
    payer: str      # who hands over money
    receiver: str   # who gets it; never the same as payer
    cents: int      # > 0


def format_money(cents: int) -> str:
    """8450 -> '84.50', 5 -> '0.05', 0 -> '0.00', -5 -> '-0.05', 123456 -> '1234.56'."""
    sign = "-" if cents < 0 else ""
    whole, rest = divmod(abs(cents), 100)
    return f"{sign}{whole}.{rest:02d}"
