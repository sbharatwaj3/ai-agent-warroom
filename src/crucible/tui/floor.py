"""The factory floor as a screen: the room, the duel that sometimes fills it, and one part under the magnifying glass."""

from __future__ import annotations

from rich.style import Style
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import Input

from crucible.contracts import ArenaMode

from . import floor_colosseum, floor_studio, floor_tribunal, floor_warroom
from .arena_canvas import BOLD, Canvas, CanvasView
from .build_state import Part, tests
from .build_story import FLOOR_HELP, KEY_HELP, RULES_HELP
from .duel_panel import draw_duel
from .factory_canvas import Floor, caption, status_ink
from .launch_gate import BuildStrip
from .screens import Animated, PageScreen, StageView, hexes
from .stages import MODE_NAMES
from .text import fit, wrap
from .theme import GLYPHS, NAMES, THEMES, Theme
from .widgets import KeyLine, WhisperBar, right

FLOORS = {
    ArenaMode.WARROOM: floor_warroom, ArenaMode.TRIBUNAL: floor_tribunal,
    ArenaMode.COLOSSEUM: floor_colosseum, ArenaMode.STUDIO: floor_studio,
}  # fmt: skip


def panel_width(w: int) -> int:
    return min(62, w - 24)


def draw_part(c: Canvas, part: Part, f: Floor, t: Theme) -> None:
    """Everything about one part, over the right half of the room."""
    w = panel_width(c.w)
    x, h = c.w - w, c.h
    c.fill(x - 1, 0, 1, h, t.bg)
    c.fill(x, 0, w, h, t.raised)
    for py in range(h * 2):
        c.px(x, py, t.accent)
    x, w, y = x + 3, w - 5, 1
    c.text(x, y, fit(part.title, w), t.accent, attr=BOLD)
    c.text(x, y + 1, fit(caption(f, part), w), status_ink(part, f.now, t))
    y += 3
    for line in wrap(part.blurb, w, 3):
        c.text(x, y, line, t.text)
        y += 1
    if part.builder:
        words = f"{GLYPHS[part.builder]} {NAMES[part.builder]} {'won the duel for it' if part.duel and part.duel.winner else 'builds it'}"
        y += 1
        c.text(x, y, words, t.agents[part.builder][0])
        y += 1
    if part.checks:
        y += 1
        c.text(x, y, "It has to hold that", t.dim)
        y += 1
        for check in part.checks:
            for n, line in enumerate(wrap(check, w - 2, 2)):
                if y < h - 1:
                    c.text(x, y, "·" if n == 0 else " ", t.accent)
                    c.text(x + 2, y, line, t.text)
                    y += 1
    seen = [b for b in part.blows if b.judged is not None and b.judged <= f.now]
    if seen and y < h - 3:
        y += 1
        c.text(x, y, "Attacks", t.dim)
        y += 1
        for blow in seen:
            if y >= h - 1:
                break
            who = NAMES[blow.agent] if blow.agent else "Our own check"
            c.text(x, y, "✗" if blow.broke else "✓", t.damage_text if blow.broke else t.accent, attr=BOLD)
            said = f"{who} broke it: {blow.what}" if blow.broke else f"{who} could not break it, {tests(blow.tests)}"
            for line in wrap(said, w - 2, 3):
                if y < h - 1:
                    c.text(x + 2, y, line, t.text)
                    y += 1
            for line in blow.excerpt.splitlines()[-3:] if blow.broke else ():
                if y < h - 1 and line.strip():
                    c.text(x + 2, y, fit(" ".join(line.split()), w - 2), t.dim)
                    y += 1
    if part.edited and y < h - 3:
        y += 1
        c.text(x, y, "Files", t.dim)
        for name in list(dict.fromkeys(p for at, p in reversed(part.edited) if at <= f.now)):
            y += 1
            if y >= h - 1:
                break
            c.text(x, y, fit(name, w), t.dim)
    right(c, x + w, 1, "Esc closes", t.dim)


