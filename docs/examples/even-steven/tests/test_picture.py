import pytest

from even_steven.model import Expense, Payment, PersonTotal, Problem, Trip
from even_steven.picture import OWED_CHAR, PAID_CHAR, render


def make_trip(*amounts, problems=()):
    expenses = tuple(
        Expense(number, "Ana", cents, "food", ("Ana",))
        for number, cents in enumerate(amounts, start=1)
    )
    return Trip(("Ana",), expenses, tuple(problems))


def bar_lines(output):
    return output.split("\n\n")[1].split("\n")


EXAMPLE = (
    make_trip(8450, 3000, 12000),
    [
        PersonTotal("Ana", 8450, 10317),
        PersonTotal("Ben", 3000, 4317),
        PersonTotal("Cleo", 12000, 8816),
    ],
    [Payment("Ana", "Cleo", 1867), Payment("Ben", "Cleo", 1317)],
)


def test_worked_example_text():
    lines = render(*EXAMPLE).split("\n")
    assert lines[:3] == [
        "Even Steven: 3 expenses, 234.50 in total",
        "\u2588 paid: what they put in   \u2591 owed: their share",
        "",
    ]
    assert lines[3] == "Ana   paid  " + "\u2588" * 37 + " " * 15 + "   84.50"
    assert lines[4] == "      owed  " + "\u2591" * 45 + " " * 7 + "  103.17"
    assert lines[9:] == [
        "",
        "To settle up, 2 payments:",
        "  Ana pays 18.67 to Cleo.",
        "  Ben pays 13.17 to Cleo.",
    ]


def test_worked_example_bars():
    lines = bar_lines(render(*EXAMPLE))
    assert [line.count(PAID_CHAR) for line in lines[::2]] == [37, 13, 52]
    assert [len(line) for line in lines] == [72] * 6


def test_tiny_amount_gets_a_bar_and_zero_does_not():
    totals = [
        PersonTotal("Ana", 1, 0),
        PersonTotal("Ben", 1000000, 1),
        PersonTotal("Cleo", 0, 1000000),
    ]
    lines = bar_lines(render(make_trip(1000001), totals, []))
    assert [line.count(PAID_CHAR) for line in lines[::2]] == [1, 50, 0]
    assert [line.count(OWED_CHAR) for line in lines[1::2]] == [0, 1, 50]


def test_all_zero_totals_have_empty_bars():
    lines = bar_lines(render(make_trip(1), [PersonTotal("Ana", 0, 0)], []))
    assert lines[0] == "Ana  paid" + " " * 59 + "0.00"
    assert PAID_CHAR not in lines[0] and OWED_CHAR not in lines[1]


def test_bar_length_rounds_half_up():
    totals = [PersonTotal("Ana", 20, 5), PersonTotal("Ben", 3, 1)]
    lines = bar_lines(render(make_trip(20), totals, [], width=0))
    assert [line.count(PAID_CHAR) for line in lines[::2]] == [10, 2]
    assert [line.count(OWED_CHAR) for line in lines[1::2]] == [3, 1]


