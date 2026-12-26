"""Gauntlet tests for even_steven.picture."""
from __future__ import annotations

import inspect


def test_public_interface_matches_promised_names_and_defaults():
    """Promise: 'PAID_CHAR = "\\u2588"   # full block', 'OWED_CHAR = "\\u2591"   # light shade', and 'def render(trip: Trip, totals: Sequence[PersonTotal], payments: Sequence[Payment], width: int = 72) -> str: ...'.

    Verifies the exported constants, parameter names, order, and default width.
    """
    from even_steven import picture

    assert picture.PAID_CHAR == "\u2588"
    assert picture.OWED_CHAR == "\u2591"
    sig = inspect.signature(picture.render)
    params = list(sig.parameters.values())
    assert [p.name for p in params] == ["trip", "totals", "payments", "width"]
    assert params[3].default == 72


def test_worked_example_matches_exact_bar_lengths_widths_and_sentences():
    """Promise: 'In the worked example the first line is ''Even Steven: 3 expenses, 234.50 in total'' and the last line is ''  Ben pays 13.17 to Cleo.''' and 'the paid bars of Ana, Ben and Cleo contain 37, 13 and 52 full blocks, and every bar line is 72 characters long.'

    Checks every line of the worked example including both paid and owed bars and payment sentences.
    """
    from even_steven.model import Expense, Payment, PersonTotal, Trip
    from even_steven.picture import OWED_CHAR, PAID_CHAR, render

    trip = Trip(
        people=("Ana", "Ben", "Cleo"),
        expenses=(
            Expense(1, "Ana", 8450, "dinner", ("Ana", "Ben", "Cleo")),
            Expense(2, "Ben", 3000, "lunch", ("Ana", "Ben", "Cleo")),
            Expense(3, "Cleo", 12000, "hotel", ("Ana", "Ben", "Cleo")),
        ),
        problems=(),
    )
    totals = (
        PersonTotal("Ana", 8450, 10317),
        PersonTotal("Ben", 3000, 4317),
        PersonTotal("Cleo", 12000, 8816),
    )
    payments = (
        Payment("Ana", "Cleo", 1867),
        Payment("Ben", "Cleo", 1317),
    )

    out = render(trip, totals, payments, width=72)
    blocks = out.split("\n\n")
    assert len(blocks) == 3

    headline = blocks[0].split("\n")
    assert headline == [
        "Even Steven: 3 expenses, 234.50 in total",
        f"{PAID_CHAR} paid: what they put in   {OWED_CHAR} owed: their share",
    ]

    bar_lines = blocks[1].split("\n")
    assert len(bar_lines) == 6
    assert all(len(line) == 72 for line in bar_lines)
    assert [line.count(PAID_CHAR) for line in bar_lines[::2]] == [37, 13, 52]
    assert [line.count(OWED_CHAR) for line in bar_lines[1::2]] == [45, 19, 38]

    pay_lines = blocks[2].split("\n")
    assert pay_lines == [
        "To settle up, 2 payments:",
        "  Ana pays 18.67 to Cleo.",
        "  Ben pays 13.17 to Cleo.",
    ]


def test_bar_rounding_uses_exact_integer_half_up_formula():
    """Promise: 'Bar length is 0 for 0 cents, otherwise max(1, (2 * cents * B + top) // (2 * top)) in integer arithmetic.' and 'If top is 0 all bars are empty.'

    Checks half-up ties (2.5 -> 3, 7.5 -> 8), tiny non-zero values, zero, and huge integers where floats lose precision.
    """
    from even_steven.model import Expense, PersonTotal, Trip
    from even_steven.picture import OWED_CHAR, PAID_CHAR, render

    trip = Trip(("Ana", "Ben"), (Expense(1, "Ana", 1, "x", ("Ana",)),), ())

    # width=0 forces B=10; top=4 -> 1/4*10=2.5 rounds to 3, 3/4*10=7.5 rounds to 8.
    totals = (
        PersonTotal("Ana", 4, 0),
        PersonTotal("Ben", 1, 3),
    )
    bars = render(trip, totals, (), width=0).split("\n\n")[1].split("\n")
    assert [line.count(PAID_CHAR) for line in bars[::2]] == [10, 3]
    assert [line.count(OWED_CHAR) for line in bars[1::2]] == [0, 8]

    # Tiny non-zero next to very large value keeps bar length 1; zero stays 0.
    huge = 10**25
    totals_huge = (
        PersonTotal("Ana", huge, 0),
        PersonTotal("Ben", 1, 1),
    )
    bars_huge = render(trip, totals_huge, (), width=72).split("\n\n")[1].split("\n")
    # 10**25 cents = 10**23.00 -> 24 + 1 + 2 = 27 chars; N=3, M=27 -> B=72-3-27-10=32.
    assert [line.count(PAID_CHAR) for line in bars_huge[::2]] == [32, 1]
    assert [line.count(OWED_CHAR) for line in bars_huge[1::2]] == [0, 1]

    # All zeros produce empty bars.
    bars_zero = render(trip, (PersonTotal("Ana", 0, 0),), ()).split("\n\n")[1].split("\n")
    assert PAID_CHAR not in bars_zero[0]
    assert OWED_CHAR not in bars_zero[1]


