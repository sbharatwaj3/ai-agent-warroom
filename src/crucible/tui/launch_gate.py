"""Between the idea and the building: the plan as a drawing, and the one question only the user can answer."""

from __future__ import annotations

from math import cos, sin

from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import Input

from crucible.contracts import ASSEMBLY, FOUNDATION, GateDecision, PipelineEntryKind

from .arena_canvas import BOLD, ITALIC, Canvas, CanvasView, mix
from .build_state import Part
from .build_story import draw_strip
from .factory_canvas import Floor, route, supports
from .floor_studio import Ink
from .screens import Animated
from .state import ease
from .text import fit, wrap
from .theme import GLYPHS, NAMES, THEMES, Theme
from .widgets import KeyLine, WhisperBar, centre, right

DRAWN = 2.4  # seconds the plan takes to be drawn


def cost(f: Floor) -> str:
    low, high = f.s.calls
    calls = f"{low} to {high} calls" if high > low else f"{high} calls"
    return "Nothing is used: this is the demo." if f.s.mock else f"It takes {calls} to your models, on the plans you already have. Expect a quarter of an hour at the least."


class GateView(CanvasView):
    """The parts and what they stand on, and beside them the one that is selected."""

    SMALLEST = (80, 18)

    def paint(self, c: Canvas) -> None:
        f, t = self.app.floor(), THEMES[self.app.mode]
        screen: LaunchGateScreen = self.screen
        c.clear(t.bg)
        if f.s.planned_at is None:
            self._thinking(c, f, t)
            return
        roomy = c.w >= 130 and c.h >= 34
        m = 4 if roomy else 1
        y = 1 if roomy else 0
        head = "Your build is ready to start" if f.s.gate_open else "The plan"
        c.text(m, y, head, t.accent, attr=BOLD)
        right(c, c.w - m, y, "demo" if f.s.mock else "", t.accent)
        for line in wrap(f.s.summary, c.w - 2 * m, 2):
            y += 1
            c.text(m, y, line, t.text)
        y += 2 if roomy else 1
        side = 46 if roomy else 30
        foot = c.h - (8 if roomy else 6)
        self._graph(c, m, y, c.w - 2 * m - side - 3, foot - y, f, t, screen)
        part = f.s.parts.get(screen.chosen)
        if part:
            self._details(c, c.w - m - side, y, side, foot - y, part, f, t, part.id in screen.duels)
        self._terms(c, m, foot + 1, c.w - 2 * m, f, t, screen)

    def _thinking(self, c: Canvas, f: Floor, t: Theme) -> None:
        """Nothing to show yet, so the drawing instrument turns: a solid that folds into smaller ones."""
        now, h = f.now, c.h - 8
        ink = Ink(c.w, h)
        cx, cy, r = ink.w / 2, ink.h / 2, min(ink.h * 0.42, 60)
        who = [t.agents[a][0] for a in f.s.agents] or [t.accent]
        for shell in range(3):
            size, spin = r * (1 - shell * 0.3), now * (0.35 + shell * 0.22) * (-1 if shell % 2 else 1)
            corners = []
            for i in range(8):
                x, y, z = (1 if i & 1 else -1), (1 if i & 2 else -1), (1 if i & 4 else -1)
                x, z = x * cos(spin) - z * sin(spin), x * sin(spin) + z * cos(spin)
                y, z = y * cos(0.6) - z * sin(0.6), y * sin(0.6) + z * cos(0.6)
                corners.append((cx + x * size * 0.75, cy + y * size * 0.62))
            for i in range(8):
                for bit in (1, 2, 4):
                    if not i & bit:
                        ink.line(corners[i], corners[i | bit], who[shell % len(who)])
        ink.put(c, 0, 1)
        name = NAMES[f.s.architect] if f.s.architect else "A model"
        centre(c, 0, c.w, h + 2, f"{name} is splitting the project into parts", t.text, attr=BOLD)
        dots = "." * (1 + int(now * 2) % 3)
        centre(c, 0, c.w, h + 3, f"This takes a minute or two{dots:<3}", t.dim)
        line = next((a.line for a in f.s.agents.values() if a.line), "")
        centre(c, 0, c.w, h + 5, fit(line, c.w - 12), t.dim, attr=ITALIC)

    def _graph(self, c: Canvas, x: int, y: int, w: int, h: int, f: Floor, t: Theme, screen: LaunchGateScreen) -> None:
        columns = f.s.columns()
        gap = 6 if w > 90 else 3
        each = min(30, (w - gap * (len(columns) - 1)) // max(1, len(columns)))
        age = f.now - f.s.planned_at
        boxes = {}
        for i, column in enumerate(columns):
            high = min(5 if len(column) < 4 else 4 if len(column) < 6 else 3, max(2, h // len(column) - (1 if h // len(column) > 3 else 0)))
            space = max(0, min(2, (h - high * len(column)) // max(1, len(column))))
            top = y + (h - len(column) * (high + space) + space) // 2
            for k, part in enumerate(column):
                boxes[part.id] = (x + i * (each + gap), top + k * (high + space), each, high)
        for part in f.s.parts.values():  # what stands on what, drawn from left to right
            tx, ty, _, th = boxes[part.id]
            for d in supports(f, part):
                sx, sy, sw, sh = boxes[d]
                near = screen.chosen in (part.id, d)
                lane = (y + h) * 2 - 2 if tx - sx - sw > gap + 2 else None
                path = route((sx + sw, (sy + sh // 2) * 2), (tx, (ty + th // 2) * 2 + (2 if lane else 0)), tx - 2, lane, 1)
                shown = len(path) * ease((age - 0.4 - 0.3 * (tx - x) / max(1, w) * 4) / 1.0)
                for px, py in path[: int(shown)]:
                    c.spark(px, py, t.accent if near else t.line)
        for i, (part_id, (bx, by, bw, bh)) in enumerate(boxes.items()):
            part = f.s.parts[part_id]
            k = ease((age - i * 0.12) / 0.6)
            if k <= 0:
                continue
            here, duel = part_id == screen.chosen, part_id in screen.duels
            ground = mix(t.bg, mix(t.raised, t.accent, 0.16) if here else t.raised, k)
            c.fill(bx, by, bw, bh, ground)
            edge = t.accent if here else t.agents.get(part.builder, (t.line,))[0]
            for py in range(by * 2, (by + bh) * 2):
                c.px(bx, py, mix(t.bg, edge, k))
            if duel:  # three edges for three builders
                for n, agent in enumerate(list(f.s.agents)[:3]):
                    for py in range(by * 2, (by + bh) * 2):
                        c.px(bx + n, py, t.agents[agent][0])
            tx = bx + (4 if duel else 2)
            row, room = by, bw - (tx - bx) - 1
            for line in wrap(part.title, room, 2 if bh > 3 else 1):
                c.text(tx, row, line, mix(ground, t.accent if here else t.text, k), attr=BOLD)
                row += 1
            who = "duel" if duel else f"{GLYPHS[part.builder]} {NAMES[part.builder]}" if part.builder else ""
            c.text(tx, row, fit(who, room), t.accent if duel else t.agents.get(part.builder, (t.dim,))[0])
            for n, line in enumerate(wrap(part.blurb, room, by + bh - row - 1) if room >= 14 else ()):
                c.text(tx, row + 1 + n, line, mix(ground, t.dim, k))

    def _details(self, c: Canvas, x: int, y: int, w: int, h: int, part: Part, f: Floor, t: Theme, duel: bool) -> None:
        end = y + h
        c.text(x, y, part.title, t.accent, attr=BOLD)
        row = y + 1
        for line in wrap(part.blurb, w, 3):
            c.text(x, row, line, t.text)
            row += 1
        row += 1
        if duel:
            c.text(x, row, fit("All models build it, the best one stays", w) if w > 40 else "All build it, one stays", t.accent)
        elif part.builder:
            to = c.text(x, row, f"{NAMES[part.builder]} builds it", t.agents[part.builder][0])
            if part.reviewer and part.id != FOUNDATION:
                c.text(to, row, fit(f", {NAMES[part.reviewer]} attacks it", w - (to - x)), t.dim)
        row += 1
        if part.high_risk and not duel:
            c.text(x, row, fit("A mistake here would hurt most. Worth a duel?", w), t.damage_text)
            row += 1
        if part.checks and row + 2 < end:
            row += 1
            c.text(x, row, "It has to hold that", t.dim)
            row += 1
            for check in part.checks:
                for n, line in enumerate(wrap(check, w - 2, 2)):
                    if row < end:
                        c.text(x, row, "· " if n == 0 else "  ", t.accent)
                        c.text(x + 2, row, line, t.text)
                        row += 1
        if part.files_owned and row + 2 < end:
            row += 1
            c.text(x, row, "Its files", t.dim)
            for name in part.files_owned[: end - row - 1]:
                row += 1
                c.text(x, row, fit(name, w), t.dim)

    def _terms(self, c: Canvas, m: int, y: int, w: int, f: Floor, t: Theme, screen: LaunchGateScreen) -> None:
        """What a yes means, in full: cost, place, what gets installed, and that model-written tests run here."""
        s = f.s
        place = f"It goes into a new folder: {s.repo}"
        if s.kind == PipelineEntryKind.FEAT.value:
            place = "Your own files stay as they are: the result is a new branch, which you can merge or throw away."
        lines = [(cost(f), t.text), (place, t.text)]
        if s.uncommitted:
            files = "One file you have not committed yet is" if s.uncommitted == 1 else f"{s.uncommitted} files you have not committed yet are"
            lines.append((f"{files} not part of it.", t.damage_text))
        if s.packages:
            lines.append((f"These packages will be downloaded: {', '.join(s.packages)}", t.damage_text))
        if not s.mock:
            lines.append(("The program and its tests are written by models and run on this computer.", t.dim))
        for rule in screen.rules[-2:]:
            lines.append((f"Your rule: {rule}", t.accent))
        for i, (words, ink) in enumerate(lines[: c.h - y]):
            c.text(m, y + i, fit(words, w), ink)


class BuildStrip(CanvasView):
    def paint(self, canvas: Canvas) -> None:
        draw_strip(canvas, self.app.floor(), THEMES[self.app.mode])


class LaunchGateScreen(Animated):
    BINDINGS = [
        Binding("enter", "go", show=False),
        Binding("d", "duel", show=False),
        Binding("slash,e", "rule", show=False),
        Binding("right,down,tab", "choose(1)", show=False),
        Binding("left,up,shift+tab", "choose(-1)", show=False),
        Binding("m", "mode", show=False),
        Binding("s,escape", "stop_here", show=False),
        Binding("q", "app.quit", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.chosen = ""
        self.duels: set[str] = set()
        self.rules: list[str] = []
        self._told = False

    def compose(self) -> ComposeResult:
        self.strip = BuildStrip(id="strip")
        yield self.strip
        self.view = GateView(id="stage")
        yield self.view
        yield WhisperBar("Type / to add a rule that every part has to follow, such as: no accounts, no server.")
        yield KeyLine(id="keys")

    def picture(self) -> CanvasView:
        return self.view

    @property
    def open(self) -> bool:
        return self.app.floor().s.gate_open and self.app.replay is None

    def moving(self) -> bool:
        s = self.app.floor().s
        return not self.app.frozen and (s.planned_at is None or self.app.now - s.planned_at < DRAWN + 1)

    def frame(self) -> None:
        s = self.app.floor().s
        if s.parts and self.chosen not in s.parts:
            risky = next((p.id for p in s.parts.values() if p.high_risk), "")
            self.chosen = risky or next((p.id for p in s.between()), next(iter(s.parts)))
        if s.parts and not self._told:
            self.duels, self._told = {p.id for p in s.parts.values() if p.is_duel}, True
        super().frame()
        self.strip.redraw()
        self.query_one("#whisper").display = self.open
        self.show_keys()

    def restage(self) -> None:
        super().restage()
        self.tick()

    def keys(self) -> list[tuple[str, str]]:
        if isinstance(self.focused, WhisperBar):
            return [("Enter", "add this rule"), ("Esc", "back")]
        s = self.app.floor().s
        if not self.open:
            return [("m", "another room"), ("q", "quit")] if s.planned_at is None or self.app.replay else [("q", "quit")]
        duel = [("d", "no duel" if self.chosen in self.duels else "make it a duel")] if self._can_duel() else []
        return [("Enter", "build it"), ("← →", "look at a part"), *duel, ("/", "add a rule"), ("s", "stop here"), ("q", "quit")]

    def _can_duel(self) -> bool:
        s = self.app.floor().s
        return self.chosen not in (FOUNDATION, ASSEMBLY, "") and len(s.agents) > 1

    def check_action(self, action: str, parameters: tuple) -> bool:
        if action in ("go", "rule", "stop_here"):
            return self.open
        return self.open and self._can_duel() if action == "duel" else True

    def action_choose(self, by: int) -> None:
        ids = [p.id for column in self.app.floor().s.columns() for p in column]
        if ids:
            self.chosen = ids[(ids.index(self.chosen) + by) % len(ids)] if self.chosen in ids else ids[0]
        self.tick()

    def action_duel(self) -> None:
        self.duels ^= {self.chosen}
        self.tick()

    def action_rule(self) -> None:
        self.query_one("#whisper").focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        words = event.value.strip().lstrip("!").strip()
        event.input.value = ""
        self.set_focus(None)
        if words:
            self.rules.append(words)
        self.tick()

    def action_mode(self) -> None:
        self.app.next_mode()

    def action_go(self) -> None:
        self._decide(True)

    def action_stop_here(self) -> None:
        self._decide(False)

    def _decide(self, yes: bool) -> None:
        decision = GateDecision(approved=yes, duels=sorted(self.duels), constraints=self.rules)
        self.app.run_worker(self.app.session.decide(decision), exit_on_error=False)

    def on_descendant_focus(self) -> None:
        self.show_keys()

    def on_descendant_blur(self) -> None:
        self.call_after_refresh(self.show_keys)


