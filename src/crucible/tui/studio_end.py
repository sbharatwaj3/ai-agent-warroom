"""Studio after the vote: the winner's name becomes the title and the page under it fills with its blueprint."""

from __future__ import annotations

from crucible.contracts import ArenaMode

from .arena_canvas import BOLD, STRIKE, Canvas
from .lettering import BIG, SMALL, draw_banner, name_plate
from .text import cells, fit, wrap
from .theme import NAMES, THEMES, View
from .widgets import OWN_VOTES, PLACES, draw_draft, right, why

T = THEMES[ArenaMode.STUDIO]
INK, GRAPHITE, RED = T.text, T.dim, T.damage
LETTER = 0.11  # seconds the pen spends on each letter


def write_name(c: Canvas, x: int, y: int, w: int, rows: int, name: str, age: float, ink: int = INK) -> int:
    """Set `name` large, one letter after another. Returns the row under it."""
    plate = name_plate(name, w, rows, ((BIG, 1), (SMALL, 1)))
    left = max(0, int(age / LETTER))
    if not plate:
        lines = wrap(name, w, 2)
        for k, line in enumerate(lines):
            c.text(x, y + k, line[:left], ink, attr=BOLD)
            left = max(0, left - len(line))
        return y + len(lines)
    font, _, lines = plate
    for k, line in enumerate(lines):
        if left:
            draw_banner(c, x, y * 2 + k * (font.height + 1), line[:left], ink, font)
        left = max(0, left - len(line))
    return y + (len(lines) * (font.height + 1) + 1) // 2


def draw_page(c: Canvas, g, y: int, foot: int, v: View) -> None:
    """`g` is the stage's grid: margin, text and notes keep their places."""
    champion = v.s.concepts[v.s.champion]
    right(c, g.x - 3, y, "winner", RED, attr=BOLD)
    c.text(g.x - 2, y, champion.slot, GRAPHITE)
    age = v.now - v.s.crowned.at
    row = write_name(c, g.x, y, g.w, 9 if g.roomy else 5, champion.codename, age) + (1 if g.roomy else 0)
    for line in wrap(champion.one_liner, g.w, 3 if g.roomy else 2):
        c.text(g.x, row, line, INK)
        row += 1
    dead = "  ".join(k.codename for k in v.s.graveyard())
    if dead:
        right(c, g.x - 3, foot - 1, "given up", GRAPHITE)
        c.text(g.x, foot - 1, fit(dead, g.w), GRAPHITE, attr=STRIKE)
        foot -= 2
    if v.s.writing:
        draw_draft(c, g.x, row + 1, g.w, foot - row - 1, v, T, GRAPHITE)
    else:
        right(c, g.x - 3, row + 1, "changed", GRAPHITE)
        for k, line in enumerate(wrap(champion.amendment, g.w, max(0, foot - row - 2))):
            c.text(g.x, row + 1 + k, line, INK)
    _verdict(c, g, y, foot, v)


def _verdict(c: Canvas, g, y: int, foot: int, v: View) -> None:
    """The notes column: one judge's reason, everybody's ranking, and what became of the other finalists."""
    lines = wrap(why(v), g.notes_w, max(3, foot - y - 12))
    for k, line in enumerate(lines):
        c.text(g.notes, y + k, line, INK)
    y += len(lines) + 1
    for concept in sorted((k for k in v.s.visible(v.now) if k.alive), key=lambda k: k.slot != v.s.champion):
        won = concept.slot == v.s.champion
        if y + 1 >= foot:
            return
        c.text(g.notes, y, fit(concept.codename, g.notes_w), INK if won else GRAPHITE, attr=BOLD)
        x, y = g.notes, y + 1
        for ballot in v.s.votes.values():
            if concept.slot not in ballot.ranking:
                continue
            place = PLACES[ballot.ranking.index(concept.slot)]
            if x + cells(NAMES[ballot.voter]) + 4 > g.notes + g.notes_w:
                x, y = g.notes, y + 1
            x = c.text(x, y, NAMES[ballot.voter], T.agents[ballot.voter][0]) + 1
            x = c.text(x, y, place, INK if won else GRAPHITE) + 2
        y += 1
    for k, line in enumerate(wrap(OWN_VOTES, g.notes_w, 2)):
        if y + 1 + k <= foot:
            c.text(g.notes, y + 1 + k, line, GRAPHITE)
