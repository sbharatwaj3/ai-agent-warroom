"""What the mock builds: Porch Light, the lamp from `mock_content.py`, as a small program that really runs.

Everything here is written into a real repository and tested by real test runs. Two things are arranged:

- `glow` is wrong at first, in a way its own tests miss and the rival's test catches. The fix repairs it.
- `overlap` exists three times, once per family: Claude's is wrong in a corner, Gemini's is right and slow,
  GPT's is right and fast. A duel shows it; without one the attack on this part is a fair test of whoever built it.

`feat` works on somebody else's repository, so it adds something that fits anywhere: a small `quiet_hours` package.
"""

from __future__ import annotations

from collections.abc import Iterator

from crucible.contracts import ASSEMBLY, FOUNDATION, AgentId, PartDraft, PlanDraft

C, G, P = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
Files = dict[str, str]  # path -> content
FEAT = "feat-"  # in the tables below: the foundation and the assembly of the other project
FEAT_FOUNDATION, FEAT_ASSEMBLY = FEAT + FOUNDATION, FEAT + ASSEMBLY


# ---- the foundation ----

_SHARED = '''"""What every part agrees on.

Times are seconds since 1970 and are always handed in: nothing here looks at a clock by itself.
"""

from __future__ import annotations

from dataclasses import dataclass

GLOW_SECONDS = 10 * 60  # how long "I have time" stays true
DAY = 24 * 60  # minutes

# From and to, in minutes after midnight. "To" may lie past DAY: (1320, 1500) is 22:00 to 01:00.
Hours = tuple[int, int]


@dataclass(frozen=True)
class Note:
    """What one home tells the other. Only `lit` travels; its carrier knows when."""

    lit: bool
    sent_at: float

    def to_wire(self) -> bytes:
        return b"1" if self.lit else b"0"

    @classmethod
    def from_wire(cls, data: bytes, sent_at: float) -> Note:
        """Anything that is not a clear yes stays dark."""
        return cls(data == b"1", sent_at)


@dataclass(frozen=True)
class Person:
    name: str
    utc_offset: int  # minutes ahead of UTC: 330 in Mumbai, -300 in New York in winter
    free: tuple[Hours, ...]  # on this person's own clock
'''

_FOUNDATION: Files = {
    "tests/test_shared.py": '''from porch_light.shared import Note


def test_only_one_byte_ever_travels():
    assert Note(True, sent_at=5.0).to_wire() == b"1"
    assert Note(False, sent_at=5.0).to_wire() == b"0"


def test_a_note_survives_the_journey():
    note = Note(True, sent_at=5.0)
    assert Note.from_wire(note.to_wire(), sent_at=5.0) == note


def test_a_damaged_note_stays_dark():
    assert not Note.from_wire(b"hello", sent_at=5.0).lit
''',
    "porch_light/__init__.py": '"""Porch Light: a light that says a far-away friend has ten minutes to talk."""\n',
    "porch_light/shared.py": _SHARED,
}


# ---- switch ----

_SWITCH: Files = {
    "tests/test_switch.py": '''from porch_light.shared import GLOW_SECONDS
from porch_light.switch import Switch


def test_one_tap_says_there_is_time():
    switch = Switch()
    note = switch.tap(100)
    assert note.lit and note.sent_at == 100
    assert switch.is_on(101)


def test_a_second_tap_takes_it_back():
    switch = Switch()
    switch.tap(100)
    assert not switch.tap(130).lit
    assert not switch.is_on(131)


def test_it_turns_itself_off_after_ten_minutes():
    switch = Switch()
    switch.tap(100)
    assert switch.is_on(100 + GLOW_SECONDS - 1)
    assert not switch.is_on(100 + GLOW_SECONDS)


def test_the_next_tap_after_that_starts_again():
    switch = Switch()
    switch.tap(100)
    assert switch.tap(100 + GLOW_SECONDS).lit
''',
    "porch_light/switch.py": '''"""The switch: one tap says "I have ten minutes"."""

from __future__ import annotations

from porch_light.shared import GLOW_SECONDS, Note


class Switch:
    """It belongs to the person who has time. Nothing is guessed: only a tap turns it on."""

    def __init__(self, on_since: float | None = None) -> None:
        self._on_since = on_since

    def tap(self, now: float) -> Note:
        """On if it was off, off if it was on. The note is for the other home."""
        lit = not self.is_on(now)
        self._on_since = now if lit else None
        return Note(lit, sent_at=now)

    def is_on(self, now: float) -> bool:
        return self.seconds_left(now) > 0

    def seconds_left(self, now: float) -> float:
        if self._on_since is None:
            return 0
        left = self._on_since + GLOW_SECONDS - now
        # More than ten minutes left can only mean that the clock was turned back.
        return left if 0 < left <= GLOW_SECONDS else 0
''',
}


# ---- glow: wrong at first ----

_LAMP = '''"""The light: glows at your place while a friend has time."""

from __future__ import annotations

import math

from porch_light.shared import GLOW_SECONDS, Note

LIT = r"""
    \\  |  /
     .---.
 -- /     \\ --
   /_______\\
       |
     __|__"""
DARK = r"""

     .---.
    /     \\
   /_______\\
       |
     __|__"""


class Lamp:
    """One lamp for one friend."""

    def __init__(self) -> None:
        self._out_at = 0.0
%s

    def seconds_left(self, now: float) -> float:
        return max(0.0, self._out_at - now)

    def is_lit(self, now: float) -> bool:
        return self.seconds_left(now) > 0

    def picture(self, now: float) -> str:
        """The lamp as text, with a word about how long it will glow."""
        if not self.is_lit(now):
            return DARK + "   dark"
        minutes = math.ceil(self.seconds_left(now) / 60)
        return LIT + f"   glowing, {minutes} min left"
'''
_LAMP_AT_FIRST = _LAMP % '''
    def receive(self, note: Note, now: float) -> None:
        """A note has arrived from the friend's switch."""
        self._out_at = now + GLOW_SECONDS if note.lit else 0.0'''
