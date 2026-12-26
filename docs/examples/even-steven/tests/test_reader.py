"""Tests for even_steven.reader."""
from __future__ import annotations

import unicodedata

from even_steven.model import Expense, Problem, Trip
from even_steven.reader import (
    REASON_AMOUNT,
    REASON_COMMA,
    REASON_NAME,
    REASON_NOBODY,
    REASON_SHAPE,
    parse_trip,
)


def test_empty_and_whitespace_only():
    assert parse_trip("") == Trip((), (), ())
    assert parse_trip("   \n\t\n\r\n  ") == Trip((), (), ())


def test_worked_example():
    text = (
        "Ana paid 84.50 for dinner\n"
        "Ben paid 30 for petrol, for Ana, Ben\n"
        "Ben gave Ana 5\n"
        "Cleo paid 120 for the cabin, for everyone but Ben\n"
    )
    trip = parse_trip(text)
    assert trip.people == ("Ana", "Ben", "Cleo")
    assert trip.expenses == (
        Expense(1, "Ana", 8450, "dinner", ("Ana", "Ben", "Cleo")),
        Expense(2, "Ben", 3000, "petrol", ("Ana", "Ben")),
        Expense(4, "Cleo", 12000, "the cabin", ("Ana", "Cleo")),
    )
    assert trip.problems == (Problem(3, "Ben gave Ana 5", REASON_SHAPE),)


def test_forward_everyone_resolution():
    text = "Ana paid 84.50 for dinner\nBen paid 30 for petrol"
    trip = parse_trip(text)
    assert trip.people == ("Ana", "Ben")
    assert trip.expenses[0].participants == ("Ana", "Ben")
    assert trip.expenses[1].participants == ("Ana", "Ben")


def test_amounts_valid():
    text = (
        "Ana paid 30 for a\n"
        "Ana paid 84.5 for b\n"
        "Ana paid 84,50 for c\n"
        "Ana paid 84,5 for d\n"
        "Ana paid 0.01 for e\n"
        "Ana paid 123456789.99 for f\n"
        "Ana paid 00.50 for g\n"
    )
    trip = parse_trip(text)
    assert trip.problems == ()
    assert [e.amount_cents for e in trip.expenses] == [
        3000,
        8450,
        8450,
        8450,
        1,
        12345678999,
        50,
    ]


def test_amounts_invalid():
    for bad in ("0", "0.00", "0,0", "-5", "+5", "$30", "1.234", "1,200", "12.", ".50", "1234567890", "١٠"):
        trip = parse_trip(f"Ana paid {bad} for tea")
        assert trip.people == ()
        assert trip.expenses == ()
        assert trip.problems == (Problem(1, f"Ana paid {bad} for tea", REASON_AMOUNT),)


def test_case_insensitive_people_and_dedup():
    text = "Ana paid 10 for tea\nana paid 5 for cake, for ANA, Ben and Ben"
    trip = parse_trip(text)
    assert trip.people == ("Ana", "Ben")
    assert trip.expenses == (
        Expense(1, "Ana", 1000, "tea", ("Ana", "Ben")),
        Expense(2, "Ana", 500, "cake", ("Ana", "Ben")),
    )
    assert trip.problems == ()


def test_plain_list_preserves_written_order():
    text = "Ana paid 10 for tea, for Cleo, Ben, Ana, Ben"
    trip = parse_trip(text)
    assert trip.people == ("Ana", "Cleo", "Ben")
    assert trip.expenses[0].participants == ("Cleo", "Ben", "Ana")


def test_comma_handling():
    t1 = parse_trip("Ana paid 10 for bread, milk")
    assert t1.people == ()
    assert t1.expenses == ()
    assert t1.problems == (Problem(1, "Ana paid 10 for bread, milk", REASON_COMMA),)

    t2 = parse_trip("Ana paid 10 for bread, milk, for everyone")
    assert t2.problems == ()
    assert t2.expenses == (Expense(1, "Ana", 1000, "bread, milk", ("Ana",)),)


def test_last_comma_for_wins():
    text = "Ana paid 10 for gift, for mom, for Ana, Ben"
    trip = parse_trip(text)
    assert trip.problems == ()
    assert trip.expenses == (Expense(1, "Ana", 1000, "gift, for mom", ("Ana", "Ben")),)


def test_nobody_left():
    trip = parse_trip("Ana paid 10 for tea, for everyone but Ana")
    assert trip.people == ("Ana",)
    assert trip.expenses == ()
    assert trip.problems == (
        Problem(1, "Ana paid 10 for tea, for everyone but Ana", REASON_NOBODY),
    )


def test_everyone_except_adds_excluded_person_and_orders_by_trip_people():
    text = (
        "Ana paid 10 for tea, for everybody, except Ben\n"
        "Cleo paid 5 for cake, for all except Ana\n"
    )
    trip = parse_trip(text)
    assert trip.people == ("Ana", "Ben", "Cleo")
    assert trip.expenses[0].participants == ("Ana", "Cleo")
    assert trip.expenses[1].participants == ("Ben", "Cleo")


