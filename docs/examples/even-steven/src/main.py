"""Command line entry point: read a trip, show who paid what and who owes whom."""
from __future__ import annotations

import sys
import unicodedata

from even_steven.example import EXAMPLE_TEXT
from even_steven.ledger import compute_totals, settle
from even_steven.picture import render
from even_steven.reader import parse_trip

COMMAND = "uv run python src/main.py"

USAGE = f"""\
Even Steven shows who paid what on a trip and the payments that settle it.

  {COMMAND}            show an example trip
  {COMMAND} trip.txt   show the trip in a text file
  {COMMAND} --help     show this text (also -h)

Write one expense per line, in one of these forms:

  NAME paid AMOUNT for WHAT
  NAME paid AMOUNT for WHAT, for NAME, NAME
  NAME paid AMOUNT for WHAT, for everyone but NAME
"""


def _prepare(stream) -> None:
    """Switch a real terminal or pipe to UTF-8 so the bars can be written."""
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass  # Showing the result matters more than the encoding.


def _picture(text: str) -> str:
    trip = parse_trip(text)
    totals = compute_totals(trip)
    payments = settle(totals)
    return render(trip, totals, payments) + "\n"


def _example() -> str:
    lines = "".join(f"  {line}\n" for line in EXAMPLE_TEXT.splitlines())
    return (
        f"An example trip:\n{lines}\n"
        f"{_picture(EXAMPLE_TEXT)}\n"
        f"Your own trip: {COMMAND} trip.txt\n"
    )


def _shown(path: str) -> str:
    """Keep the path on one line and free of terminal control codes.

    Such characters appear as their code, like <U+2028>. Text in the path that
    already looks like a code gets its "<" coded, so two different paths are
    never shown alike.
    """
    return "".join(
        f"<U+{ord(c):04X}>" if unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") else c
        for c in path.replace("<U+", "<U+003C>U+")
    )


def main(argv: list[str] | None = None, out=None, err=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    _prepare(out)
    _prepare(err)

    if len(argv) > 1:
        err.write(f"Usage: {COMMAND} [trip.txt | --help]\n")
        return 2
    if not argv:
        out.write(_example())
        return 0
    path = argv[0]
    if path in ("-h", "--help"):
        out.write(USAGE)
        return 0

    try:
        with open(path, "rb") as file:
            data = file.read()
        # Decode in one go: a text-mode file silently drops an incomplete
        # byte order mark when nothing follows it.
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        err.write(f'The file "{_shown(path)}" is not UTF-8 text.\n')
        return 1
    except OSError as error:
        reason = error.strerror or "it cannot be read"
        err.write(f'Could not open "{_shown(path)}": {reason}.\n')
        return 1
    except ValueError:  # open() refuses a path that contains a null character
        err.write(f'Could not open "{_shown(path)}": this is not a valid path.\n')
        return 1

    out.write(_picture(text))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