_LAMP_REPAIRED = _LAMP % '''        self._sent_at = 0.0

    def receive(self, note: Note, now: float) -> None:
        """A note has arrived, perhaps late: the ten minutes count from the tap, not from now."""
        sent_at = min(note.sent_at, now)  # the friend's clock may run ahead of ours
        if sent_at < self._sent_at:
            return  # an older note that was held up on the way
        self._sent_at = sent_at
        self._out_at = sent_at + GLOW_SECONDS if note.lit else 0.0'''

_GLOW_TESTS = '''from porch_light.glow import Lamp
from porch_light.shared import GLOW_SECONDS, Note


def test_it_starts_dark():
    assert not Lamp().is_lit(100)


def test_a_note_lights_it():
    lamp = Lamp()
    lamp.receive(Note(True, sent_at=100), now=101)
    assert lamp.is_lit(102)
    assert "10 min left" in lamp.picture(102)


def test_it_goes_dark_after_ten_minutes():
    lamp = Lamp()
    lamp.receive(Note(True, sent_at=100), now=101)
    assert not lamp.is_lit(101 + GLOW_SECONDS)
    assert "dark" in lamp.picture(101 + GLOW_SECONDS)


def test_the_friend_can_take_it_back():
    lamp = Lamp()
    lamp.receive(Note(True, sent_at=100), now=101)
    lamp.receive(Note(False, sent_at=160), now=161)
    assert not lamp.is_lit(162)
'''
_GLOW: Files = {"tests/test_glow.py": _GLOW_TESTS, "porch_light/glow.py": _LAMP_AT_FIRST}
_GLOW_REPAIRED: Files = {
    "porch_light/glow.py": _LAMP_REPAIRED,
    "tests/test_glow.py": _GLOW_TESTS + '''

def test_the_ten_minutes_count_from_the_tap():
    lamp = Lamp()
    lamp.receive(Note(True, sent_at=100), now=400)
    assert lamp.seconds_left(400) == GLOW_SECONDS - 300
''',
}


# ---- connect ----

_CONNECT: Files = {
    "tests/test_connect.py": '''import pytest

from porch_light.connect import answer, call_link
from porch_light.glow import Lamp
from porch_light.shared import Note


def lit_lamp():
    lamp = Lamp()
    lamp.receive(Note(True, sent_at=0), now=0)
    return lamp


def test_a_tap_on_a_glowing_light_starts_the_call():
    opened = []
    assert answer(lit_lamp(), "tel:+447700900123", 5, open_link=opened.append)
    assert opened == ["tel:+447700900123"]


def test_a_tap_on_a_dark_light_does_nothing():
    opened = []
    assert not answer(Lamp(), "tel:+447700900123", 5, open_link=opened.append)
    assert opened == []


def test_a_phone_number_becomes_a_link():
    assert call_link("+44 7700 900-123") == "tel:+447700900123"
    assert call_link("https://meet.example/maya") == "https://meet.example/maya"


def test_anything_else_is_refused_in_plain_words():
    with pytest.raises(ValueError, match="phone number"):
        call_link("file:///etc/hosts")
''',
    "porch_light/connect.py": '''"""The call: a tap on a glowing light, and the phone rings."""

from __future__ import annotations

import re
import webbrowser
from collections.abc import Callable

from porch_light.glow import Lamp


def call_link(text: str) -> str:
    """Turn a phone number into a link. Links to a video call are left as they are."""
    text = text.strip()
    if text.startswith(("tel:", "facetime:", "https://")):
        return text
    digits = re.sub(r"[\\s().-]", "", text)
    if not re.fullmatch(r"\\+?\\d{3,15}", digits):
        raise ValueError(f"{text!r} is neither a phone number nor an https:// link.")
    return "tel:" + digits


def answer(
    lamp: Lamp,
    contact: str,
    now: float,
    open_link: Callable[[str], object] = webbrowser.open,
) -> bool:
    """Start the call if the light glows. If it is dark nothing happens, and nobody is told."""
    link = call_link(contact)
    if not lamp.is_lit(now):
        return False
    open_link(link)
    return True
''',
}


# ---- overlap, three times ----

