"""The guide's voice for the second act: which step this is, and what is happening, for somebody who does not program."""

from __future__ import annotations

from crucible.contracts import ASSEMBLY, ArenaMode, NodeStatus

from .arena_canvas import BOLD, Canvas
from .build_state import BuildState
from .factory_canvas import Floor, ago
from .text import fit
from .theme import NAMES, Theme
from .widgets import right

S = NodeStatus
STEPS = ("Plan", "You decide", "Build and attack", "Put together", "Done")


def step_of(s: BuildState, now: float) -> int:
    if s.done_at is not None and now >= s.done_at:
        return 5
    last = s.parts.get(ASSEMBLY)
    if last and last.status(now) not in (S.PENDING, S.FAILED):
        return 4
    if s.active:
        return 3
    return 2 if s.gate_open or s.planned_at is not None else 1


def happening(f: Floor) -> str:
    """One plain sentence about this very moment."""
    s, now = f.s, f.now
    if s.fatal:
        return "The build stopped. The reason is on the screen."
    if s.done_at is not None and now >= s.done_at:
        stuck = sum(p.status(now) in (S.ESCALATED, S.FAILED) for p in s.parts.values())
        return f"The build is over, but {stuck} parts need you." if stuck > 1 else (
            "The build is over, but one part needs you." if stuck else "It is built, and every test passes.")  # fmt: skip
    if s.planned_at is None:
        who = NAMES[s.architect] if s.architect else "One model"
        return f"{who} is splitting the project into parts that can be built side by side."
    if not s.active:
        return "The plan is ready. Nothing is built until you say so." if s.gate_open else "Getting ready to build."
    if duel := s.duelling(now):
        d = duel.duel
        if d.winner and now >= d.won_at:
            return f"{NAMES[d.winner]} wins the duel for {duel.title}. {d.decided_by}."
        if d.cells:
            return f"Duel for {duel.title}: each version now has to survive the attacks of all of them."
        return f"Duel for {duel.title}: {len(d.contestants)} models build the same part, and only the best version stays."
    fresh = sorted(((p.step(now).at, p) for p in s.parts.values()), key=lambda q: -q[0])
    for at, part in fresh:
        status = part.status(now)
        if now - at > 9 and status is not S.GAUNTLET:
            continue
        if status in (S.BOUNCED, S.GAUNTLET) and (blow := part.broken(now)):
            who = NAMES[blow.agent] if blow.agent else "The check"
            return f"{who} broke {part.title} with a test that really fails. It goes back to {NAMES[part.builder]} to be fixed."
        if status is S.MERGED:
            return f"{part.title} held, and is now part of the project."
        if status is S.ESCALATED:
            return f"{part.title} could not be fixed in time. It is kept for you, and the rest goes on."
        if status is S.TRIAGE:
            return f"{part.title} keeps breaking, so a third model decides who is right."
        if status is S.GAUNTLET and (blow := part.under_attack(now)) and blow.agent and ago(blow, now) is None:
            return f"{NAMES[blow.agent]} did not write {part.title}, and tries to break it. Only a failing test counts."
    held = [p for p in s.parts.values() if p.status(now) is S.GAUNTLET]
    if held and all((b := p.under_attack(now)) and ago(b, now) is not None for p in held):
        return f"{held[0].title} held. It joins the project once everything still works together with it."
    busy = [p for p in s.parts.values() if p.status(now) in (S.BUILDING, S.CONTRACT, S.BOUNCED)]
    if len(busy) == 1:
        who = NAMES[busy[0].step(now).holder or busy[0].builder]
        return f"{who} is building {busy[0].title}, in a copy of the project of its own."
    if busy:
        return f"{len(busy)} parts are being built side by side, each in its own copy of the project."
    if held:
        return f"{len(held)} parts are under attack. Only what holds joins the project."
    if s.rests and len(s.rests) == len(s.agents):
        return "All models have reached their limits. The build goes on by itself as soon as one is back."
    return "Waiting for the next free model."


def draw_strip(c: Canvas, f: Floor, t: Theme) -> None:
    c.clear(t.raised)
    m, here = 3 if c.w >= 130 else 1, step_of(f.s, f.now)
    x = m
    for i, name in enumerate(STEPS, 1):
        done = i < here or here == 5
        ink = t.text if done else t.accent if i == here else t.dim
        x = c.text(x, 0, f"{'✓' if done else i} {name}", ink, attr=BOLD if i == here else 0)
        if i < len(STEPS):
            x = c.text(x, 0, "  ›  ", t.line)
    right(c, c.w - m, 0, "? help", t.dim)
    end = c.text(m, 1, "Now  ", t.accent, attr=BOLD)
    c.text(end, 1, fit(happening(f), c.w - end - m), t.text)


FLOOR_HELP = {
    ArenaMode.WARROOM: "This is the foundry. The idea is melted down and runs through channels into moulds. Each mould is one part of "
    "the program, and it fills while a model builds it, in that model's colour. A strike from above is an attack. If it breaks "
    "something for real, the casting cracks and is made again. Finished parts turn to steel, and the metal runs on to the next ones.",
    ArenaMode.TRIBUNAL: "This is a cathedral being glazed. Each window is one part of the program, and its panes appear while a model "
    "builds it, in that model's colour. The stones are attacks. If one breaks something for real, the glass falls out and has to be set "
    "again. Finished windows light up. The big one in the middle puts everything together.",
    ArenaMode.COLOSSEUM: "This is a siege. Each tower is one part of the program, built from falling bricks in the colour of the model "
    "that builds it. The catapult belongs to a rival. If a shot breaks something for real, the top comes off and is built again. "
    "Finished towers fly a flag. The keep in the middle puts everything together.",
    ArenaMode.STUDIO: "This is a drawing board. Each block is one part of the program and is drawn while a model builds it. Red arrows "
    "are a rival looking for a flaw; a red circle means it has found a real one, written down beside it. Finished blocks are shaded in the "
    "colour of the model that built them. The frame on top puts everything together.",
}
RULES_HELP = (
    ("Its own copy", "Every part is built in a separate copy of the project. Nothing reaches the real one before it has passed."),
    ("A rival attacks", "The model that attacks a part is never the one that built it."),
    ("Proof, not opinions", "An attack only counts if it is a test, and we run that test ourselves and see it fail."),
    ("Two chances", "A part can be fixed twice. After that a third model judges, and if it still fails it is kept for you."),
    ("Duel", "Three models build the same part. All of them attack all versions, and only the best one stays."),
)
KEY_HELP = (
    ("/", "add a rule; it reaches everything that is not finished yet"),
    ("/ then !", "start the unfinished parts again with your rule; !name does it for one part"),
    ("← →", "look at one part: what it is for, its checks, its attacks"),
    ("space", "freeze the picture; the models keep working"),
    ("m", "look at the same build in another room"),
    ("t", "everything that happened so far"),
    ("q", "stop; what has joined is kept, and you can go on later"),
)
