"""Turns finished results into one compact text picture."""
from __future__ import annotations

import unicodedata
from collections.abc import Sequence

from even_steven.model import Payment, PersonTotal, Problem, Trip, format_money

PAID_CHAR = "\u2588"   # full block
OWED_CHAR = "\u2591"   # light shade

MAX_NAME = 14          # longest name shown next to a bar
MAX_PROBLEM_TEXT = 50  # longest piece of a left-out line that is shown
MIN_BAR_WIDTH = 10
FIXED_COLUMNS = 10     # "  paid  " before the bar and "  " after it


def render(
    trip: Trip,
    totals: Sequence[PersonTotal],
    payments: Sequence[Payment],
    width: int = 72,
) -> str:
    """Return the whole picture: blocks of lines separated by one empty line."""
    blocks = [_headline(trip)]
    if trip.expenses:
        if totals:
            blocks.append(_bars(totals, width))
        blocks.append(_payments(payments))
    if trip.problems:
        blocks.append(_problems(trip.problems))
    return "\n\n".join(
        "\n".join(line.rstrip() for line in block) for block in blocks
    )


def _headline(trip: Trip) -> list[str]:
    count = len(trip.expenses)
    if count == 0:
        return ["Even Steven: no expenses found"]
    word = "expense" if count == 1 else "expenses"
    total = format_money(sum(expense.amount_cents for expense in trip.expenses))
    return [
        f"Even Steven: {count} {word}, {total} in total",
        f"{PAID_CHAR} paid: what they put in   {OWED_CHAR} owed: their share",
    ]


def _bars(totals: Sequence[PersonTotal], width: int) -> list[str]:
    names = [_shorten(_one_line(person.name), MAX_NAME) for person in totals]
    amounts = [
        cents for person in totals for cents in (person.paid_cents, person.share_cents)
    ]
    top = max(amounts)
    name_width = max(len(name) for name in names)
    money_width = max(len(format_money(cents)) for cents in amounts)
    bar_width = max(MIN_BAR_WIDTH, width - name_width - money_width - FIXED_COLUMNS)

    def line(name: str, label: str, char: str, cents: int) -> str:
        bar = char * _bar_length(cents, top, bar_width)
        money = format_money(cents)
        return f"{name:<{name_width}}  {label}  {bar:<{bar_width}}  {money:>{money_width}}"

    lines = []
    for name, person in zip(names, totals):
        lines.append(line(name, "paid", PAID_CHAR, person.paid_cents))
        lines.append(line("", "owed", OWED_CHAR, person.share_cents))
    return lines


def _bar_length(cents: int, top: int, bar_width: int) -> int:
    """Scale to bar_width, rounding half up; any money at all shows at least 1."""
    if cents == 0:
        return 0
    return max(1, (2 * cents * bar_width + top) // (2 * top))


def _payments(payments: Sequence[Payment]) -> list[str]:
    if not payments:
        return ["Nobody owes anybody anything."]
    word = "payment" if len(payments) == 1 else "payments"
    lines = [f"To settle up, {len(payments)} {word}:"]
    for payment in payments:
        payer, receiver = _one_line(payment.payer), _one_line(payment.receiver)
        lines.append(f"  {payer} pays {format_money(payment.cents)} to {receiver}.")
    return lines


def _problems(problems: Sequence[Problem]) -> list[str]:
    lines = ["Not understood and left out:"]
    for problem in problems:
        printable = "".join(c if c.isprintable() else "?" for c in problem.text)
        text = _shorten(printable, MAX_PROBLEM_TEXT)
        lines.append(f'  Line {problem.line_no}: "{text}" - {_one_line(problem.reason)}')
    return lines


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"


def _one_line(text: str) -> str:
    """Replace line breaks and control characters (such as escape codes) by '?'.

    Narrower than isprintable(), so that joined emoji and unusual spaces in
    names stay as they were written.
    """
    return "".join(
        "?" if unicodedata.category(c) in ("Cc", "Zl", "Zp") else c for c in text
    )