_OVERLAP_TESTS = '''from porch_light.overlap import overlap
from porch_light.shared import Person


def hours(start, end):
    return (start * 60, end * 60)


def test_two_evenings_on_the_same_clock():
    maya = Person("Maya", 0, (hours(18, 23),))
    sam = Person("Sam", 0, (hours(20, 24),))
    assert overlap(maya, sam) == [hours(20, 23)]


def test_the_answer_is_on_the_first_persons_clock():
    leeds = Person("Maya", 0, (hours(15, 18),))
    mumbai = Person("Asha", 330, (hours(21, 24),))
    assert overlap(leeds, mumbai) == [(15 * 60 + 30, 18 * 60)]
    assert overlap(mumbai, leeds) == [(21 * 60, 23 * 60 + 30)]


def test_a_late_evening_runs_past_midnight():
    night_owl = Person("Maya", 0, (hours(22, 25),))
    assert overlap(night_owl, night_owl) == [hours(22, 25)]


def test_sometimes_there_is_no_good_hour():
    early = Person("Maya", 0, (hours(6, 8),))
    late = Person("Sam", 0, (hours(20, 23),))
    assert overlap(early, late) == []
'''
_OVERLAP_CODE: dict[AgentId, str] = {
    # Wrong in a corner: half an hour is not fine enough for Nepal, or for somebody who is free at a quarter past.
    C: '''"""The overlap: when two friends in different cities are both usually free."""

from __future__ import annotations

from porch_light.shared import DAY, Hours, Person

SLOT = 30  # minutes; time zones come in half hours
SLOTS = DAY // SLOT


def _free_slots(person: Person, shift: int) -> set[int]:
    """The half hours in which somebody is free, moved to another clock."""
    return {
        (minute + shift) // SLOT % SLOTS
        for start, end in person.free
        for minute in range(start, end, SLOT)
    }


def overlap(mine: Person, theirs: Person) -> list[Hours]:
    """When both are free, on my clock. A window that runs past midnight stays in one piece."""
    shift = mine.utc_offset - theirs.utc_offset
    both = _free_slots(mine, 0) & _free_slots(theirs, shift)
    if len(both) == SLOTS:
        return [(0, DAY)]
    windows = []
    for first in sorted(slot for slot in both if (slot - 1) % SLOTS not in both):
        last = first
        while (last + 1) % SLOTS in both:
            last += 1
        windows.append((first * SLOT, (last + 1) * SLOT))
    return windows
''',
    # Right, and slow: it lives through the whole day, minute by minute.
    G: '''"""The overlap: when two friends in different cities are both usually free."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from porch_light.shared import DAY, Hours, Person

ANY_DAY = datetime(2026, 1, 1, tzinfo=UTC)


def _is_free(person: Person, moment: datetime) -> bool:
    """Look at the clock on this person's wall."""
    wall = moment + timedelta(minutes=person.utc_offset)
    minute = wall.hour * 60 + wall.minute
    return any(start <= minute < end or start <= minute + DAY < end for start, end in person.free)


def overlap(mine: Person, theirs: Person) -> list[Hours]:
    """When both are free, on my clock. Walks through one day minute by minute."""
    midnight = ANY_DAY - timedelta(minutes=mine.utc_offset)

    def both(minute: int) -> bool:
        moment = midnight + timedelta(minutes=minute)
        return _is_free(mine, moment) and _is_free(theirs, moment)

    if all(both(minute) for minute in range(DAY)):
        return [(0, DAY)]
    windows = []
    for start in range(DAY):
        if both(start) and not both(start - 1):
            end = start + 1
            while both(end):
                end += 1
            windows.append((start, end))
    return windows
''',
    # Right and fast: only the ends of the windows matter.
    P: '''"""The overlap: when two friends in different cities are both usually free."""

from __future__ import annotations

from collections.abc import Iterator

from porch_light.shared import DAY, Hours, Person


def _pieces(person: Person, shift: int) -> Iterator[Hours]:
    """Free hours moved to another clock and cut at midnight, so each piece lies in one day."""
    for start, end in person.free:
        length = min(end - start, DAY)
        begin = (start + shift) % DAY
        yield begin, min(begin + length, DAY)
        if begin + length > DAY:
            yield 0, begin + length - DAY


def overlap(mine: Person, theirs: Person) -> list[Hours]:
    """When both are free, on my clock. A window that runs past midnight stays in one piece."""
    their_pieces = list(_pieces(theirs, mine.utc_offset - theirs.utc_offset))
    common = sorted(
        (max(a, c), min(b, d))
        for a, b in _pieces(mine, 0)
        for c, d in their_pieces
        if max(a, c) < min(b, d)
    )
    windows: list[Hours] = []
    for start, end in common:
        if windows and start <= windows[-1][1]:
            windows[-1] = (windows[-1][0], max(windows[-1][1], end))
        else:
            windows.append((start, end))
    if len(windows) > 1 and windows[0][0] == 0 and windows[-1][1] == DAY:
        windows[-1] = (windows[-1][0], DAY + windows.pop(0)[1])
    return windows
''',
}


def _overlap(family: AgentId) -> Files:
    return {"tests/test_overlap.py": _OVERLAP_TESTS, "porch_light/overlap.py": _OVERLAP_CODE[family]}


# ---- the assembly ----

