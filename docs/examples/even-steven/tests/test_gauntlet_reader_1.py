"""Guards for the hardest promises of the expense reader."""


def test_people_from_a_line_with_nobody_left_still_share_other_lines():
    """'If nobody is left, the line becomes a Problem with REASON_NOBODY instead of an Expense; the people it named stay in Trip.people.'

    People named only on such a line must still count as everyone elsewhere.
    """
    from even_steven.model import Expense, Problem
    from even_steven.reader import REASON_NOBODY, parse_trip

    bad = "Ben paid 5 for cake, for all, except ana & BEN"
    trip = parse_trip("Ana paid 10 for tea, for everyone\n" + bad)
    assert trip.people == ("Ana", "Ben")
    assert trip.expenses == (Expense(1, "Ana", 1000, "tea", ("Ana", "Ben")),)
    assert trip.problems == (Problem(2, bad, REASON_NOBODY),)


def test_problems_found_late_are_still_in_line_order():
    """'problems and expenses are each sorted by line_no.'

    A nobody-left line is only found at the end, but must come before a later bad line.
    """
    from even_steven.reader import REASON_NOBODY, REASON_SHAPE, parse_trip

    trip = parse_trip("Ana paid 1 for tea, for all but Ana\n\nnonsense")
    assert [(p.line_no, p.reason) for p in trip.problems] == [
        (1, REASON_NOBODY),
        (3, REASON_SHAPE),
    ]


def test_the_first_failing_check_decides_the_reason():
    """'Then check in this order; the first failure decides the reason'

    Lines with several faults must report the earliest one.
    """
    from even_steven.reader import (
        REASON_AMOUNT,
        REASON_COMMA,
        REASON_NAME,
        REASON_SHAPE,
        parse_trip,
    )

    cases = {
        "1x paid 0 for a, b": REASON_AMOUNT,
        "1x paid 5 for a, b": REASON_NAME,
        "Ana paid 5 for a, b": REASON_COMMA,
        "Ana paid 5 for , for 1x": REASON_SHAPE,
        "Ana paid 5 for a, for 1x": REASON_NAME,
    }
    for line, reason in cases.items():
        assert [p.reason for p in parse_trip(line).problems] == [reason], line


def test_an_empty_piece_next_to_any_separator_is_refused():
    """'An empty piece or an invalid name makes the line REASON_NAME.'

    Doubled separators must not be skipped in silence.
    """
    from even_steven.reader import REASON_NAME, parse_trip

    for who in ("Ben and and Cleo", "Ben and, Cleo", "Ben, and & Cleo",
                "Ben &", "and Ben", "everyone but and Ben", "Ben,,Cleo"):
        trip = parse_trip("Ana paid 5 for tea, for " + who)
        assert [p.reason for p in trip.problems] == [REASON_NAME], who
        assert trip.people == (), who


def test_and_inside_a_name_does_not_split_it():
    """"A name list is separated by a comma, by the word 'and', by a comma followed by 'and', or by '&'."

    Only the whole word separates, so Andy, Sandra and Roland stay whole.
    """
    from even_steven.reader import parse_trip

    trip = parse_trip("Ana paid 5 for tea, for Andy,Sandra AND Roland&Ben,and Andrea")
    assert trip.problems == ()
    assert trip.expenses[0].participants == ("Andy", "Sandra", "Roland", "Ben", "Andrea")


def test_unusual_text_never_raises():
    """'parse_trip never raises for any str.'

    Lone surrogates, nulls and foreign digits must give a result, not an error.
    """
    from even_steven.reader import parse_trip

    for ch in ("\ud800", "\x00", "\u00b2", "\u0663", "\ufeff", "\u00df", "\u0130", "\u0301"):
        for line in (ch, ch + " paid 5 for tea", "Ana paid " + ch + " for tea",
                     "Ana paid 5 for tea, for " + ch):
            trip = parse_trip(line)
            assert len(trip.expenses) + len(trip.problems) == 1, ascii(line)
