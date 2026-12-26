import codecs
import io
import sys
from tempfile import NamedTemporaryFile


def run_file(main, data):
    out, err = io.StringIO(), io.StringIO()
    with NamedTemporaryFile(suffix=" café trip.txt", delete_on_close=False) as file:
        file.write(data)
        file.close()
        status = main([file.name], out, err)
        return status, file.name, out.getvalue(), err.getvalue()


def test_a_truncated_utf8_byte_order_mark_is_rejected():
    """If it cannot be opened (OSError) or is not UTF-8 text (UnicodeDecodeError), write one plain sentence naming the path to err, no traceback, and return 1.

    A file ending two bytes into the three-byte mark is mistaken for an empty trip.
    """
    from main import main

    status, path, out, err = run_file(main, codecs.BOM_UTF8[:2])
    assert status == 1
    assert out == ""
    assert path in err
    assert len(err.splitlines()) == 1
    assert "Traceback" not in err


def test_a_complete_utf8_mark_alone_shows_the_empty_trip():
    """one path: read it as utf-8-sig and show only the picture.

    Treating the complete mark as trip text would add a spurious problem line.
    """
    from main import main
    from even_steven.reader import parse_trip
    from even_steven.picture import render

    status, _, out, err = run_file(main, codecs.BOM_UTF8)
    assert status == 0
    assert out == render(parse_trip(""), (), ()) + "\n"
    assert err == ""


def test_a_truncated_character_after_an_expense_prevents_partial_results():
    """If it cannot be opened (OSError) or is not UTF-8 text (UnicodeDecodeError), write one plain sentence naming the path to err, no traceback, and return 1.

    Showing only the first expense would hide the damaged end of the file.
    """
    from main import main

    data = codecs.BOM_UTF8 + b"Ana paid 5 for tea\r\nZo\xc3"
    status, path, out, err = run_file(main, data)
    assert status == 1
    assert out == ""
    assert path in err
    assert len(err.splitlines()) == 1
    assert "Traceback" not in err


def test_each_call_configures_both_current_streams_even_if_the_first_refuses(monkeypatch):
    """When out or err has a `reconfigure` method, call it with encoding="utf-8", errors="replace" so the bars do not crash on Windows; ignore failure of that call.

    A failed attempt on standard output could leave standard error unconfigured.
    """
    from main import main

    class Stream(io.StringIO):
        def reconfigure(self, **options):
            calls.append((self, options))
            raise io.UnsupportedOperation("fixed encoding")

    for args, expected in [(["a", "b"], 2), (["-h"], 0)]:
        calls = []
        out, err = Stream(), Stream()
        with monkeypatch.context() as patch:
            patch.setattr(sys, "argv", ["main.py", *args])
            patch.setattr(sys, "stdout", out)
            patch.setattr(sys, "stderr", err)
            status = main()
        assert status == expected
        for stream in (out, err):
            assert (stream, {"encoding": "utf-8", "errors": "replace"}) in calls
        assert bool(out.getvalue()) == (expected == 0)
        assert bool(err.getvalue()) == (expected == 2)