_APP = '''"""Porch Light from the command line.

Two friends share one folder, any folder that is kept in sync between their computers. Each has a
file of a single byte in it: 1 for "I have ten minutes", 0 for dark. Nothing else is written there.
"""

from __future__ import annotations

import argparse
import os
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from porch_light.connect import answer, call_link
from porch_light.glow import Lamp
from porch_light.overlap import overlap
from porch_light.shared import DAY, Note, Person
from porch_light.switch import Switch

EVENING = ((18 * 60, 23 * 60),)


def light_file(folder: Path, name: str) -> Path:
    if not name.isalnum():
        raise ValueError(f"{name!r} does not work as a name here. Use only letters and digits.")
    return folder / f"{name.lower()}.light"


def read_note(folder: Path, name: str) -> Note | None:
    path = light_file(folder, name)
    if not path.is_file():
        return None
    return Note.from_wire(path.read_bytes(), sent_at=path.stat().st_mtime)


def tap(folder: Path, name: str, now: float) -> Note:
    """Tap your own switch. The friend's lamp reads the file whenever it arrives."""
    last = read_note(folder, name)
    note = Switch(last.sent_at if last and last.lit else None).tap(now)
    folder.mkdir(parents=True, exist_ok=True)
    path = light_file(folder, name)
    path.write_bytes(note.to_wire())
    os.utime(path, (now, now))
    return note


def lamp_for(folder: Path, friend: str, now: float) -> Lamp:
    lamp = Lamp()
    if note := read_note(folder, friend):
        lamp.receive(note, now)
    return lamp


def offset(text: str) -> int:
    """How far a clock is ahead of UTC: "5:30" or "-3", in minutes."""
    hours, _, minutes = text.partition(":")
    total = abs(int(hours)) * 60 + int(minutes or 0)
    if total > 14 * 60:
        raise ValueError(text)
    return -total if hours.startswith("-") else total


def clock(minute: int) -> str:
    return f"{minute % DAY // 60:02}:{minute % 60:02}"


def story(say: Callable[[str], object] = print) -> None:
    """One evening in two cities, played by the real parts on a clock of its own."""
    switch, lamp, start = Switch(), Lamp(), 1_000_000.0
    say("Leeds, ten past eight. Maya is doing the dishes. The lamp on her shelf is dark.")
    say(lamp.picture(start))
    say("\\nLisbon, the same minute. Sam sits down with a coffee and taps the switch once.")
    lamp.receive(switch.tap(start), start + 1)
    say(lamp.picture(start + 1))
    say("\\nMaya dries one hand and taps the light.")
    answer(lamp, "+44 7700 900123", start + 40, open_link=lambda _: say("Her phone calls Sam."))
    say("They are talking before the water is cold.")
    say("\\nHad she not seen it, it would have gone dark by itself. Nobody would have been told.")
    say(lamp.picture(start + 600))


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="python -m porch_light", description=__doc__)
    top.add_argument("--folder", type=Path, default=Path("porch"), help="the folder you share")
    commands = top.add_subparsers(dest="command", required=True)
    commands.add_parser("story", help="see what it is about, in half a minute")
    commands.add_parser("tap", help="say that you have ten minutes").add_argument("me")
    commands.add_parser("look", help="see whether a friend has time").add_argument("friend")
    call = commands.add_parser("answer", help="call a friend whose light is on")
    call.add_argument("friend")
    call.add_argument("contact", help="a phone number or a link to a video call")
    hours = commands.add_parser("hours", help="find the evening hours you share")
    hours.add_argument("--here", type=offset, default=0, help="your clock against UTC, such as 1")
    hours.add_argument("--there", type=offset, default=0, help="your friend's, such as 5:30")
    return top


def run(args: argparse.Namespace, now: float) -> None:
    if args.command == "story":
        story()
    elif args.command == "tap":
        lit = tap(args.folder, args.me, now).lit
        print("Your light is on for ten minutes." if lit else "Your light is off again.")
    elif args.command == "look":
        print(lamp_for(args.folder, args.friend, now).picture(now))
    elif args.command == "answer":
        link = call_link(args.contact)
        if answer(lamp_for(args.folder, args.friend, now), link, now):
            print("Calling.")
        else:
            print("The light is dark, so nothing happened. Nobody was told.")
    else:
        windows = overlap(Person("you", args.here, EVENING), Person("friend", args.there, EVENING))
        for start, end in windows:
            print(f"You both have your evening from {clock(start)} to {clock(end)} on your clock.")
        if not windows:
            print("Your evenings never meet. Agree on another hour, such as a weekend morning.")


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        run(args, time.time())
    except ValueError as problem:
        print(problem)
        return 2
    return 0
'''

_ASSEMBLY: Files = {
    "tests/test_app.py": '''import os

from porch_light.app import lamp_for, main, offset, tap


def test_a_tap_in_one_home_lights_the_lamp_in_the_other(tmp_path):
    tap(tmp_path, "sam", 1000)
    assert lamp_for(tmp_path, "Sam", 1001).is_lit(1001)
    assert not lamp_for(tmp_path, "Sam", 1600).is_lit(1600)


def test_only_one_byte_leaves_the_house(tmp_path):
    tap(tmp_path, "sam", 1000)
    assert [path.read_bytes() for path in tmp_path.iterdir()] == [b"1"]


def test_a_folder_that_was_offline_does_not_light_up_too_late(tmp_path):
    tap(tmp_path, "sam", 1000)
    os.utime(tmp_path / "sam.light", (1000, 1000))
    assert not lamp_for(tmp_path, "sam", 5000).is_lit(5000)


def test_the_story_plays_to_the_end(capsys):
    assert main(["story"]) == 0
    told = capsys.readouterr().out
    assert told.index("glowing") < told.index("calls Sam") < told.rindex("dark")


def test_the_commands_work_together(tmp_path, capsys):
    folder = ["--folder", str(tmp_path / "porch")]
    assert main([*folder, "look", "sam"]) == 0
    assert main([*folder, "tap", "sam"]) == 0
    assert main([*folder, "look", "sam"]) == 0
    dark, on, glowing = capsys.readouterr().out.partition("Your light is on for ten minutes.")
    assert "dark" in dark and on and "glowing" in glowing


def test_shared_evenings(capsys):
    assert offset("-3:30") == -210
    main(["hours", "--here", "0", "--there", "2"])
    assert "18:00 to 21:00" in capsys.readouterr().out
''',
    "porch_light/app.py": _APP,
    "porch_light/__main__.py": '''import sys

from porch_light.app import main

sys.exit(main())
''',
    "README.md": '''# Porch Light

A light that says a far-away friend has ten minutes to talk, right now. Nobody has to ask.

You tap once. A lamp glows at your friend's place. They tap it, and an ordinary call starts.
If they do not see it, it goes dark after ten minutes and nobody is told.

## See it

    python -m porch_light story

It needs Python 3.12 and nothing else.

## Use it with a friend

Share a folder between your two computers with whatever you already use for that.

    python -m porch_light --folder our-porch tap maya
    python -m porch_light --folder our-porch look sam
    python -m porch_light --folder our-porch answer sam "+44 7700 900123"

First find out when your evenings meet. Give both clocks as hours ahead of UTC:

    python -m porch_light hours --here 0 --there 2

Half hours are fine too, such as `5:30`. West of London, use an equals sign: `--there=-3:30`.

## What it is made of

| Part | What it does |
| --- | --- |
| `switch` | One tap says "I have ten minutes", and turns itself off again. |
| `glow` | Shows the light, and counts the ten minutes from the tap. |
| `connect` | Turns a tap on the light into a call. |
| `overlap` | Finds the hours when both people are usually free. |

## What it promises

- A light is never on for longer than ten minutes, even if a computer was offline.
- One byte leaves your home: on or off. No messages, no history, no counting.
- Ignoring a light tells nobody that it was ignored.

It does not know about summer time. When the clocks change, give `hours` the new numbers.

## Tests

    python -m pytest
''',
}


