"""The guide's voice: which step we are in, what is happening right now, and how the prompt was taken apart.

Everything here explains; nothing here decides. Words are for somebody who has never seen this before.
"""

from __future__ import annotations

from dataclasses import dataclass

from crucible.contracts import MODE_RULES, ArenaMode, RoundKind

from .arena_canvas import BOLD, Canvas, mix
from .icons import WIDTH, draw_emblem
from .state import ON_STAGE, TYPING, ease
from .text import fit, wrap
from .theme import NAMES, Theme, View
from .widgets import right, versioned

STEPS = ("Pitch", "Attack", "Kill one, fix one", "Vote", "Blueprint")
# What each verdict means, continuing "Gemini attacks Porch Light:".
MEANING = {
    "clone found": "it says this already exists",
    "gimmick": "it says this is fun once and useless later",
    "too shallow": "it says there is nothing special inside",
    "bloated": "it says this tries to do too much",
    "won't work": "it says this cannot work as described",
}


@dataclass(frozen=True)
class Card:
    head: str
    body: tuple[str, ...]
    watch: str


CARDS: dict[RoundKind, Card] = {
    RoundKind.RED_TEAM: Card(
        "Now they attack",
        ("Every model reads the ideas it did not write, without being told whose they are.",
         "It looks for the weakest spot, checks it on the web and says why the idea fails."),
        "The number on each idea is its health. It starts at 100, and every hit takes some away.",
    ),
    RoundKind.MUTATE_OR_KILL: Card(
        "Now each author has to choose",
        ("Every model wrote two ideas. It has to give one up, for good.",
         "The other one is rebuilt to answer the attacks, and gets some health back."),
        "Half of the ideas disappear in this round.",
    ),
    RoundKind.CROSS_EXAM: Card(
        "Now the attacks are checked",
        ("A model that neither wrote the idea nor attacked it decides whether each attack is fair.",
         "SUSTAINED means that the attack is right. OVERRULED means that it was wrong."),
        "A fair attack costs the idea more health. An unfair one gives some back.",
    ),
    RoundKind.BLIND_FINALS: Card(
        "Now they vote",
        ("Every model ranks the ideas that are left, still without knowing who wrote them.",
         "A vote for your own idea does not count, so nobody can win by voting for itself."),
        "The idea with the most points wins.",
    ),
    RoundKind.SYNTHESIS: Card(
        "Now the winner becomes a plan",
        ("One model writes the plan: what it is, how to build it, and what the attacks taught it.",
         "It ends with a prompt you can paste into any coding assistant to build it."),
        "Afterwards you find out which model had the idea.",
    ),
}  # fmt: skip


def names(v: View) -> str:
    who = [NAMES[a] for a in v.s.agents]
    if len(who) > 2 and len({a.family for a in v.s.agents}) == 1:
        return f"Three {who[0]}s"
    return f"{', '.join(who[:-1])} and {who[-1]}" if len(who) > 1 else "".join(who)


def happening(v: View) -> str:
    """One plain sentence about this very moment."""
    s = v.s
    if s.fatal:
        return "The run stopped. The reason is on the screen."
    if s.finished:
        return "It is over. Press b to read the plan, or h to go home."
    kind, thing, at = s.moment(v.now) or ("", None, 0.0)
    if thing is not None and v.now - at <= ON_STAGE + 2 or kind == "crown":
        return _moment(kind, thing, v)
    if s.round_kind is RoundKind.DIVERGE and s.visible(v.now):
        return "The ideas are in. Nobody is told who wrote which one."
    wait = "" if s.mock or v.replay else " This takes a few minutes."
    return {
        RoundKind.DIVERGE: f"{names(v)} are each inventing two ideas. They cannot see each other.{wait}",
        RoundKind.RED_TEAM: f"They are reading each other's ideas and looking for weak spots.{wait}",
        RoundKind.MUTATE_OR_KILL: f"Each author is deciding which of its two ideas to give up, and repairing the other.{wait}",
        RoundKind.CROSS_EXAM: f"The attacks are being checked by a model that has nothing to gain.{wait}",
        RoundKind.BLIND_FINALS: f"They are comparing the ideas that are left, and voting.{wait}",
        RoundKind.SYNTHESIS: f"The winning idea is being turned into a full plan.{wait}",
    }.get(s.round_kind, "Getting the models ready.")


def _moment(kind: str, thing, v: View) -> str:
    called = v.s.concepts[thing.slot].called(v.now) if hasattr(thing, "slot") else ""
    if kind == "hit":
        who = NAMES[thing.agent] if thing.agent else "A rival"
        return f"{who} attacks {called}: {MEANING.get(thing.tag, thing.tag)}. That costs it {thing.before - thing.after} health."
    if kind == "kill":
        return f"{called} is out. Its own author had to give up one of its two ideas, and chose this one."
    if kind == "mutation":
        back = f" and gets {thing.gained} health back" if thing.gained > 0 else ""
        return f"{called} was rebuilt to answer the attacks{back}."
    if kind == "ruling":
        judge = NAMES[thing.examiner] if thing.examiner else "The judge"
        fair = thing.ruling == "SUSTAINED"
        return f"{judge} checked an attack on {called}. " + (
            f"It is fair, so the idea loses {-thing.delta} more." if fair else f"It is not fair, so the idea gets {thing.delta} back."
        )
    if kind == "vote":
        order = ", ".join(f"{i}. {v.s.concepts[slot].codename}" for i, slot in enumerate(thing.ranking, 1))
        return f"{NAMES[thing.voter]} votes: {order}."
    return f"{called} won the vote. Its plan is being written, and you will soon see whose idea it was."


