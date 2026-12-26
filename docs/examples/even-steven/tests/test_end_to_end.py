"""Start the real program the way a person does and check what they would see."""
import io
import subprocess
import sys
from pathlib import Path

import pytest

from even_steven.example import EXAMPLE_TEXT
from main import main

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "src" / "main.py"


def run(*args):
    return subprocess.run(
        [sys.executable, str(MAIN), *map(str, args)],
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )


def test_first_run_shows_the_example():
    result = run()
    assert result.returncode == 0
    assert result.stderr == ""
    lines = result.stdout.splitlines()
    assert lines[:6] == [
        "An example trip:",
        *("  " + line for line in EXAMPLE_TEXT.splitlines()),
        "",
    ]
    assert "252.90 in total" in lines[6]
    bars = [(line.split()[0], line.split()[-1]) for line in lines if "█" in line or "░" in line][1:]
    assert bars == [
        ("Ana", "84.50"), ("owed", "80.73"),
        ("Ben", "30.00"), ("owed", "40.73"),
        ("Cleo", "120.00"), ("owed", "65.72"),
        ("Dan", "18.40"), ("owed", "65.72"),
    ]
    assert [line for line in lines if " pays " in line] == [
        "  Ben pays 3.77 to Ana.",
        "  Ben pays 6.96 to Cleo.",
        "  Dan pays 47.32 to Cleo.",
    ]
    assert lines[-2:] == ["", "Your own trip: uv run python src/main.py trip.txt"]


def test_readme_shows_the_real_first_run():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    shown = readme.split("```text\n")[1].split("```")[0]
    assert shown.splitlines() == run().stdout.splitlines()


def test_own_file_with_a_line_that_is_not_understood(tmp_path):
    lines = EXAMPLE_TEXT.splitlines()[:3]
    lines.insert(2, "Ben gave Ana 5")
    path = tmp_path / "trip.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = run(path)
    assert result.returncode == 0
    assert result.stdout.startswith("Even Steven: 3 expenses")
    assert "  Ana pays 18.67 to Cleo.\n" in result.stdout
    assert "  Ben pays 13.17 to Cleo.\n" in result.stdout
    assert "Line 3:" in result.stdout
    assert result.stderr == ""


def test_missing_file(tmp_path):
    path = tmp_path / "missing.txt"
    result = run(path)
    assert result.returncode == 1
    assert str(path) in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    return main(list(args), out, err), out.getvalue(), err.getvalue()


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help(flag):
    code, out, err = call(flag)
    assert (code, err) == (0, "")
    assert out.count("uv run python src/main.py") == 3
    lines = [line.strip() for line in out.splitlines()]
    assert "NAME paid AMOUNT for WHAT" in lines
    assert "NAME paid AMOUNT for WHAT, for NAME, NAME" in lines
    assert "NAME paid AMOUNT for WHAT, for everyone but NAME" in lines


def test_too_many_arguments():
    code, out, err = call("--help", "b.txt")
    assert (code, out, err.count("\n")) == (2, "", 1)


def test_file_that_is_not_utf8(tmp_path):
    path = tmp_path / "old.txt"
    path.write_bytes(b"Zo\xeb paid 5 for tea\n")
    code, out, err = call(str(path))
    assert (code, out, err.count("\n")) == (1, "", 1)
    assert str(path) in err


@pytest.mark.parametrize("data", [
    b"\xef",
    b"\xef\xbb",
    b"\xef\xbbAna paid 5 for tea\n",
    b"\xef\xbb\xbf\xef",
    b"\xef\xbb\xbf\xef\xbb",
    b"Ana paid 5 for tea\n\xef\xbb",
    b"\xc3",
    b"\xff\xfe",
])
def test_incomplete_mark_or_character_is_not_utf8(tmp_path, data):
    path = tmp_path / "cut.txt"
    path.write_bytes(data)
    code, out, err = call(str(path))
    assert (code, out, err.count("\n")) == (1, "", 1)
    assert str(path) in err


@pytest.mark.parametrize("mark", [b"", b"\xef\xbb\xbf"])
@pytest.mark.parametrize("end", [b"\n", b"\r\n", b"\r"])
def test_line_endings_give_the_same_picture(tmp_path, mark, end):
    path = tmp_path / "trip.txt"
    path.write_bytes(mark + end.join([b"Ana paid 5 for tea", b"", b"Ben gave 3", b""]))
    code, out, err = call(str(path))
    assert (code, err) == (0, "")
    assert "5.00 in total" in out
    assert out.count("Line ") == 1
    assert "Line 3:" in out


def test_folder_and_impossible_path(tmp_path):
    for path in (str(tmp_path), "", "a\0b", "a\nb\x1b[2J"):
        code, out, err = call(path)
        assert (code, out, err.count("\n")) == (1, "", 1)
        assert "\0" not in err and "\x1b" not in err


def test_different_paths_are_never_shown_alike(tmp_path):
    names = [
        "a?b", "a\nb", "a\rb", "a\tb", "a\0b", "a\x1bb", "a\x7fb", "a\x85b",
        "a\u2028b", "a\u2029b", "a\udc80b", "a\udcffb",
        "a<U+2028>b", "a<U+003C>U+2028>b", "a<<U+2028>b", r"a\u2028b",
    ]
    shown = []
    for name in names:
        # The folder does not exist, so no name can be opened on any system.
        code, out, err = call(str(tmp_path / "missing") + "/" + name)
        assert (code, out, len(err.splitlines())) == (1, "", 1)
        assert str(tmp_path) in err
        # What a real terminal or pipe receives, with its replacement of
        # characters that cannot be encoded.
        shown.append(err.split('": ')[0].encode("utf-8", "replace"))
    assert len(set(shown)) == len(names)
    assert b"a<U+2028>b" in shown[names.index("a\u2028b")]


def test_unreadable_files_with_separators_in_the_name(tmp_path):
    messages = set()
    for separator in ("\u2028", "\u2029", "\x85"):
        path = tmp_path / f"my{separator}trip.txt"
        path.write_bytes(b"\xff")
        code, out, err = call(str(path))
        assert (code, out, len(err.splitlines())) == (1, "", 1)
        assert f"my<U+{ord(separator):04X}>trip.txt" in err
        messages.add(err)
    assert len(messages) == 3


def test_byte_order_mark_and_empty_file(tmp_path):
    path = tmp_path / "trip.txt"
    path.write_text("Zoë paid 5 for tea, for Zoë, Åsa\n", encoding="utf-8-sig")
    code, out, _ = call(str(path))
    assert code == 0
    assert "Åsa pays 2.50 to Zoë." in out
    assert "Not understood" not in out
    path.write_bytes(b"")
    assert call(str(path)) == (0, "Even Steven: no expenses found\n", "")


def test_failing_reconfigure_is_ignored():
    class Stubborn(io.StringIO):
        def reconfigure(self, **options):
            assert options == {"encoding": "utf-8", "errors": "replace"}
            raise io.UnsupportedOperation("no")

    out = Stubborn()
    assert main([], out, Stubborn()) == 0
    assert "252.90" in out.getvalue()