# ---- the rivals ----

# One file per round of attack. What is still standing after the first is asked something else in the second.
_ATTACKS: dict[str, list[str]] = {
    "switch": ['''"""Can the light be tricked into staying on for longer than ten minutes?"""

from porch_light.shared import GLOW_SECONDS
from porch_light.switch import Switch


def test_a_clock_that_is_turned_back_does_not_buy_more_time():
    switch = Switch()
    switch.tap(10_000)
    assert switch.seconds_left(6_400) <= GLOW_SECONDS


def test_impatient_tapping_ends_where_it_should():
    switch = Switch()
    notes = [switch.tap(100 + i).lit for i in range(7)]
    assert notes == [True, False, True, False, True, False, True]
    assert not switch.is_on(106 + GLOW_SECONDS)
'''],
    "glow": ['''"""What if the lamp was offline when the friend tapped?"""

from porch_light.glow import Lamp
from porch_light.shared import Note


def test_a_late_note_does_not_start_a_fresh_ten_minutes():
    lamp = Lamp()
    lamp.receive(Note(True, sent_at=1_000), now=1_000 + 9 * 60)
    assert lamp.is_lit(1_000 + 9 * 60 + 30)
    assert not lamp.is_lit(1_000 + 11 * 60), "the friend's ten minutes are over"


def test_a_note_from_an_hour_ago_does_not_light_the_lamp():
    lamp = Lamp()
    lamp.receive(Note(True, sent_at=1_000), now=1_000 + 60 * 60)
    assert not lamp.is_lit(1_000 + 60 * 60)
''', '''"""What if notes overtake each other, or the two clocks disagree?"""

from porch_light.glow import Lamp
from porch_light.shared import GLOW_SECONDS, Note


def test_an_old_note_cannot_undo_a_newer_one():
    lamp = Lamp()
    lamp.receive(Note(False, sent_at=1_060), now=1_061)
    lamp.receive(Note(True, sent_at=1_000), now=1_062)
    assert not lamp.is_lit(1_063), "the friend had already taken it back"


def test_a_clock_that_runs_ahead_does_not_buy_more_time():
    lamp = Lamp()
    lamp.receive(Note(True, sent_at=5_000), now=1_000)
    assert lamp.is_lit(1_001)
    assert not lamp.is_lit(1_000 + GLOW_SECONDS)
'''],
    "connect": ['''"""Does a tap ever do something that nobody asked for?"""

import pytest

from porch_light.connect import answer, call_link
from porch_light.glow import Lamp
from porch_light.shared import GLOW_SECONDS, Note


def test_a_light_that_has_just_gone_out_starts_no_call():
    lamp = Lamp()
    lamp.receive(Note(True, sent_at=1_000), now=1_000)
    opened = []
    assert not answer(lamp, "+447700900123", 1_000 + GLOW_SECONDS, open_link=opened.append)
    assert opened == []


@pytest.mark.parametrize("contact", ["", "javascript:alert(1)", "http://meet.example", "maya", "+"])
def test_only_calls_can_be_opened(contact):
    with pytest.raises(ValueError):
        call_link(contact)
'''],
    "overlap": ['''"""Friends whose clocks do not differ by whole or half hours."""

from porch_light.overlap import overlap
from porch_light.shared import DAY, Person


def test_mumbai_and_kathmandu_are_fifteen_minutes_apart():
    mumbai = Person("Asha", 330, ((20 * 60, 21 * 60),))
    kathmandu = Person("Pema", 345, ((20 * 60, 21 * 60),))
    assert overlap(mumbai, kathmandu) == [(20 * 60, 20 * 60 + 45)]


def test_two_free_times_a_day_give_two_windows():
    busy = Person("Maya", 0, ((7 * 60, 8 * 60), (20 * 60, 22 * 60)))
    always = Person("Sam", 60, ((0, DAY),))
    assert overlap(busy, always) == [(7 * 60, 8 * 60), (20 * 60, 22 * 60)]
'''],
    ASSEMBLY: ['''"""Does looking at a light leave a trace, and can a name reach outside the folder?"""

from porch_light.app import main


def test_looking_and_not_answering_changes_nothing(tmp_path, capsys):
    folder = ["--folder", str(tmp_path)]
    main([*folder, "tap", "sam"])
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    main([*folder, "look", "sam"])
    main([*folder, "answer", "maya", "+447700900123"])
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before
    assert "Nobody was told" in capsys.readouterr().out


def test_a_name_is_only_a_name(tmp_path, capsys):
    porch = tmp_path / "porch"
    assert main(["--folder", str(porch), "tap", "../sam"]) == 2
    assert list(tmp_path.iterdir()) == []
    assert "letters and digits" in capsys.readouterr().out
'''],
    "quiet-hours": ['''"""The edges of the night: the first minute, the last one, and a span that is empty."""

from datetime import datetime, time

from quiet_hours import Span
from quiet_hours.check import is_quiet, quiet_until

NIGHT = Span(time(22), time(7))


def test_the_first_minute_is_quiet_and_the_last_is_not():
    assert is_quiet(NIGHT, time(22))
    assert not is_quiet(NIGHT, time(7))


def test_a_span_of_no_length_is_never_quiet():
    assert not is_quiet(Span(time(9), time(9)), time(9))


def test_quiet_ends_tomorrow_when_it_is_still_today():
    assert quiet_until(NIGHT, datetime(2026, 12, 31, 23, 30)) == datetime(2027, 1, 1, 7)
'''],
    FEAT_ASSEMBLY: ['''"""What does the command do with something that is not a time?"""

import pytest

from quiet_hours import parse
from quiet_hours.__main__ import main


@pytest.mark.parametrize("text", ["", "22:00", "late-early", "25:00-07:00"])
def test_nonsense_is_refused(text):
    with pytest.raises(ValueError):
        parse(text)


def test_the_command_says_what_is_wrong(capsys):
    assert main(["late-early"]) == 2
    assert "22:00-07:00" in capsys.readouterr().out
'''],
}

