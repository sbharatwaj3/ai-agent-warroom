"""Parse a plain text file of trip expenses into a Trip."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from even_steven.model import Expense, Problem, Trip

REASON_SHAPE = "expected: NAME paid AMOUNT for WHAT"
REASON_AMOUNT = "the amount must look like 84.50 and be more than zero"
REASON_NAME = "a name could not be read"
REASON_COMMA = "after a comma, say who shares it, like: for Ana, Ben"
REASON_NOBODY = "nobody is left to share it"

_TRAILING_CHARS = " \t.,;"

_SHAPE_RE = re.compile(r"^(.+?)\s+paid\s+(\S+)\s+for\s+(.+)$", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"[0-9]{1,9}(?:[.,][0-9]{1,2})?", re.ASCII)
_FOR_SPLIT_RE = re.compile(r",\s*for\s+", re.IGNORECASE)
_EXCEPT_RE = re.compile(
    r"^(?:everyone|everybody|all)(?:\s*,\s*|\s+)(?:but|except)\s+(.+)$",
    re.IGNORECASE,
)
_NAME_SEP_RE = re.compile(
    r"\s*,\s*and(?=\s|$)"
    r"|\s*,\s*"
    r"|\s*&\s*"
    r"|(?<=\s)and(?=\s|$)"
    r"|^and(?=\s|$)",
    re.IGNORECASE,
)

_EVERYONE_WORDS = frozenset({"everyone", "everybody", "all"})
_FORBIDDEN_WORDS = frozenset({
    "everyone",
    "everybody",
    "all",
    "but",
    "except",
    "and",
    "for",
    "paid",
    "the",
    "not",
})


@dataclass(frozen=True)
class _ParsedLine:
    line_no: int
    raw_text: str
    payer: str
    amount_cents: int
    what: str
    mode: str  # "all", "except", or "only"
    who_names: tuple[str, ...]


def _parse_amount_cents(raw: str) -> int | None:
    if not _AMOUNT_RE.fullmatch(raw):
        return None
    normalised = raw.replace(",", ".")
    if "." in normalised:
        whole_str, frac_str = normalised.split(".")
        if len(frac_str) == 1:
            cents = int(whole_str) * 100 + int(frac_str) * 10
        else:
            cents = int(whole_str) * 100 + int(frac_str)
    else:
        cents = int(normalised) * 100
    return cents if cents > 0 else None


def _is_valid_word(word: str) -> bool:
    if not word or not word[0].isalpha():
        return False
    if word.casefold() in _FORBIDDEN_WORDS:
        return False
    for ch in word[1:]:
        if not (ch.isalpha() or ch.isdigit() or ch in ("'", "’", "-")):
            return False
    return True


def _parse_name(raw: str) -> str | None:
    words = raw.split()
    if not (1 <= len(words) <= 3):
        return None
    if not all(_is_valid_word(word) for word in words):
        return None
    return " ".join(words)


def _parse_name_list(raw: str) -> tuple[str, ...] | None:
    parts = _NAME_SEP_RE.split(raw)
    names: list[str] = []
    for part in parts:
        cleaned = part.strip()
        if not cleaned:
            return None
        name = _parse_name(cleaned)
        if name is None:
            return None
        names.append(name)
    return tuple(names) if names else None


def _parse_who(raw: str) -> tuple[str, tuple[str, ...]] | None:
    who = raw.strip()
    if who.casefold() in _EVERYONE_WORDS:
        return ("all", ())
    except_match = _EXCEPT_RE.match(who)
    if except_match:
        names = _parse_name_list(except_match.group(1))
        if names is None:
            return None
        return ("except", names)
    names = _parse_name_list(who)
    if names is None:
        return None
    return ("only", names)


def _parse_line(line_no: int, raw_line: str) -> _ParsedLine | Problem:
    stripped = raw_line.strip()
    cleaned = stripped.rstrip(_TRAILING_CHARS)

    shape_match = _SHAPE_RE.match(cleaned)
    if not shape_match:
        return Problem(line_no, stripped, REASON_SHAPE)

    payer_raw, amount_raw, rest = shape_match.groups()

    amount_cents = _parse_amount_cents(amount_raw)
    if amount_cents is None:
        return Problem(line_no, stripped, REASON_AMOUNT)

    payer = _parse_name(payer_raw)
    if payer is None:
        return Problem(line_no, stripped, REASON_NAME)

    for_matches = list(_FOR_SPLIT_RE.finditer(rest))
    if for_matches:
        last_match = for_matches[-1]
        what_raw = rest[:last_match.start()]
        who_raw: str | None = rest[last_match.end():]
    elif "," in rest:
        return Problem(line_no, stripped, REASON_COMMA)
    else:
        what_raw = rest
        who_raw = None

    what = " ".join(what_raw.split())
    if not what:
        return Problem(line_no, stripped, REASON_SHAPE)

    if who_raw is None:
        mode = "all"
        who_names: tuple[str, ...] = ()
    else:
        parsed_who = _parse_who(who_raw)
        if parsed_who is None:
            return Problem(line_no, stripped, REASON_NAME)
        mode, who_names = parsed_who

    return _ParsedLine(
        line_no=line_no,
        raw_text=stripped,
        payer=payer,
        amount_cents=amount_cents,
        what=what,
        mode=mode,
        who_names=who_names,
    )


def parse_trip(text: str) -> Trip:
    """Parse expense lines into a Trip without raising for any str."""
    normalised = unicodedata.normalize("NFC", text)
    normalised = normalised.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalised.split("\n")

    parsed_lines: list[_ParsedLine] = []
    problems: list[Problem] = []

    for line_no, raw_line in enumerate(lines, start=1):
        if not raw_line.strip():
            continue
        result = _parse_line(line_no, raw_line)
        if isinstance(result, Problem):
            problems.append(result)
        else:
            parsed_lines.append(result)

    canonical: dict[str, str] = {}
    people: list[str] = []

    def remember(name: str) -> str:
        key = name.casefold()
        if key not in canonical:
            canonical[key] = name
            people.append(name)
        return canonical[key]

    for item in parsed_lines:
        remember(item.payer)
        for name in item.who_names:
            remember(name)

    expenses: list[Expense] = []
    for item in parsed_lines:
        payer = canonical[item.payer.casefold()]
        if item.mode == "all":
            participants = tuple(people)
        elif item.mode == "except":
            excluded = {name.casefold() for name in item.who_names}
            participants = tuple(p for p in people if p.casefold() not in excluded)
        else:
            seen: set[str] = set()
            chosen: list[str] = []
            for name in item.who_names:
                key = name.casefold()
                if key not in seen:
                    seen.add(key)
                    chosen.append(canonical[key])
            participants = tuple(chosen)

        if not participants:
            problems.append(Problem(item.line_no, item.raw_text, REASON_NOBODY))
        else:
            expenses.append(
                Expense(
                    line_no=item.line_no,
                    payer=payer,
                    amount_cents=item.amount_cents,
                    what=item.what,
                    participants=participants,
                )
            )

    expenses.sort(key=lambda e: e.line_no)
    problems.sort(key=lambda p: p.line_no)
    return Trip(tuple(people), tuple(expenses), tuple(problems))
