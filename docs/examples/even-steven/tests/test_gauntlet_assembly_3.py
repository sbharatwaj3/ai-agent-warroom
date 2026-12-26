import io
import os
import subprocess
import sys
from pathlib import Path


def test_example_text_holds_exactly_the_four_promised_lines():
    """src/even_steven/example.py holds one constant, EXAMPLE_TEXT, exactly these four lines, each ending in a newline:
    Ana paid 84.50 for dinner
    Ben paid 30 for petrol, for Ana, Ben
    Cleo paid 120 for the cabin, for everyone but Ben
    Dan paid 18.40 for breakfast

    Guards against any drift in the bundled example text or its trailing newlines.
    """
    from even_steven import example

    expected = (
        "Ana paid 84.50 for dinner\n"
        "Ben paid 30 for petrol, for Ana, Ben\n"
        "Cleo paid 120 for the cabin, for everyone but Ben\n"
        "Dan paid 18.40 for breakfast\n"
    )
    assert example.EXAMPLE_TEXT == expected


def test_example_run_matches_pipeline_and_framing_and_does_not_mutate_argv():
    """Arguments:
    - none: write `An example trip:`, the lines of EXAMPLE_TEXT indented by two spaces, an empty line, the picture, an empty line, and `Your own trip: uv run python src/main.py trip.txt`. Return 0.

    Guards exact example output framing against the live pipeline without mutating argv.
    """
    from even_steven.example import EXAMPLE_TEXT
    from even_steven.ledger import compute_totals, settle
    from even_steven.picture import render
    from even_steven.reader import parse_trip
    from main import main

    trip = parse_trip(EXAMPLE_TEXT)
    totals = compute_totals(trip)
    payments = settle(totals)
    picture = render(trip, totals, payments)

    indented = "".join(f"  {line}\n" for line in EXAMPLE_TEXT.splitlines())
    expected = (
        f"An example trip:\n{indented}\n"
        f"{picture}\n\n"
        "Your own trip: uv run python src/main.py trip.txt\n"
    )

    argv: list[str] = []
    out, err = io.StringIO(), io.StringIO()
    status = main(argv, out, err)
    assert status == 0
    assert argv == []
    assert out.getvalue() == expected
    assert err.getvalue() == ""


def test_subprocess_runs_from_another_working_directory_with_ascii_stdio(tmp_path):
    """When out or err has a `reconfigure` method, call it with encoding="utf-8", errors="replace" so the bars do not crash on Windows; ignore failure of that call.

    Guards running src/main.py from a different directory under ASCII stdio with a non-ASCII path containing spaces.
    """
    script = Path(__file__).resolve().parent.parent / "src" / "main.py"
    trip_file = tmp_path / "café trip.txt"
    trip_file.write_text(
        "Zoë paid 10 for coffee, for Zoë, Åsa\n",
        encoding="utf-8-sig",
    )
    env = dict(os.environ, PYTHONIOENCODING="ascii")
    result = subprocess.run(
        [sys.executable, str(script), str(trip_file)],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0
    assert result.stderr == b""
    output = result.stdout.decode("utf-8")
    assert "\u2588" in output and "\u2591" in output
    assert "Åsa pays 5.00 to Zoë." in output


def test_missing_file_with_non_ascii_path_reports_one_sentence_on_ascii_stderr(tmp_path):
    """If it cannot be opened (OSError) or is not UTF-8 text (UnicodeDecodeError), write one plain sentence naming the path to err, no traceback, and return 1.

    Guards that stderr is reconfigured to UTF-8 before naming an unreadable non-ASCII path.
    """
    from main import main

    missing = tmp_path / "no such café.txt"
    out_buf, err_buf = io.BytesIO(), io.BytesIO()
    with (
        io.TextIOWrapper(out_buf, encoding="ascii", errors="strict") as out,
        io.TextIOWrapper(err_buf, encoding="ascii", errors="strict") as err,
    ):
        status = main([str(missing)], out, err)
        out.flush()
        err.flush()
        assert status == 1
        assert out_buf.getvalue() == b""
        message = err_buf.getvalue().decode("utf-8")
        assert str(missing) in message
        assert "Traceback" not in message
        assert len(message.splitlines()) == 1
        assert err.errors == "replace"


def test_file_with_only_ununderstood_lines_returns_zero_and_shows_only_picture(tmp_path):
    """one path: read it as utf-8-sig and show only the picture. Return 0 even when some lines were not understood.

    Guards that a file containing zero valid expenses and multiple bad lines still succeeds and matches the pipeline output.
    """
    from even_steven.ledger import compute_totals, settle
    from even_steven.picture import render
    from even_steven.reader import parse_trip
    from main import main

    text = "Ben gave Ana 5\r\nJust a note\r\n"
    trip_file = tmp_path / "notes.txt"
    trip_file.write_bytes(text.encode("utf-8-sig"))

    trip = parse_trip(text)
    totals = compute_totals(trip)
    expected = render(trip, totals, settle(totals)) + "\n"

    out, err = io.StringIO(), io.StringIO()
    status = main([str(trip_file)], out, err)
    assert status == 0
    assert out.getvalue() == expected
    assert err.getvalue() == ""


def test_defaults_are_looked_up_at_call_time_and_help_and_extra_args_obey_exit_codes(monkeypatch):
    """src/main.py defines `def main(argv: list[str] | None = None, out=None, err=None) -> int` (defaults sys.argv[1:], sys.stdout, sys.stderr, looked up when called)

    Guards dynamic lookup of sys.argv, sys.stdout, and sys.stderr for help flags and multiple arguments.
    """
    from main import main

    for flag in ("-h", "--help"):
        out, err = io.StringIO(), io.StringIO()
        monkeypatch.setattr(sys, "argv", ["main.py", flag])
        monkeypatch.setattr(sys, "stdout", out)
        monkeypatch.setattr(sys, "stderr", err)
        assert main() == 0
        assert err.getvalue() == ""
        usage = out.getvalue()
        assert "NAME paid AMOUNT for WHAT" in usage
        assert "NAME paid AMOUNT for WHAT, for NAME, NAME" in usage
        assert "NAME paid AMOUNT for WHAT, for everyone but NAME" in usage

    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "argv", ["main.py", "one.txt", "two.txt"])
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    assert main() == 2
    assert out.getvalue() == ""
    assert len(err.getvalue().splitlines()) == 1


def test_readme_documents_all_promised_rules():
    """README.md, short: what it does, how to run it with and without a file, and how to write lines. State these rules: the comma before 'for' and the names matters (without it everyone shares); 'everyone' means everybody named anywhere in the file; upper and lower case in names do not matter; leftover cents go one each to the first people sharing that expense; amounts are written 84.50 or 84,50 without a currency sign or thousands separator; the number of payments is the true minimum as long as at most 16 people with uneven balances remain after exactly opposite balances are paired, beyond that the list is correct but may not be the shortest.

    Guards that README.md retains every promised usage instruction and rule.
    """
    readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
    assert "uv run python src/main.py" in readme
    assert "uv run python src/main.py trip.txt" in readme
    assert "comma before" in readme.lower()
    assert "everyone` means everybody named anywhere in the file" in readme
    assert "upper and lower case in names do not matter" in readme.lower()
    assert "leftover cents go one each to the first people" in readme.lower()
    assert "84.50" in readme and "84,50" in readme
    assert "currency sign" in readme.lower() and "thousands separator" in readme.lower()
    assert "16" in readme and "opposite balances" in readme.lower()