_DUEL_ATTACKS: dict[AgentId, str] = {
    C: '''"""Evenings that run past midnight, on both sides of the Atlantic."""

from porch_light.overlap import overlap
from porch_light.shared import DAY, Person


def test_late_in_london_is_early_evening_in_new_york():
    london = Person("Maya", 0, ((21 * 60, 25 * 60),))
    new_york = Person("Sam", -300, ((17 * 60, 20 * 60),))
    assert overlap(london, new_york) == [(22 * 60, 25 * 60)]
    assert overlap(new_york, london) == [(17 * 60, 20 * 60)]


def test_two_people_who_are_always_free():
    anyone = Person("Maya", 0, ((0, DAY),))
    assert overlap(anyone, Person("Sam", 540, ((0, DAY),))) == [(0, DAY)]


def test_hours_that_touch_become_one_window():
    maya = Person("Maya", 0, ((18 * 60, 20 * 60), (20 * 60, 22 * 60)))
    assert overlap(maya, maya) == [(18 * 60, 22 * 60)]
''',
    G: '''"""Kathmandu is five hours and forty-five minutes ahead. Who thought of that?"""

from porch_light.overlap import overlap
from porch_light.shared import DAY, Person


def test_an_evening_in_kathmandu_seen_from_leeds():
    leeds = Person("Maya", 0, ((0, DAY),))
    kathmandu = Person("Pema", 345, ((19 * 60, 21 * 60),))
    assert overlap(leeds, kathmandu) == [(13 * 60 + 15, 15 * 60 + 15)]


def test_somebody_who_is_free_at_ten_past():
    maya = Person("Maya", 0, ((20 * 60 + 10, 20 * 60 + 50),))
    assert overlap(maya, maya) == [(20 * 60 + 10, 20 * 60 + 50)]
''',
    P: '''"""Every clock on earth, in steps of fifteen minutes."""

from porch_light.overlap import overlap
from porch_light.shared import DAY, Person


def test_a_lunch_break_anywhere_lands_at_the_right_hour():
    here = Person("Maya", 0, ((0, DAY),))
    wrong = []
    for offset in range(-12 * 60, 14 * 60 + 1, 15):
        there = Person("Sam", offset, ((12 * 60, 13 * 60),))
        start = (12 * 60 - offset) % DAY
        if overlap(here, there) != [(start, start + 60)]:
            wrong.append(offset)
        if overlap(there, here) != [(12 * 60, 13 * 60)]:
            wrong.append(offset)
    assert wrong == [], "minutes ahead of UTC"
''',
}


# ---- one module for somebody else's repository ----

_QUIET_FOUNDATION: Files = {
    "tests/test_quiet_hours_span.py": '''from datetime import time

from quiet_hours import Span, parse


def test_a_span_is_written_the_way_people_write_it():
    assert parse("22:00-07:00") == Span(time(22), time(7))
    assert parse(" 9:30 - 12:00 ") == Span(time(9, 30), time(12))
''',
    "quiet_hours/__init__.py": '''"""Quiet hours: is this a bad moment to disturb somebody?"""

from __future__ import annotations

import re
from datetime import time
from typing import NamedTuple


class Span(NamedTuple):
    """From and to. If `end` is before `start`, it runs past midnight."""

    start: time
    end: time


def parse(text: str) -> Span:
    """Read "22:00-07:00"."""
    found = re.fullmatch(r"\\s*(\\d{1,2}):(\\d\\d)\\s*-\\s*(\\d{1,2}):(\\d\\d)\\s*", text)
    if not found:
        raise ValueError(f"{text!r} is not a span of time. Write it like 22:00-07:00.")
    from_hour, from_minute, to_hour, to_minute = map(int, found.groups())
    return Span(time(from_hour, from_minute), time(to_hour, to_minute))
''',
}
_QUIET: Files = {
    "tests/test_quiet_hours.py": '''from datetime import datetime, time

from quiet_hours import Span
from quiet_hours.check import is_quiet, quiet_until

NIGHT = Span(time(22), time(7))
LUNCH = Span(time(12), time(13))


def test_a_night_runs_past_midnight():
    assert is_quiet(NIGHT, time(23, 30)) and is_quiet(NIGHT, time(3))
    assert not is_quiet(NIGHT, time(12))


def test_a_lunch_break_does_not():
    assert is_quiet(LUNCH, time(12, 30))
    assert not is_quiet(LUNCH, time(23))


def test_when_it_ends():
    assert quiet_until(NIGHT, datetime(2026, 5, 1, 3)) == datetime(2026, 5, 1, 7)
    assert quiet_until(NIGHT, datetime(2026, 5, 1, 12)) is None
''',
    "quiet_hours/check.py": '''"""The two questions other code will ask."""

from __future__ import annotations

from datetime import datetime, time, timedelta

from quiet_hours import Span


def is_quiet(span: Span, moment: time) -> bool:
    if span.start <= span.end:
        return span.start <= moment < span.end
    return moment >= span.start or moment < span.end


def quiet_until(span: Span, now: datetime) -> datetime | None:
    """When it will be all right again, or None if it is all right now."""
    if not is_quiet(span, now.time()):
        return None
    end = datetime.combine(now.date(), span.end, tzinfo=now.tzinfo)
    return end if end > now else end + timedelta(days=1)
''',
}
_QUIET_ASSEMBLY: Files = {
    "tests/test_quiet_hours_command.py": '''from quiet_hours.__main__ import main


def test_the_command_answers_in_one_line(capsys):
    assert main(["00:00-00:00"]) == 0
    assert capsys.readouterr().out == "Now is fine.\\n"
''',
    "quiet_hours/__main__.py": '''"""Ask from the command line: python -m quiet_hours 22:00-07:00"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from datetime import datetime

from quiet_hours import parse
from quiet_hours.check import quiet_until


def main(argv: Sequence[str]) -> int:
    try:
        until = quiet_until(parse(argv[0] if argv else ""), datetime.now())
    except ValueError as problem:
        print(problem)
        return 2
    print(f"Quiet until {until:%H:%M}." if until else "Now is fine.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
''',
    "docs/quiet-hours.md": '''# Quiet hours

Answers one question: is this a bad moment to disturb somebody?

    python -m quiet_hours 22:00-07:00

In code:

    from datetime import datetime

    from quiet_hours import parse
    from quiet_hours.check import quiet_until

    until = quiet_until(parse("22:00-07:00"), datetime.now())

`until` is None when it is fine to go ahead. Times are on the clock of whoever asks.
''',
}


