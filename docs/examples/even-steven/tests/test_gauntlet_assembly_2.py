import io
from contextlib import ExitStack
from pathlib import Path
from tempfile import NamedTemporaryFile


def test_errors_identify_which_of_two_invalid_files_was_read():
    """If it cannot be opened (OSError) or is not UTF-8 text (UnicodeDecodeError), write one plain sentence naming the path to err, no traceback, and return 1.

    Two distinct filenames containing different Unicode separators are both reported as the same name.
    """
    from main import main

    messages = []
    with NamedTemporaryFile() as base, ExitStack() as cleanup:
        for separator in ("\u2028", "\u2029"):
            path = Path(base.name + separator + "trip.txt")
            with path.open("xb") as file:
                cleanup.callback(path.unlink)
                file.write(b"\xff")
            out, err = io.StringIO(), io.StringIO()
            assert main([str(path)], out, err) == 1
            messages.append(err.getvalue())

    assert messages[0] != messages[1]


def test_only_the_first_byte_order_mark_is_removed():
    """one path: read it as utf-8-sig and show only the picture.

    Removing a second mark would change the first expense seen by the reader.
    """
    from main import main
    from even_steven.reader import parse_trip
    from even_steven.ledger import compute_totals, settle
    from even_steven.picture import render

    text = "\ufeffAna paid 2 for tea\rBen paid 3 for cake"
    trip = parse_trip(text)
    totals = compute_totals(trip)
    out, err = io.StringIO(), io.StringIO()
    with NamedTemporaryFile(delete_on_close=False) as file:
        file.write(text.encode("utf-8-sig"))
        file.close()
        assert main([file.name], out, err) == 0
    assert out.getvalue() == render(trip, totals, settle(totals)) + "\n"
    assert err.getvalue() == ""


def test_ascii_output_is_switched_to_utf8_before_the_first_bar():
    """When out or err has a `reconfigure` method, call it with encoding="utf-8", errors="replace" so the bars do not crash on Windows; ignore failure of that call.

    Writing the example before changing the encoding would fail on the first bar.
    """
    from main import main

    buffer = io.BytesIO()
    with io.TextIOWrapper(buffer, encoding="ascii", errors="strict") as out:
        assert main([], out, io.StringIO()) == 0
        out.flush()
        picture = buffer.getvalue().decode("utf-8")
        assert "\u2588" in picture and "\u2591" in picture
        assert out.errors == "replace"