class FloorView(CanvasView):
    SMALLEST = (80, 18)

    def paint(self, canvas: Canvas) -> None:
        f, t = self.app.floor(), THEMES[self.app.mode]
        screen: FloorScreen = self.screen
        f.chosen = screen.chosen
        if (duel := f.s.duelling(f.now)) and screen.show_duel and not screen.chosen:
            draw_duel(canvas, duel, f, t)
        elif screen.chosen in f.s.parts and (left := canvas.w - panel_width(canvas.w)) >= 90:
            room = Canvas(left, canvas.h)  # there is space for both: the room moves over
            FLOORS[self.app.mode].draw(room, f)
            canvas.clear(t.bg)
            for y in range(canvas.h):
                canvas.paste(room, y, 0, left, 0, y)
        else:
            FLOORS[self.app.mode].draw(canvas, f)
        if part := f.s.parts.get(screen.chosen):
            draw_part(canvas, part, f, t)
        if f.s.fatal:
            StageView._stopped(canvas, f.s.fatal, t)


class FloorScreen(Animated):
    BINDINGS = [
        Binding("space", "freeze", show=False),
        Binding("slash", "rule", show=False),
        Binding("right,tab", "choose(1)", show=False),
        Binding("left,shift+tab", "choose(-1)", show=False),
        Binding("escape", "close", show=False),
        Binding("v", "duel", show=False),
        Binding("m", "mode", show=False),
        Binding("t", "log", show=False),
        Binding("question_mark", "help", show=False),
        Binding("b", "result", show=False),
        Binding("p", "pause", show=False),
        Binding("plus,equals_sign", "speed(1)", show=False),
        Binding("minus", "speed(-1)", show=False),
        Binding("h", "home", show=False),
        Binding("q", "app.quit", show=False),
    ]
    chosen = ""
    show_duel = True

    def compose(self) -> ComposeResult:
        self.strip = BuildStrip(id="strip")
        yield self.strip
        self.stage = FloorView(id="stage")
        yield self.stage
        yield WhisperBar("Type / to add a rule. It counts for everything unfinished; start with ! to begin those parts again.")
        yield KeyLine(id="keys")

    def picture(self) -> CanvasView:
        return self.stage

    def moving(self) -> bool:
        f = self.app.floor()
        return not self.app.frozen and not f.s.fatal and FLOORS[self.app.mode].moving(f)

    def frame(self) -> None:
        super().frame()
        self.strip.redraw()
        self.query_one("#whisper").display = self._can_steer()
        self.show_keys()
        self.app.maybe_debrief()

    def restage(self) -> None:
        super().restage()
        self.tick()

    def _can_steer(self) -> bool:
        s = self.app.floor().s
        return self.app.replay is None and not s.finished and s.debrief is None

    def keys(self) -> list[tuple[str, str]]:
        if isinstance(self.focused, WhisperBar):
            if self.focused.value.lstrip().startswith("!"):
                return [("", "Enter starts the unfinished parts again with this"), ("Esc", "back")]
            return [("Enter", "counts for everything unfinished"), ("!", "in front starts it again"), ("Esc", "back")]
        f, app = self.app.floor(), self.app
        out = [("Esc", "close")] if self.chosen else []
        out += [("/", "add a rule")] if self._can_steer() else []
        if app.replay:
            out += [("p", "resume" if app.replay.paused else "pause"), ("+ −", "speed")]
        elif not f.s.finished:
            out.append(("space", "go on" if app.frozen else "freeze"))
        roomy = app.size.width >= 130
        out.append(("← →", "look at a part" if roomy else "parts"))
        if f.s.duelling(f.now):
            out.append(("v", "whole floor" if self.show_duel else "the duel"))
        out += [("m", f"room: {MODE_NAMES[app.mode].lower()}" if roomy else "room"), ("t", "log"), ("?", "help")]
        if f.s.debrief:
            out.append(("b", "the result"))
        return [*out, *([("h", "home")] if app.can_go_home else []), ("q", "quit")]

    def check_action(self, action: str, parameters: tuple) -> bool:
        if action == "rule":
            return self._can_steer()
        if action in ("pause", "speed"):
            return self.app.replay is not None
        if action == "result":
            return self.app.floor().s.debrief is not None
        return self.app.can_go_home if action == "home" else True

    def on_descendant_focus(self) -> None:
        self.show_keys()

    def on_descendant_blur(self) -> None:
        self.call_after_refresh(self.show_keys)

    def on_input_changed(self) -> None:
        self.show_keys()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        order = WhisperBar.parse(event.value)
        event.input.value = ""
        self.set_focus(None)
        if order:
            self.app.run_worker(self._send(*order), exit_on_error=False)

    async def _send(self, text: str, hard: bool) -> None:
        if self.app.frozen:
            self.app.freeze()
        try:
            await self.app.session.inject_directive(text, hard)
            self.app.notify("Your rule is in. " + ("Unfinished parts start again with it." if hard else "It counts for everything unfinished."), markup=False)
        except Exception as error:
            self.app.notify(f"“{text}” was not sent: {error}", severity="error", markup=False)

    def action_rule(self) -> None:
        self.query_one("#whisper").focus()

    def action_freeze(self) -> None:
        if self.app.replay:
            self.action_pause()
        elif not self.app.floor().s.finished:
            self.app.freeze()

    def action_choose(self, by: int) -> None:
        ids = [p.id for column in self.app.floor().s.columns() for p in column]
        if ids:
            at = ids.index(self.chosen) + by if self.chosen in ids else (0 if by > 0 else -1)
            self.chosen = ids[at % len(ids)]
        self.tick()

    def action_close(self) -> None:
        self.chosen = ""
        self.tick()

    def action_duel(self) -> None:
        self.show_duel = not self.show_duel
        self.tick()

    def action_mode(self) -> None:
        self.app.next_mode()

    def action_log(self) -> None:
        self.app.push_screen(LogScreen())

    def action_help(self) -> None:
        self.app.push_screen(FloorHelp())

    def action_result(self) -> None:
        self.app.show_debrief()

    def action_pause(self) -> None:
        self.app.replay.toggle_pause()
        self.tick()

    def action_speed(self, step: int) -> None:
        self.app.replay.set_speed(self.app.replay.speed + step)
        self.tick()

    async def action_home(self) -> None:
        self.app.run_worker(self.app.go_home(), exit_on_error=False)