# ---- the plans ----


def _part(node_id: str, title: str, blurb: str, files: Files, does: str, checks: list[str], kind: str,
          depends_on: tuple[str, ...] = (), high_risk: bool = False) -> PartDraft:
    return PartDraft(
        node_id=node_id, title=title, blurb=blurb, depends_on=list(depends_on), owned_globs=list(files),
        instructions=f"Write {' and '.join(f'`{path}`' for path in files)}, tests first.\n\n{does}",
        acceptance_checks=checks, kind=kind, high_risk=high_risk)


PLAN = PlanDraft(
    project_name="porch-light",
    summary="A small program that lights a lamp at a friend's place when you have ten minutes to talk. "
            "They tap the light, and an ordinary call starts.",
    stack="python",
    packages=[],
    foundation_globs=list(_FOUNDATION),
    foundation_instructions=f"Create the package: an `__init__.py` with one docstring, a smoke test, and "
                            f"`porch_light/shared.py` exactly like this:\n\n```python\n{_SHARED}```",
    parts=[
        _part("switch", "The switch", "One tap says you have ten minutes. It turns itself off again.", _SWITCH,
              "`class Switch(on_since: float | None = None)` with `tap(now) -> Note`, `is_on(now) -> bool` and "
              "`seconds_left(now) -> float`. A tap turns it on, a second tap turns it off. Nothing else turns it on.",
              ["It is off ten minutes after the tap, without anybody doing anything.",
               "A second tap within ten minutes turns it off.",
               "It is never on for longer than ten minutes, whatever the clock does."], "logic"),
        _part("glow", "The light", "Glows at your place while a friend has time.", _GLOW,
              "`class Lamp` with `receive(note: Note, now)`, `is_lit(now) -> bool`, `seconds_left(now) -> float` and "
              "`picture(now) -> str`, a lamp drawn in text. Notes may arrive late or out of order, because one of the "
              "two computers was offline.",
              ["A light is never on for longer than ten minutes after the tap.",
               "It works when one of the two computers was offline.",
               "A note that says 'off' puts it out at once."], "interface"),
        _part("connect", "The call", "A tap on a glowing light starts an ordinary call.", _CONNECT,
              "`call_link(text) -> str` turns a phone number into a `tel:` link and leaves `tel:`, `facetime:` and "
              "`https://` links alone; anything else is a ValueError in plain words. "
              "`answer(lamp, contact, now, open_link=webbrowser.open) -> bool` opens the link only if the lamp is lit.",
              ["A tap on a glowing light opens the link once.",
               "A tap on a dark light does nothing and tells nobody.",
               "Only calls can be opened, never a file or a script."], "interface", depends_on=("glow",)),
        _part("overlap", "Shared hours", "Finds the hours when both friends are usually free, in any two cities.",
              _overlap(P),
              "`overlap(mine: Person, theirs: Person) -> list[Hours]`: when both are free, on my clock, sorted. Hours "
              "that touch become one window. A window that runs past midnight stays in one piece, with its end past "
              "`DAY`. Two people who are always free give `[(0, DAY)]`.",
              ["The answer is right for every time zone, also those with odd minutes.",
               "An evening that runs past midnight is one window.",
               "Two people who never overlap get an empty list."], "data", high_risk=True),
    ],
    assembly_globs=list(_ASSEMBLY),
    assembly_instructions="Put the parts together behind `python -m porch_light` with the commands `story`, `tap`, "
                          "`look`, `answer` and `hours`. Two homes share a folder; each writes one byte into a file of "
                          "its own, and the time of that file is when the note was sent. `story` plays one evening in "
                          "Leeds and Lisbon without touching any file. Write the README for somebody who has never "
                          "seen this.",
    how_to_run="uv run python -m porch_light story",
)

FEAT_PLAN = PlanDraft(
    project_name="quiet-hours",
    summary="Adds a small module that knows whether this is a bad moment to disturb somebody. "
            "Nothing that is already in the repository changes.",
    stack="python",
    packages=[],
    foundation_globs=list(_QUIET_FOUNDATION),
    foundation_instructions="Create the package `quiet_hours` with `Span(start: time, end: time)` and "
                            "`parse(text) -> Span` for texts such as 22:00-07:00, and a smoke test.",
    parts=[
        _part("quiet-hours", "Quiet hours", "Knows whether now is a bad moment, and when that ends.", _QUIET,
              "`is_quiet(span: Span, moment: time) -> bool` and "
              "`quiet_until(span: Span, now: datetime) -> datetime | None`. A span may run past midnight.",
              ["A span from 22:00 to 07:00 is quiet at 03:00 and not at noon.",
               "The first minute is quiet, the last one is not.",
               "The end of a night lies on the right day."], "logic"),
    ],
    assembly_globs=list(_QUIET_ASSEMBLY),
    assembly_instructions="Add the command `python -m quiet_hours 22:00-07:00`, a test for it, and one page in `docs/`.",
    how_to_run="uv run python -m quiet_hours 22:00-07:00",
)