def test_line_endings_and_numbering_and_non_lf_whitespace():
    text = "\nAna paid 10 for tea\r\n\rBen paid 20 for food\r\n  bad line  "
    trip = parse_trip(text)
    assert trip.expenses == (
        Expense(2, "Ana", 1000, "tea", ("Ana", "Ben")),
        Expense(4, "Ben", 2000, "food", ("Ana", "Ben")),
    )
    assert trip.problems == (Problem(5, "bad line", REASON_SHAPE),)

    # \v, \f, \u2028 must NOT split lines
    t_non_lf = parse_trip("Ana paid 10 for a\u2028b")
    assert len(t_non_lf.expenses) == 1
    assert t_non_lf.expenses[0].line_no == 1
    assert t_non_lf.expenses[0].what == "a b"


def test_unicode_nfc_normalisation():
    nfd = unicodedata.normalize("NFD", "Jose\u0301 paid 10 for cafe\u0301")
    nfc_name = unicodedata.normalize("NFC", "Jose\u0301")
    nfc_what = unicodedata.normalize("NFC", "cafe\u0301")
    trip = parse_trip(nfd)
    assert trip.people == (nfc_name,)
    assert trip.expenses == (Expense(1, nfc_name, 1000, nfc_what, (nfc_name,)),)


def test_trailing_punctuation_stripped_for_parsing_not_problem_text():
    trip = parse_trip("  Ana paid 10 for tea.,; \t ")
    assert trip.problems == ()
    assert trip.expenses == (Expense(1, "Ana", 1000, "tea", ("Ana",)),)

    bad = parse_trip("  ...,;  ")
    assert bad.problems == (Problem(1, "...,;", REASON_SHAPE),)


def test_empty_what_is_shape_problem():
    trip = parse_trip("Ana paid 10 for , for Ben")
    assert trip.people == ()
    assert trip.expenses == ()
    assert trip.problems == (Problem(1, "Ana paid 10 for , for Ben", REASON_SHAPE),)


def test_names_and_separators():
    text = (
        "O'Brien paid 10 for a, for O’Brien, Anne-Marie, and Jean Luc & Andy\n"
        "Mary  Jane  Watson paid 5 for b, for Ben,and Cleo\n"
    )
    trip = parse_trip(text)
    assert trip.problems == ()
    assert trip.people == (
        "O'Brien",
        "O’Brien",
        "Anne-Marie",
        "Jean Luc",
        "Andy",
        "Mary Jane Watson",
        "Ben",
        "Cleo",
    )
    assert trip.expenses[0].payer == "O'Brien"
    assert trip.expenses[0].participants == ("O’Brien", "Anne-Marie", "Jean Luc", "Andy")
    assert trip.expenses[1].payer == "Mary Jane Watson"
    assert trip.expenses[1].participants == ("Ben", "Cleo")


def test_invalid_names_and_who_lists():
    bad_lines = [
        "1Ana paid 10 for tea",
        "-Ana paid 10 for tea",
        "A B C D paid 10 for tea",
        "Ana_B paid 10 for tea",
        "The Ana paid 10 for tea",
        "Everyone paid 10 for tea",
        "Ana paid 10 for tea, for Ben, , Cleo",
        "Ana paid 10 for tea, for Ben & and Cleo",
        "Ana paid 10 for tea, for , Ben",
        "Ana paid 10 for tea, for everybody, Ben",
        "Ana paid 10 for tea, for everyone but",
        "Ana paid 10 for tea, for Ben and",
    ]
    for line in bad_lines:
        trip = parse_trip(line)
        assert trip.people == (), line
        assert trip.expenses == (), line
        assert trip.problems == (Problem(1, line, REASON_NAME),), line


def test_failed_line_does_not_add_people():
    text = "Ghost paid 0 for tea\nAna paid 10 for cake"
    trip = parse_trip(text)
    assert trip.people == ("Ana",)
    assert trip.expenses == (Expense(2, "Ana", 1000, "cake", ("Ana",)),)
    assert trip.problems == (Problem(1, "Ghost paid 0 for tea", REASON_AMOUNT),)


def test_keywords_case_insensitive():
    text = "Ana PAID 10 FOR tea, FOR EVERYONE BUT Ben"
    trip = parse_trip(text)
    assert trip.people == ("Ana", "Ben")
    assert trip.expenses == (Expense(1, "Ana", 1000, "tea", ("Ana",)),)


def test_casefold_german_eszett():
    text = "Straße paid 10 for a\nSTRASSE paid 5 for b, for strasse"
    trip = parse_trip(text)
    assert trip.people == ("Straße",)
    assert trip.expenses == (
        Expense(1, "Straße", 1000, "a", ("Straße",)),
        Expense(2, "Straße", 500, "b", ("Straße",)),
    )


def test_large_input():
    lines = [f"Person{i} paid {i + 1} for item {i}" for i in range(500)]
    trip = parse_trip("\n".join(lines))
    assert len(trip.people) == 500
    assert len(trip.expenses) == 500
    assert trip.problems == ()
    assert trip.expenses[0].participants == trip.people