def test_long_names_are_shortened_only_in_the_bars_block():
    """Promise: 'A name longer than 14 characters is shown as its first 13 plus ''\\u2026'' in this block only.' and 'f\"  {payer} pays {format_money(cents)} to {receiver}.\" with full, unshortened names.'

    Checks the exact 14-char vs 15-char boundary in bars while preserving full names in payments.
    """
    from even_steven.model import Expense, Payment, PersonTotal, Trip
    from even_steven.picture import render

    exact_14 = "A" * 14
    over_15 = "B" * 13 + "YZ"
    trip = Trip((exact_14, over_15), (Expense(1, over_15, 500, "x", (exact_14,)),), ())
    totals = (
        PersonTotal(exact_14, 0, 500),
        PersonTotal(over_15, 500, 0),
    )
    payments = (Payment(exact_14, over_15, 500),)

    blocks = render(trip, totals, payments).split("\n\n")
    bar_lines = blocks[1].split("\n")
    assert bar_lines[0].startswith(exact_14 + "  paid")
    assert bar_lines[2].startswith("B" * 13 + "\u2026  paid")
    assert blocks[2].endswith(f"  {exact_14} pays 5.00 to {over_15}.")


def test_empty_trip_with_problems_omits_bars_and_payments_but_keeps_problems():
    """Promise: 'Without expenses the block is the single line ''Even Steven: no expenses found'', and blocks 2 and 3 are left out.' and 'Block 4, only if trip.problems is not empty'.

    Verifies that even when totals and payments are supplied, an empty trip renders only headline and problems.
    """
    from even_steven.model import Payment, PersonTotal, Problem, Trip
    from even_steven.picture import render

    trip = Trip(
        people=(),
        expenses=(),
        problems=(Problem(3, "Ben gave Ana 5", "some reason"),),
    )
    out = render(trip, (PersonTotal("Ana", 100, 100),), (Payment("Ana", "Ben", 100),))
    assert out == (
        "Even Steven: no expenses found\n"
        "\n"
        "Not understood and left out:\n"
        '  Line 3: "Ben gave Ana 5" - some reason'
    )


def test_problem_text_replaces_non_printable_chars_before_truncating():
    """Promise: 'In text, first replace every character for which str.isprintable() is False by ''?'', then, if longer than 50 characters, use the first 49 plus ''\\u2026''.'

    Verifies non-printable replacement and 50-character truncation happen in the promised order.
    """
    from even_steven.model import Problem, Trip
    from even_steven.picture import render

    raw = "\x1b\n\r\t\u2028\u200b" + ("x" * 45)  # 51 chars total
    trip = Trip((), (), (Problem(7, raw, "bad line"),))
    out = render(trip, (), ())
    lines = out.split("\n")
    expected_text = "?" * 6 + "x" * 43 + "\u2026"
    assert len(expected_text) == 50
    assert lines[-1] == f'  Line 7: "{expected_text}" - bad line'


def test_output_has_no_trailing_spaces_escape_codes_or_stdout(capsys):
    """Promise: 'render returns lines joined by ''\\n'', without a trailing newline, no colours or escape codes, and no trailing spaces on any line. It prints nothing and computes no shares or payments itself.'

    Checks formatting invariants across all four blocks including empty/whitespace reasons and ANSI-bearing inputs.
    """
    from even_steven.model import Expense, Payment, PersonTotal, Problem, Trip
    from even_steven.picture import render

    trip = Trip(
        people=("Ana",),
        expenses=(Expense(1, "Ana", 100, "coffee", ("Ana",)),),
        problems=(
            Problem(2, "bad\x1b[31mred\x1b[0m", "trailing   "),
            Problem(4, "empty reason", ""),
        ),
    )
    totals = (PersonTotal("\x1b[32mAna\x1b[0m", 100, 100),)
    payments = (Payment("\x1b[32mAna\x1b[0m", "Ben", 50),)

    out = render(trip, totals, payments)
    assert capsys.readouterr().out == ""
    assert not out.endswith("\n")
    assert "\x1b" not in out
    assert "\n\n\n" not in out
    assert len(out.split("\n\n")) == 4
    assert all(line == line.rstrip() for line in out.split("\n"))