# ---- who writes what, and when ----

_PARTS: dict[str, Files] = {
    FOUNDATION: _FOUNDATION, "switch": _SWITCH, "glow": _GLOW, "connect": _CONNECT, ASSEMBLY: _ASSEMBLY,
    FEAT_FOUNDATION: _QUIET_FOUNDATION, "quiet-hours": _QUIET, FEAT_ASSEMBLY: _QUIET_ASSEMBLY,
}
_THOUGHTS = {
    FOUNDATION: "Everybody will build on these few lines, so they stay small: one note, one person, ten minutes.",
    "switch": "One button, no guessing. The only thing to get right is that it always turns itself off.",
    "glow": "A lamp needs no settings. It is on, or it is dark, and it says for how long.",
    "connect": "The phone already knows how to call somebody. This part only has to open the right link.",
    "overlap": "Evenings move when a friend moves. Writing the odd cases down before the code.",
    ASSEMBLY: "Putting it together so that it can be tried within half a minute, by somebody who never saw it.",
    FEAT_FOUNDATION: "Touching nothing that is already here. A small package of its own is enough.",
    "quiet-hours": "The night is the odd case, because it ends on another day. That gets the first test.",
    FEAT_ASSEMBLY: "One command and one page, so that people can find it.",
}
_ANGLES = {
    "switch": "Trying to keep the light on for longer than ten minutes.",
    "glow": "The promise is ten minutes. So what happens to a note that arrives late?",
    "connect": "Tapping at the worst moment, and handing it links that are not calls.",
    "overlap": "Looking for two cities whose clocks do not differ by a round number.",
    ASSEMBLY: "Looking at a light must leave no trace. Checking the folder before and after.",
    "quiet-hours": "Standing exactly on the edges: the first minute, the last one, New Year's Eve.",
    FEAT_ASSEMBLY: "Typing things that are not times.",
}
_VERDICTS = {
    "switch": "Nothing broke: no test found a way to keep the light on for too long.\n\n"
              "- The word \"tap\" may confuse somebody who uses a keyboard. No test can show that.\n"
              "- Ten minutes feels short for a slow coffee. That is a matter of taste, not a fault.",
    "glow": "A note that arrives late starts a fresh ten minutes, so the lamp glows after the friend has left.",
    "connect": "Nothing broke. It opens calls and only calls.",
    "overlap": "Tested with two cities whose clocks are fifteen minutes apart.",
    ASSEMBLY: "Nothing broke. Looking leaves no trace, and a name cannot reach outside the folder.",
    "quiet-hours": "Nothing broke, not even at midnight on New Year's Eve.",
    FEAT_ASSEMBLY: "Nothing broke. Nonsense is refused in plain words.",
}
_REPAIRED = {
    "glow": "The ten minutes now count from the friend's tap, not from the moment the note arrives.",
    "overlap": "It now works to the minute, so clocks with odd minutes are right too.",
}


def work(kind: str, node: str, attempt: int, family: AgentId, feat: bool) -> tuple[Files, str, str]:
    """(what to write, a thought to begin with, the summary at the end). A part nobody planned gets no files."""
    if feat and node in (FOUNDATION, ASSEMBLY):
        node = FEAT + node
    if kind == "duel_attack" and node == "overlap":
        return {"": _DUEL_ATTACKS[family]}, _ANGLES[node], "One test file, the same for all three."
    if kind in ("attack", "duel_attack"):  # the prompt says what the file is called
        rounds = _ATTACKS.get(node) or [_nothing_to_say(node)]
        verdict = _VERDICTS.get(node, "Nothing broke.")
        if node == "glow" and attempt > 1:
            verdict = "Nothing broke this time, not even when notes overtake each other."
        return {"": rounds[min(attempt, len(rounds)) - 1]}, _ANGLES.get(node, "Trying the odd cases first."), verdict

    first = kind == "build" and attempt == 1
    if node == "overlap":
        files = _overlap(family if first else P)
    elif node == "glow" and not first:
        files = _GLOW_REPAIRED
    else:
        files = _PARTS.get(node, {})
    repaired = _REPAIRED.get(node, "Repaired, and the failing test passes.")
    if kind == "fix":
        return files, "The test is right. Following what the code does, step by step.", repaired
    if kind == "triage":
        return (files, "Two sides disagree. Going back to what the plan promises.",
                f"The test is right and the code was wrong. {repaired}")
    return files, _THOUGHTS.get(node, "Tests first, then the code."), "Done, with a test for every promise in the plan."


def _nothing_to_say(node: str) -> str:
    return f'"""The mock has no attack for {node}."""\n\n\ndef test_nothing_was_found():\n    assert True\n'


def filler(path: str) -> str:
    """Something harmless for a file this script knows nothing about."""
    name = path.rsplit("/", 1)[-1]
    if name.startswith("test_") and name.endswith(".py"):
        return "def test_written_by_the_mock():\n    assert True\n"
    return '"""Written by the mock."""\n' if name.endswith(".py") else "Written by the mock.\n"


def every_file() -> Iterator[Files]:
    """All there is, for the test that reads it."""
    yield from (*_PARTS.values(), _GLOW_REPAIRED, *(_overlap(family) for family in (C, G, P)))
    yield from ({f"{node}-{i}": text} for node, texts in _ATTACKS.items() for i, text in enumerate(texts))
    yield {family.value: text for family, text in _DUEL_ATTACKS.items()}
