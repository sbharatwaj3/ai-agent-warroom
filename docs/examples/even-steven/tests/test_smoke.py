"""The shared types can be imported and used the way the other parts use them."""
import pytest

from even_steven.model import (
    Expense,
    Payment,
    PersonTotal,
    Problem,
    Trip,
    format_money,
)


def test_trip_holds_expenses_and_problems():
    expense = Expense(
        line_no=1,
        payer="Ana",
        amount_cents=8450,
        what="dinner",
        participants=("Ana", "Ben"),
    )
    problem = Problem(line_no=2, text="Ben paid", reason="no amount found")
    trip = Trip(people=("Ana", "Ben"), expenses=(expense,), problems=(problem,))

    assert trip.people == ("Ana", "Ben")
    assert trip.expenses[0].amount_cents == 8450
    assert trip.expenses[0].participants == ("Ana", "Ben")
    assert trip.problems[0].reason == "no amount found"


def test_balance_is_paid_minus_share():
    assert PersonTotal("Ana", 8450, 10317).balance_cents == -1867


def test_payment_fields():
    payment = Payment(payer="Ana", receiver="Ben", cents=1867)

    assert (payment.payer, payment.receiver, payment.cents) == ("Ana", "Ben", 1867)


@pytest.mark.parametrize(
    ("cents", "expected"),
    [
        (8450, "84.50"),
        (5, "0.05"),
        (0, "0.00"),
        (-5, "-0.05"),
        (123456, "1234.56"),
    ],
)
def test_format_money(cents, expected):
    assert format_money(cents) == expected
