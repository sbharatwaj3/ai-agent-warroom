"""Studio, second act: the drawing board. The project is one axonometric drawing in fine ink. Each part is a block that is
drawn line by line and shaded once it has joined; the rival has a red pencil. No light, no particles."""

from __future__ import annotations

from collections.abc import Sequence
from math import cos, hypot, pi, sin

from crucible.contracts import ASSEMBLY, FOUNDATION, ArenaMode, NodeStatus

from .arena_canvas import BOLD, ITALIC, Canvas, mix
from .build_state import Part
from .factory_canvas import (
    Floor,
    ago,
    builder_ink,
    caption,
    draw_rules,
    draw_ticker,
    noise,
    resting,
    score,
    seed,
    status_ink,
    strikes,
)
from .state import ease
from .text import cells, fit, wrap
from .theme import GLYPHS, NAMES, THEMES
from .widgets import right

T = THEMES[ArenaMode.STUDIO]
S = NodeStatus
RED = 0xB8321F
DOTS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
Point = tuple[float, float]


class Ink:
    """Dots at 2 by 4 to the cell. Whole shapes can be cut out again, so that near blocks hide far ones."""

    def __init__(self, w: int, h: int):
        self.w, self.h = w * 2, h * 4
        self.dots: dict[tuple[int, int], int] = {}

    def dot(self, x: float, y: float, color: int) -> None:
        x, y = round(x), round(y)
        if 0 <= x < self.w and 0 <= y < self.h:
            self.dots[x, y] = color

    def line(self, a: Point, b: Point, color: int, dash: int = 0, part: float = 1.0) -> None:
        n = max(1, round(max(abs(b[0] - a[0]), abs(b[1] - a[1]))))
        for i in range(int(n * part) + 1):
            if not dash or i // dash % 2 == 0:
                self.dot(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, color)

    def path(self, lines: Sequence[tuple[Point, Point]], color: int, part: float) -> Point | None:
        """Only the first share of a drawing, in the order it would be drawn. Returns where the pen is."""
        left = part * sum(hypot(b[0] - a[0], b[1] - a[1]) for a, b in lines)
        for a, b in lines:
            long = hypot(b[0] - a[0], b[1] - a[1]) or 1
            if left <= 0:
                break
            k = min(1.0, left / long)
            self.line(a, b, color, part=k)
            left -= long
            if left <= 0:
                return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
        return None

    def spans(self, corners: Sequence[Point]):
        """(row, first dot, last dot) of a convex shape."""
        for y in range(int(min(p[1] for p in corners)), int(max(p[1] for p in corners)) + 1):
            cuts = []
            for a, b in zip(corners, [*corners[1:], corners[0]], strict=True):
                if (a[1] <= y) != (b[1] <= y):
                    cuts.append(a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]))
            if len(cuts) >= 2:
                yield y, round(min(cuts)), round(max(cuts))

    def cut(self, corners: Sequence[Point]) -> None:
        for y, x0, x1 in self.spans(corners):
            for x in range(x0, x1 + 1):
                self.dots.pop((x, y), None)

    def hatch(self, corners: Sequence[Point], color: int, gap: int, slope: int, part: float = 1.0) -> None:
        rows = list(self.spans(corners))
        for y, x0, x1 in rows[: int(len(rows) * part) + 1]:
            for x in range(x0, x1 + 1):
                if (x + slope * y) % gap == 0:
                    self.dot(x, y, color)

    def put(self, c: Canvas, x: int, y: int) -> None:
        found: dict[tuple[int, int], list] = {}
        for (dx, dy), color in self.dots.items():
            cell = found.setdefault((dx // 2, dy // 4), [0, {}])
            cell[0] |= DOTS[dy % 4][dx % 2]
            cell[1][color] = cell[1].get(color, 0) + (3 if color == RED else 1)
        for (cx, cy), (bits, colors) in found.items():
            if 0 <= x + cx < c.w and 0 <= y + cy < c.h and c.ch[(y + cy) * c.w + x + cx] == " ":
                c.text(x + cx, y + cy, chr(0x2800 + bits), max(colors, key=colors.get))


class Board:
    """The projection: (a, b) lie on the ground, z goes up."""

    def __init__(self, w: int, h: int, tall: float):
        # The plate is 10 by 7; a whole drawing needs 17 * cos wide and 17 * sin + tall high.
        self.k = min((w - 6) / (17 * 0.866), (h - 6) / (17 * 0.5 + tall))
        self.x = w / 2 - (10 - 7) * 0.866 * self.k / 2
        self.y = h - 4 - 17 * 0.5 * self.k

    def __call__(self, a: float, b: float, z: float = 0) -> Point:
        return self.x + (a - b) * 0.866 * self.k, self.y + (a + b) * 0.5 * self.k - z * self.k


def draw(c: Canvas, f: Floor) -> None:
    c.clear(T.bg)
    roomy = c.w >= 130 and c.h >= 36
    m = 3 if roomy else 1
    margin = 34 if roomy else 23
    foot = c.h - (8 if roomy else 6)
    top = 1 if roomy else 0
    end = right(c, c.w - m, top, "  ".join(w for w in ("demo" if f.s.mock else "", f.replay) if w), T.damage_text)
    c.text(m, top, f.s.name.replace("-", " ").capitalize(), T.text, attr=BOLD)
    c.text(m + cells(f.s.name) + 3, top, fit(f.s.summary, end - m - cells(f.s.name) - 6), T.dim, attr=ITALIC)
    ink = Ink(c.w, foot - top - 1)
    board = Board((c.w - 2 * margin) * 2, ink.h, 5.4)
    board.x += margin * 2
    anchors = _drawing(ink, board, f)
    _labels(c, ink, m, top + 2, foot, margin, f, anchors, top + 1)
    ink.put(c, 0, top + 1)
    _hands(c, m, foot + (1 if roomy else 0), f, roomy)
    _plate(c, m, foot + (1 if roomy else 0), f, roomy)
    draw_rules(c, m, c.h - 1, c.w // 2, f, T)


def moving(f: Floor) -> bool:
    return not f.s.finished or f.now < f.s.busy_until


# --- the drawing ------------------------------------------------------------------------------------


def _seats(n: int) -> list[tuple[float, float, float, float]]:
    """Where the blocks stand on the 10 by 7 plate, far ones first: (a, b, size along a, size along b)."""
    if n <= 3:
        return [(0.8 + i * 3.0, 1.8, 2.3, 3.4) for i in range(n)]
    back = (n + 1) // 2
    front = n - back
    out = [(0.7 + i * (8.8 / back), 0.7, 8.8 / back - 0.7, 2.4) for i in range(back)]
    return out + [(0.7 + i * (8.8 / front), 3.9, 8.8 / front - 0.7, 2.4) for i in range(front)]


def _box(p: Board, a: float, b: float, da: float, db: float, z: float, h: float) -> dict[str, list[Point]]:
    top = [p(a, b, z + h), p(a + da, b, z + h), p(a + da, b + db, z + h), p(a, b + db, z + h)]
    left = [p(a, b + db, z + h), p(a + da, b + db, z + h), p(a + da, b + db, z), p(a, b + db, z)]
    side = [p(a + da, b, z + h), p(a + da, b + db, z + h), p(a + da, b + db, z), p(a + da, b, z)]
    return {"top": top, "left": left, "side": side}


def _edges(box: dict[str, list[Point]]) -> list[tuple[Point, Point]]:
    top, left, side = box["top"], box["left"], box["side"]
    return [(left[3], left[2]), (left[2], side[3]), (left[3], left[0]), (left[2], left[1]), (side[3], side[0]),
            (top[3], top[2]), (top[2], top[1]), (top[1], top[0]), (top[0], top[3])]  # fmt: skip


def _drawing(ink: Ink, p: Board, f: Floor) -> dict[str, Point]:
    """Draws everything back to front and returns the point of each part that its label is tied to."""
    now, anchors = f.now, {}
    base, parts = f.s.parts.get(FOUNDATION), f.s.between()
    plate = _box(p, 0, 0, 10, 7, 0, 0.35)
    if base:
        _block(ink, plate, base, f, thin=True)
        anchors[FOUNDATION] = plate["left"][3]
    tallest = 0.0
    seats = _seats(len(parts))
    for part, (a, b, da, db) in sorted(zip(parts, seats, strict=True), key=lambda ps: ps[1][0] + ps[1][1] * 1.5):
        h = 1.5 + 1.5 * noise(seed(part), 3)
        tallest = max(tallest, h)
        box = _box(p, a, b, da, db, 0.35, h)
        _block(ink, box, part, f)
        x = sum(q[0] for q in box["top"]) / 4
        anchors[part.id] = (x, sum(q[1] for q in box["top"]) / 4)
        _pencil(ink, box, part, f)
    if roof := f.s.parts.get(ASSEMBLY):
        joined = roof.joined(now)
        lift = 1.9 * (1 - ease(((joined or 0) - 0.3) / 1.8)) if joined is not None else 1.9
        z = 0.35 + tallest + lift + 0.06 * sin(now * 0.9) * (joined is None)
        frame = _box(p, 0, 0, 10, 7, z, 0.3)
        if roof.level(now) > 0.02:
            _block(ink, frame, roof, f, glass=True)
            _pencil(ink, frame, roof, f)
        else:
            for a, b in _edges(frame):
                ink.line(a, b, mix(T.line, T.bg, 0.2), dash=3)
        for a, b in ((0, 7), (10, 7), (10, 0)):  # where it will come down
            ink.line(p(a, b, 0.35), p(a, b, z), T.line if joined is None else T.dim, dash=0 if joined and joined > 2 else 2)
        anchors[ASSEMBLY] = frame["top"][1]
    return anchors


def _block(ink: Ink, box: dict, part: Part, f: Floor, thin: bool = False, glass: bool = False) -> None:
    now, level, joined = f.now, part.level(f.now), part.joined(f.now)
    main = builder_ink(part, T)[0]
    if not glass:
        ink.cut([box["top"][0], box["top"][1], box["side"][3], box["left"][2], box["left"][3], box["top"][3]])
    if level < 0.99:  # construction lines first
        for a, b in _edges(box):
            ink.line(a, b, T.line, dash=3 if level < 0.02 else 2)
    if level > 0.02:
        pen = ink.path(_edges(box), main if joined is not None or f.chosen == part.id else T.text, level)
        if pen and part.status(now) in (S.BUILDING, S.CONTRACT, S.BOUNCED, S.DUELING):
            for k in range(9):  # the pen itself
                ink.dot(pen[0] + k * 0.7, pen[1] - k * 1.3, main)
                ink.dot(pen[0] + k * 0.7 + 1, pen[1] - k * 1.3, main)
    if joined is not None:
        done = ease(joined / 1.6)
        ink.hatch(box["side"], main, 3 if not glass else 7, 1, done)
        if not glass:
            ink.hatch(box["left"], mix(main, T.bg, 0.35), 6, -1, done)
        if thin:
            ink.hatch(box["top"], mix(T.line, T.bg, 0.35), 9, 1, done)


def _pencil(ink: Ink, box: dict, part: Part, f: Floor) -> None:
    """The rival's marks: short jabs while it looks for a flaw, a circle once it has one."""
    now, key = f.now, seed(part)
    corners = [*box["top"], *box["left"]]
    x0, x1 = min(q[0] for q in corners), max(max(q[0] for q in corners), max(q[0] for q in box["side"]))
    y0, y1 = min(q[1] for q in corners), max(q[1] for q in corners)
    open_flaw = part.broken(now)
    if not open_flaw and (blow := part.under_attack(now)):
        if ago(blow, now) is None:
            flight, landed = strikes(blow, now)
            n = int((now - blow.at) / 1.35)
            for i in range(max(0, n - 3), n + 1):
                hx, hy = x0 + (x1 - x0) * (0.2 + 0.6 * noise(key, i, 51)), y0 + (y1 - y0) * (0.2 + 0.6 * noise(key, i, 52))
                reach = min(1.0, (flight or 1.0) * 1.2) if i == n else 1.0
                ink.line((hx + 13, hy - 13), (hx, hy), RED, part=reach)
                if reach >= 1:
                    ink.line((hx, hy), (hx + 5, hy - 1), RED)
                    ink.line((hx, hy), (hx + 1, hy - 5), RED)
    elif blow := open_flaw:
        drawn = min(1.0, (now - blow.judged) / 0.7)
        mended = part.repaired(now)
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * 0.62, (y1 - y0) * 0.62
        steps = 260
        for i in range(int(steps * drawn)):
            if mended > 0.3 and i % 3 == 0:
                continue  # half rubbed out
            turn = -0.6 + 2 * pi * 1.12 * i / steps
            wobble = 1 + 0.05 * sin(turn * 3 + key) + 0.05 * i / steps
            for thick in (0, 1):
                ink.dot(cx + (rx * wobble + thick) * cos(turn), cy + (ry * wobble + thick) * sin(turn), RED)


# --- the words around it ----------------------------------------------------------------------------


def _labels(c: Canvas, ink: Ink, m: int, y: int, foot: int, margin: int, f: Floor, anchors: dict, top: int) -> None:
    """Every part has its caption in the margin nearest to it, tied to it by a thin line."""
    sides: dict[bool, list[tuple[float, Part]]] = {True: [], False: []}
    middle = ink.w / 2
    for part in f.s.parts.values():
        if part.id in anchors:
            sides[anchors[part.id][0] < middle if part.id != ASSEMBLY else False].append((anchors[part.id][1], part))
    while len(sides[True]) > len(sides[False]) + 1:
        near = max(sides[True], key=lambda q: anchors[q[1].id][0])
        sides[True].remove(near)
        sides[False].append(near)
    while len(sides[False]) > len(sides[True]) + 1:
        near = min((q for q in sides[False] if q[1].id != ASSEMBLY), key=lambda q: anchors[q[1].id][0], default=None)
        if near is None:
            break
        sides[False].remove(near)
        sides[True].append(near)
    w = margin - m - 1
    for on_left, found in sides.items():
        found.sort(key=lambda q: q[0])
        space = (foot - y) // max(1, len(found))
        for i, (_, part) in enumerate(found):
            x, row = (m if on_left else c.w - margin + 1), y + i * space + (space - 4) // 2
            _label(c, x, row, w, max(2, space - 1), part, f)
            ax, ay = anchors[part.id]
            start = ((x + w) * 2 - 1, (row - top) * 4 + 2) if on_left else (x * 2 - 3, (row - top) * 4 + 2)
            knee = (ax + (-10 if on_left else 10), start[1])
            tone = T.line if part.status(f.now) is S.PENDING else mix(T.line, T.dim, 0.5)
            edge = (m + min(w, cells(part.title)) + 1) * 2 if on_left else start[0]
            ink.line((edge, start[1]), knee, tone, dash=1)
            ink.line(knee, (ax, ay), tone, dash=1)
            for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1), (-1, 0), (0, -1)):
                ink.dot(ax + dx, ay + dy, tone)


def _label(c: Canvas, x: int, y: int, w: int, rows: int, part: Part, f: Floor) -> None:
    now, status = f.now, part.status(f.now)
    chosen = f.chosen == part.id
    c.text(x, y, fit(part.title, w), T.dim if status is S.PENDING and not chosen else T.text, attr=BOLD | (4 if chosen else 0))
    c.text(x, y + 1, fit(caption(f, part), w), status_ink(part, now, T))
    if broken := part.broken(now):
        age = now - broken.judged
        left = max(0, int((age - 0.6) * 60))
        for i, line in enumerate(wrap(broken.what, w, max(1, rows - 2))):  # written with the red pencil
            c.text(x, y + 2 + i, line[:left], RED, attr=ITALIC)
            left = max(0, left - len(line))
    elif status is S.PENDING and rows > 3:
        for i, line in enumerate(wrap(part.blurb, w, min(2, rows - 2))):
            c.text(x, y + 2 + i, line, mix(T.dim, T.bg, 0.25), attr=ITALIC)
    elif part.builder and rows > 2 and status is not S.PENDING:
        lines = f"{part.files} files" + (f", {part.lines[0]} lines" if part.lines[0] else "") if part.files else ""
        end = c.text(x, y + 2, f"{GLYPHS[part.builder]} {NAMES[part.builder]}", builder_ink(part, T)[0])
        if lines and end - x + 2 + len(lines) <= w:
            c.text(end + 2, y + 2, lines, T.dim)


def _hands(c: Canvas, m: int, y: int, f: Floor, roomy: bool) -> None:
    """Who is at the board, one line each."""
    w = c.w - 2 * m - (46 if roomy else 34)
    for i, agent in enumerate(f.s.agents.values()):
        x = c.text(m, y + i, f"{GLYPHS[agent.id]} {NAMES[agent.id]}", T.agents[agent.id][0], attr=BOLD)
        x = c.text(x + 1, y + i, agent.model, T.dim) + 2
        x = max(x, m + 20)
        if agent.id in f.s.rests:
            words, ink = resting(agent.id, f), T.damage_text
        elif busy := f.s.doing(agent.id, f.now):
            part, step = busy
            verb = {S.GAUNTLET: "looks for a flaw in", S.BOUNCED: "corrects", S.DUELING: "duels over", S.TRIAGE: "judges"}
            words, ink = f"{verb.get(step.status, 'draws')} {part.title}", T.text
            if agent.line and roomy:
                words += f"   {agent.line}"
        else:
            words, ink = score(agent.id, f) or "free", T.dim
        c.text(x, y + i, fit(words, w - (x - m)), ink)
    if roomy:
        draw_ticker(c, m, y + len(f.s.agents) + 1, w, 2, f, T)


def _plate(c: Canvas, m: int, y: int, f: Floor, roomy: bool) -> None:
    """The title block that every technical drawing has in its corner."""
    w, h = (42, 5) if roomy else (30, 4)
    x = c.w - m - w
    c.text(x, y, "┌" + "─" * (w - 2) + "┐", T.dim)
    for i in range(1, h - 1):
        c.text(x, y + i, "│" + " " * (w - 2) + "│", T.dim)
    c.text(x, y + h - 1, "└" + "─" * (w - 2) + "┘", T.dim)
    joined, total = f.s.counts(f.now)
    c.text(x + 2, y + 1, fit(f.s.name, w - 14), T.text, attr=BOLD)
    right(c, x + w - 2, y + 1, f.clock, T.text)
    c.text(x + 2, y + 2, f"{joined} of {total} parts joined", T.dim)
    if roomy:
        broke = sum(f.s.breaks_by.values())
        c.text(x + 2, y + 3, f"{broke} correction{'s' if broke != 1 else ''} so far" if broke else "no corrections so far", T.dim)


__all__ = ["draw", "moving"]