def draw_strip(c: Canvas, v: View, t: Theme) -> None:
    """Two rows that look the same in every room: the five steps, and the sentence."""
    c.clear(t.raised)
    m = 3 if c.w >= 130 else 1
    x, step = m, v.s.round_index
    for i, name in enumerate(STEPS, 1):
        mark = "✓" if i < step or v.s.finished and not v.s.fatal else str(i)
        here = i == step and not v.s.finished
        ink = t.accent if here else t.text if mark == "✓" else t.dim
        x = c.text(x, 0, f"{mark} {name}", ink, attr=BOLD if here else 0)
        if i < len(STEPS):
            x = c.text(x, 0, "  ›  " if c.w >= 100 else " › ", t.line)
    right(c, c.w - m, 0, "? help", t.dim)
    end = c.text(m, 1, "Now  ", t.accent, attr=BOLD)
    c.text(end, 1, fit(happening(v), c.w - end - m), t.text)


def draw_card(c: Canvas, v: View, t: Theme, go: str) -> None:
    """What the round that starts now is about, over whatever the room is showing."""
    card = CARDS[v.s.round_kind]
    w = min(78, c.w - 8)
    body = [line for part in card.body for line in wrap(part, w - 8, 3)]
    watch = wrap(card.watch, w - 8, 2)
    h = len(body) + len(watch) + 7
    x, y = (c.w - w) // 2, max(0, (c.h - h) // 2)
    c.fill(x - 1, y - 1, w + 2, h + 2, t.bg)
    c.fill(x, y, w, h, t.raised)
    for i in range(w):
        c.px(x + i, y * 2, t.accent)
    c.text(x + 4, y + 1, f"Step {v.s.round_index} of 5", t.dim)
    c.text(x + 4, y + 2, card.head, t.accent, attr=BOLD)
    row = y + 4
    for line in body:
        c.text(x + 4, row, line, t.text)
        row += 1
    row += 1
    for line in watch:
        c.text(x + 4, row, line, t.dim)
        row += 1
    right(c, x + w - 4, y + 1, go, t.accent)


def prompt_text(brief: dict) -> str:
    """The user's own words, as they would paste them somewhere else."""
    rules = brief.get("constraints", [])
    return "\n".join([brief.get("topic", ""), *(["", "It must:", *(f"- {rule}" for rule in rules)] if rules else [])])


# --- the prompt, taken apart ------------------------------------------------------------------------

READ, SPLIT, SENT = 1.6, 2.4, 4.6  # when the prompt has been read out, comes apart, and has been handed over


def _parts(v: View) -> list[tuple[str, list[str], float]]:
    """(heading, lines, when they were known). The user's own words until a model has read them back."""
    brief, reading, start = v.s.brief, v.s.reading, v.s.began + SPLIT
    if not reading:
        return [
            ("You want", ["..."], start),
            ("It must", list(brief.get("constraints", [])) or ["..."], start + 0.3),
            ("It must not be", list(brief.get("kill_list", [])) or ["..."], start + 0.6),
            ("Not clear yet", ["..."], start + 0.9),
        ]
    at = max(start, v.s.read_at)
    want = [reading["ask"], f"For: {reading['audience']}"] if reading["audience"] else [reading["ask"]]
    return [
        ("You want", want, at),
        ("It must", reading["must"] or ["You set no conditions."], at + 0.5),
        ("It must not be", reading["avoid"] or ["You ruled nothing out."], at + 1.0),
        ("Not clear yet", reading["unclear"] or ["Nothing. That was a clear prompt."], at + 1.5),
    ]