class FloorHelp(PageScreen):
    BINDINGS = [Binding("question_mark", "app.pop_screen", show=False)]

    def words(self) -> Text:
        t = self.palette
        ink, lit, bold = Style(color=hexes(t.text)), Style(color=hexes(t.accent)), Style(bold=True)
        out = Text().append("What am I looking at?\n\n", lit + bold).append(FLOOR_HELP[self.app.mode] + "\n\n", ink)
        for title, rows, wide in (("How a build works", RULES_HELP, 22), ("Keys", KEY_HELP, 14)):
            out.append(f"{title}\n", lit + bold)
            for name, what in rows:
                out.append(f"{name:<{wide}}", ink + bold)
                pad = "\n" + " " * wide
                out.append(pad.join(wrap(what, 90 - wide, 4)) + "\n", ink)
            out.append("\n")
        return out


class LogScreen(PageScreen):
    """Every file, test run, break and join, oldest first."""

    BINDINGS = [Binding("t", "app.pop_screen", show=False)]

    def words(self) -> Text:
        t, out = self.palette, Text()
        out.append("What happened so far\n\n", Style(color=hexes(t.accent), bold=True))
        for tick in self.app.floor().s.ticks:
            who = NAMES[tick.agent] if tick.agent else ""
            out.append(f"{who:<9}", Style(color=hexes(t.agents[tick.agent][0] if tick.agent else t.dim), bold=True))
            out.append(f"{tick.part}: " if tick.part else "", Style(color=hexes(t.dim)))
            out.append(tick.text + "\n", Style(color=hexes(t.damage_text if tick.good is False else t.text)))
        return out