def test_huge_amounts_stay_exact():
    huge = 10**30
    totals = [PersonTotal("Ana", huge, huge // 2)]
    lines = bar_lines(render(make_trip(huge), totals, []))
    # Name 3, money 32 (29 digits, point, 2 digits) and 10 fixed columns.
    assert lines[0].count(PAID_CHAR) == 72 - 3 - 32 - 10
    assert [len(line) for line in lines] == [72, 72]


def test_one_expense_and_no_payments():
    output = render(make_trip(500), [PersonTotal("Ana", 500, 500)], [])
    assert output.startswith("Even Steven: 1 expense, 5.00 in total\n")
    assert output.endswith("\n\nNobody owes anybody anything.")


def test_one_payment_heading():
    output = render(make_trip(500), [], [Payment("Ben", "Ana", 5)])
    assert output.endswith("\n\nTo settle up, 1 payment:\n  Ben pays 0.05 to Ana.")


def test_expenses_without_totals_leave_no_gap():
    blocks = render(make_trip(500), [], []).split("\n\n")
    assert len(blocks) == 2
    assert blocks[1] == "Nobody owes anybody anything."


def test_empty_trip():
    assert render(make_trip(), [], []) == "Even Steven: no expenses found"


def test_no_expenses_leaves_out_bars_and_payments():
    trip = make_trip(problems=[Problem(3, "Ben gave Ana 5", "some reason")])
    output = render(trip, [PersonTotal("Ana", 1, 1)], [Payment("Ana", "Ben", 1)])
    assert output == (
        "Even Steven: no expenses found\n"
        "\n"
        "Not understood and left out:\n"
        '  Line 3: "Ben gave Ana 5" - some reason'
    )


def test_problems_come_last_in_given_order():
    trip = make_trip(500, problems=[Problem(9, "b", "x"), Problem(2, "a", "y")])
    assert render(trip, [], []).endswith(
        "anything.\n\nNot understood and left out:\n"
        '  Line 9: "b" - x\n  Line 2: "a" - y'
    )


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("x" * 50, "x" * 50),
        ("x" * 51, "x" * 49 + "\u2026"),
        ("a\tb\x1b[31m\u200b\n", "a?b?[31m??"),
        ("\t" * 51, "?" * 49 + "\u2026"),
        ("caf\u00e9 \U0001f355", "caf\u00e9 \U0001f355"),
        ("", ""),
    ],
)
def test_problem_text(text, shown):
    output = render(make_trip(problems=[Problem(1, text, "why")]), [], [])
    assert output.split("\n")[-1] == f'  Line 1: "{shown}" - why'


def test_long_names_are_shortened_only_next_to_bars():
    exact, long = "A" * 14, "B" * 15
    totals = [PersonTotal(exact, 500, 250), PersonTotal(long, 0, 250)]
    output = render(make_trip(500), totals, [Payment(long, exact, 250)])
    lines = bar_lines(output)
    assert lines[0].startswith(exact + "  paid")
    assert lines[2].startswith("B" * 13 + "\u2026  paid")
    assert [len(line) for line in lines] == [72] * 4
    assert output.endswith(f"  {long} pays 2.50 to {exact}.")


@pytest.mark.parametrize(
    ("width", "bar_width"), [(-5, 10), (0, 10), (27, 10), (28, 11), (200, 183)]
)
def test_width_limits(width, bar_width):
    # Name 3, money 4 and 10 fixed columns leave width - 17 for the bar.
    lines = bar_lines(
        render(make_trip(500), [PersonTotal("Ana", 500, 500)], [], width=width)
    )
    assert lines[0].count(PAID_CHAR) == bar_width


def test_names_and_reasons_cannot_break_lines_or_add_escape_codes():
    name = "A\n\x1b[31m\u2028b"
    trip = make_trip(500, problems=[Problem(1, "t", "bad\nreason  ")])
    output = render(trip, [PersonTotal(name, 500, 500)], [Payment(name, "Ben", 5)])
    assert "\x1b" not in output and "\u2028" not in output
    assert "  A??[31m?b pays 0.05 to Ben." in output.split("\n")
    assert output.endswith("- bad?reason")


def test_unusual_but_harmless_names_are_kept():
    name = "Jo\u00a0\U0001f469\u200d\U0001f373 {x} %s"
    output = render(make_trip(500), [], [Payment(name, "Ben", 5)])
    assert f"  {name} pays 0.05 to Ben." in output


def test_layout_rules_and_repeated_calls(capsys):
    trip = make_trip(500, problems=[Problem(1, "t", "")])
    arguments = (trip, [PersonTotal("", 500, 0)], [Payment("Ana", "Ben", 5)])
    output = render(*arguments)
    assert output == render(*arguments)
    assert not output.endswith("\n")
    assert "\n\n\n" not in output
    assert all(line == line.rstrip() for line in output.split("\n"))
    assert capsys.readouterr().out == ""


def test_many_people():
    totals = [PersonTotal(f"P{number}", number, 5) for number in range(5000)]
    lines = bar_lines(render(make_trip(500), totals, []))
    assert len(lines) == 10000
    assert {len(line) for line in lines} == {72}