def draw_prompt(c: Canvas, v: View, t: Theme) -> None:
    """Your words at the top, their parts below, and the models they go to."""
    c.clear(t.bg)
    s, roomy = v.s, c.w >= 130 and c.h >= 34
    age = v.now - s.began
    m = 6 if roomy else 2
    w = c.w - 2 * m
    y = 2 if roomy else 0
    c.text(m, y, "Your prompt", t.accent, attr=BOLD)
    c.text(m + 13, y, "c copies it", t.dim)
    lines = wrap(s.topic, w - 4, max(5, c.h - 28) if roomy else 3)  # the rest needs 28 rows
    top, high = y + 1, len(lines) + 2
    c.fill(m, top, w, high, t.raised)
    sweep = (age / READ) * (sum(map(len, lines)) + 12) if age < READ or s.reading is None else 1e9
    if age >= READ and s.reading is None:  # still being read: the light keeps going over the words
        sweep = (age * 60) % (sum(map(len, lines)) + 40)
    seen = 0
    for k, line in enumerate(lines):
        for i, char in enumerate(line):
            near = max(0.0, 1 - abs(sweep - seen - i) / 9)
            shown = age >= READ or seen + i < sweep
            ink = mix(t.text, t.accent, near) if shown else t.raised
            c.text(m + 2 + i, top + 1 + k, char, ink, attr=BOLD)
        seen += len(line)
    y = top + high

    parts = _parts(v)
    gap = 3 if roomy else 2
    each = (w - gap * (len(parts) - 1)) // len(parts)
    foot = c.h - (9 if roomy else 5)  # where the models stand
    drop = 3 if roomy else 1
    trunk, heads = y * 2 + drop, (y + drop) * 2
    out = ease((age - READ) / (SPLIT - READ))
    if out > 0:
        middle = m + w // 2
        ends = [m + i * (each + gap) + each // 2 for i in range(len(parts))]
        for x in range(round(middle - (middle - ends[0]) * out), round(middle + (ends[-1] - middle) * out) + 1):
            c.px(x, trunk, t.accent)
        for py in range(y * 2, trunk):
            c.px(middle, py, t.accent)
        for x in ends if out >= 1 else ():
            for py in range(trunk, heads):
                c.px(x, py, t.accent)
    y += drop
    if s.reading and s.reader:
        note = f"This is how {NAMES[s.reader]} understood it. All of them get your exact words."
    else:
        note = "One of them is reading it back to you now. All of them get your exact words."
    for i, (head, items, at) in enumerate(parts):
        x = m + i * (each + gap)
        if v.now < at and not s.reading:
            continue
        c.text(x, y, head, t.accent, attr=BOLD)
        row, left = y + 1, max(0, int((v.now - at) * TYPING)) if items != ["..."] else 9
        for item in items:
            for line in wrap(item, each, 4):
                if row >= foot - 2:
                    break
                c.text(x, row, line[:left], t.dim if items == ["..."] else t.text)
                left = max(0, left - len(line))
                row += 1
            if roomy:
                row += 1
    if age > SPLIT:
        c.text(m, foot - 2, note, t.dim)
        if s.reading and s.reading["unclear"]:
            words = "Press / to answer what is not clear."
            if m + len(note) + 4 + len(words) < c.w - m:
                right(c, c.w - m, foot - 2, words, t.accent)
    _receivers(c, m, foot, w, v, t, roomy, age)


def _receivers(c: Canvas, m: int, y: int, w: int, v: View, t: Theme, roomy: bool, age: float) -> None:
    n = max(1, len(v.s.agents))
    each = w // n
    size = WIDTH[roomy]
    for i, agent in enumerate(v.s.agents.values()):
        x = m + i * each
        got = age > SENT + i * 0.25
        draw_emblem(c, x, y, agent.id, agent.state, t, v.now, big=roomy)
        versioned(c, x + size + 2, y + 1, each - size - 3, agent, t)
        c.text(x + size + 2, y + 2, "has your prompt" if got else "waiting for it", t.text if got else t.dim)


ROOM_HELP = {
    ArenaMode.WARROOM: "This is the war room. The models sit at the top, each with its version and what it is doing. The ideas "
    "are the cards on both sides. The glowing pool in the middle shows how hard each model is working, in its "
    "colour. A beam from a model to a card is an attack; the words under the cards say what it found.",
    ArenaMode.TRIBUNAL: "This is a court. One idea at a time is on the stand in the middle. The attack on it is on the left and "
    "its judge is on the right. The left pan of the scale carries the damage and the right pan the health that is left. "
    "The row at the bottom lists all the ideas. This room rewards ideas that are well engineered.",
    ArenaMode.COLOSSEUM: "This is a fight. The ideas stand in a row, each with a health bar over its name. A line from a model to an "
    "idea is an attack. Survivors climb the bracket and the ones that were given up lie in the pit below. Hits are 40% "
    "harder here, an idea with no health left has to die, and originality counts most.",
    ArenaMode.STUDIO: "This is an editor's desk. The ideas are paragraphs on a page. Attacks are red notes in the margin, ideas "
    "that were given up are crossed out, and rewritten ones are typed again. It is the calmest room, and it rewards focus.",
}
KEY_HELP = (
    ("/", "add a rule for the next step, or answer what was not clear"),
    ("/ then !", "restart this step with your rule"),
    ("space", "freeze the picture; the models keep working"),
    ("i", "your prompt, and how it was understood"),
    ("c", "copy your prompt"),
    ("m", "look at the same debate in another room"),
    ("g", "the ideas that were given up, and why"),
    ("t", "everything that was said so far"),
    ("b", "the finished plan"),
    ("h", "home, once the debate is over"),
    ("q", "quit; it asks first"),
)


def step_note(mode, agents: int) -> str:
    """What a small table changes, for whoever is about to choose it."""
    if MODE_RULES[mode].cross_exam and agents == 2:
        return "With two models nobody is neutral, so the cross-examination is skipped."
    return ""

