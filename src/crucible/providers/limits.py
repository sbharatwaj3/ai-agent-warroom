"""What a CLI means when it gives up: out of turns for now, or not signed in.

Only ever fed error fields and the stderr of a failed run, never a model's work: a project about rate limits
must not look like a rate limit. File names in an error do not count either.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo


def _phrases(pattern: str) -> re.Pattern[str]:
    """Not as part of a file name: neither `test_rate_limited.py` nor `src/rate-limit-exceeded.ts`."""
    return re.compile(rf"(?<![\w./\\-])(?:{pattern})(?![\w/\\-]*\.\w)", re.I | re.X)


_LIMITED = _phrases(r"""
    rate[ _-]limit(?:ed\b | s?[ _](?:error|exceeded|reached|hit)\b)
  | (?:hit|reached|exceeded)[ ](?:your|the)[ ](?:[\w-]+[ ]){0,2}?(?:rate|usage)[ ]limit
  | (?:hit|reached|exceeded|exhausted)[ ]your[ ](?:[\w-]+[ ])?(?:limit|quota|capacity)\b
  | (?:usage|session|hourly|daily|weekly|\d+-hour)[ ]limit[ ](?:reached|exceeded|hit)
  | (?:insufficient[ _])?quota[ ](?:[\w-]+[ ])?(?:exceeded|exhausted|reached) | insufficient_quota
  | usage_limit_reached | resource_exhausted | overloaded_error | too[ ]many[ ]requests
  | (?:status|error|http|code)\W{0,3}(?:429|529)\b
""")
_SIGNED_OUT = _phrases(r"""
    not[ ](?:logged|signed)[ ]in
  | (?:please|must|need[ ]to)[ ](?:log|sign)[ -]?in
  | login[ ](?:required|expired)
  | invalid[ ](?:api[ ]key|credentials|authentication|bearer[ ]token)
  | authentication[ _](?:error|failed|required)
  | (?:session|token|credentials?)[ ](?:has[ ]|have[ ])?expired
  | (?:status|error|http|code)\W{0,3}401\b | 401[ ]unauthori[sz]ed
""")

_EPOCH = re.compile(r"(?:reached\||reset\w*\W{1,5})(\d{10})(?:\d{3})?\b", re.I)
_DATE = re.compile(
    r"(?:reset\w*|again|until)\b\D{0,10}(\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d)?(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?)", re.I)
_PIECE = r"(\d+(?:\.\d+)?)\s*(d|h|m|s)(?:ays?|ours?|rs?|in(?:ute)?s?|ec(?:ond)?s?)?(?![a-z])"
_SPAN = re.compile(rf"(?:again|reset\w*|retry\w*|available|wait)\b[^\d\n]{{0,30}}((?:{_PIECE}[\s,]*(?:and\s+)?)+)", re.I)
_RETRY_AFTER = re.compile(r"retry[-_ ]after\W{1,4}(\d+)\b", re.I)
_SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_DAYS = "mon tue wed thu fri sat sun".split()
_CLOCK = re.compile(
    rf"""(?:reset\w*|again|until)\b(?:\s+(?:at|on))?\s+
    (?:(?P<month>{"|".join(_MONTHS)})[a-z]*\.?\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<year>\d{{4}}))?,?\s+(?:at\s+)?
      |(?P<weekday>{"|".join(_DAYS)})[a-z]*,?\s+(?:at\s+)?)?
    (?P<hour>\d{{1,2}})(?::(?P<minute>\d\d))?(?::\d\d)?\s*(?P<half>[ap]\.?m\b)?
    (?:\.?\s*\((?P<zone>[\w/+-]+)\))?""",
    re.I | re.X,
)


def read_refusal(text: str, now: float) -> tuple[bool, bool, int | None]:
    """(out of turns, signed out, when the limit ends). `now` is in seconds, the end in milliseconds."""
    if _LIMITED.search(text):
        when = _reset_time(text, now)
        return True, False, None if when is None else round(when * 1000)
    return False, bool(_SIGNED_OUT.search(text)), None


def _reset_time(text: str, now: float) -> float | None:
    if m := _EPOCH.search(text):
        return float(m[1])
    if m := _DATE.search(text):
        return datetime.fromisoformat(m[1]).timestamp()
    if m := _SPAN.search(text):
        return now + sum(float(n) * _SECONDS[unit.lower()] for n, unit in re.findall(_PIECE, m[1], re.I))
    if m := _RETRY_AFTER.search(text):
        return now + int(m[1])
    m = _CLOCK.search(text)
    if m and (m["half"] or m["minute"]):
        try:
            return _next(m, datetime.fromtimestamp(now, _zone(m["zone"]))).timestamp()
        except ValueError:  # no such hour or day
            pass
    return None


def _next(m: re.Match[str], today: datetime) -> datetime:
    """The next time a clock and calendar show what the match says."""
    hour = int(m["hour"])
    if m["half"]:
        hour = hour % 12 + (12 if m["half"][0] in "pP" else 0)
    when = today.replace(hour=hour, minute=int(m["minute"] or 0), second=0, microsecond=0)
    earliest = today - timedelta(minutes=5)  # a limit that has just ended is not one that ends tomorrow
    if m["month"]:
        when = when.replace(year=int(m["year"] or today.year), month=_MONTHS.index(m["month"].lower()) + 1,
                            day=int(m["day"]))
        return when.replace(year=when.year + 1) if when < earliest and not m["year"] else when
    if m["weekday"]:
        when += timedelta(days=(_DAYS.index(m["weekday"].lower()) - when.weekday()) % 7)
        return when + timedelta(days=7) if when < earliest else when
    return when + timedelta(days=1) if when < earliest else when


def _zone(name: str | None) -> tzinfo | None:
    """None means this machine's own clock, which is also what the CLIs use when they name a zone."""
    if name and name.upper() in ("UTC", "GMT"):
        return UTC
    try:
        return ZoneInfo(name) if name else None
    except (KeyError, ValueError, OSError):  # Windows has no zone database of its own
        return None
