"""The arena itself and the plain reading rooms beside it."""

from __future__ import annotations

from rich.console import RenderableType
from rich.style import Style
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, Static

from crucible.contracts import MODE_RULES, ArenaMode, RoundKind

from .arena_canvas import BOLD, Canvas, CanvasView
from .stages import MODE_NAMES, STAGES
from .state import ArenaState
from .text import wrap
from .theme import NAMES, THEMES
from .transcript import transcript
from .widgets import KeyLine, WhisperBar, centre

FPS = 15


def hexes(color: int) -> str:
    return f"#{color:06x}"


class ModeScreen(Screen):
    """A screen dressed in the active mode, with a line of the keys that work right now."""

    AUTO_FOCUS = ""

    def keys(self) -> list[tuple[str, str]]:
        raise NotImplementedError

    @property
    def palette(self):
        return THEMES[self.app.mode]

    def on_mount(self) -> None:
        self.restage()

    def restage(self) -> None:
        for mode in ArenaMode:
            self.set_class(mode is self.app.mode, mode.value)
        self.show_keys()

    def show_keys(self) -> None:
        self.query_one("#keys", KeyLine).show(self.keys(), hexes(self.palette.accent), hexes(self.palette.dim))

    def tick(self) -> None:
        """Nothing moves on a page of text."""


class Animated(ModeScreen):
    """Runs a frame timer only while its picture moves, and looks once a second otherwise."""

    animating = False
    _fast = _slow = None  # the timers exist once the screen is mounted

    def on_mount(self) -> None:
        super().on_mount()
        self._fast = self.set_interval(1 / FPS, self.tick, pause=True)
        self._slow = self.set_interval(1.0, self.tick)
        self.call_after_refresh(self.wake)

    def picture(self) -> CanvasView:
        raise NotImplementedError

    def moving(self) -> bool:
        raise NotImplementedError

    def tick(self) -> None:
        if self._fast:
            self.frame()

    def frame(self) -> None:
        self.picture().redraw()
        self.animating = not self.app.still and self.moving()
        if self.animating:
            self._fast.resume()
        else:
            self._fast.pause()

    def wake(self) -> None:
        """Something changed: draw on the next frame, or at once when there are no frames."""
        if self._fast is None:
            return
        if self.app.still:
            self.tick()
        elif not self.animating:
            self._fast.resume()

    def on_screen_suspend(self) -> None:
        if self._fast is None:
            return
        self._fast.pause()
        self._slow.pause()
        self.animating = False

    def on_screen_resume(self) -> None:
        if self._slow:
            self._slow.resume()
            self.wake()


class StageView(CanvasView):
    """The stage of the active mode."""

    def paint(self, canvas: Canvas) -> None:
        view, theme = self.app.view(), THEMES[self.app.mode]
        if canvas.w < 80 or canvas.h < 18:
            canvas.clear(theme.bg)
            centre(canvas, 0, canvas.w, canvas.h // 2, "This needs a window of 100 by 30", theme.text)
            return
        try:
            STAGES[self.app.mode].draw(canvas, view)
        except Exception as error:  # a drawing bug must not end a ten-minute run
            self.log.error(f"cannot draw {self.app.mode.value}: {error!r}")
            canvas.clear(theme.bg)
            words = "This moment could not be drawn. The run goes on; m shows it another way."
            centre(canvas, 0, canvas.w, canvas.h // 2, words, theme.text)
        if view.s.fatal:
            self._stopped(canvas, view.s.fatal, theme)

    @staticmethod
    def _stopped(c: Canvas, message: str, theme) -> None:
        lines = wrap(message, min(84, c.w - 12), 6)
        y = (c.h - len(lines) - 4) // 2
        c.fill(0, y, c.w, len(lines) + 4, theme.raised)
        centre(c, 0, c.w, y + 1, "The run stopped", theme.damage_text, attr=BOLD)
        for i, line in enumerate(lines):
            centre(c, 0, c.w, y + 2 + i, line, theme.text)


class ArenaScreen(Animated):
    BINDINGS = [
        Binding("slash", "whisper", show=False),
        Binding("m", "mode", show=False),
        Binding("g", "graveyard", show=False),
        Binding("t", "transcript", show=False),
        Binding("b", "blueprint", show=False),
        Binding("p", "pause", show=False),
        Binding("plus,equals_sign", "speed(1)", show=False),
        Binding("minus", "speed(-1)", show=False),
        Binding("n", "next_round", show=False),
        Binding("q", "app.quit", show=False),
    ]

    def compose(self) -> ComposeResult:
        self.stage = StageView(id="stage")
        yield self.stage
        yield WhisperBar()
        yield KeyLine(id="keys")

    def picture(self) -> CanvasView:
        return self.stage

    def moving(self) -> bool:
        view = self.app.view()
        return not view.s.fatal and STAGES[self.app.mode].moving(view)

    def frame(self) -> None:
        super().frame()
        self.query_one("#whisper").display = self._can_whisper()
        self.show_keys()

    def restage(self) -> None:
        super().restage()
        self.tick()

    def _can_whisper(self) -> bool:
        return self.app.replay is None and not self.app.state.finished

    def keys(self) -> list[tuple[str, str]]:
        if isinstance(self.focused, WhisperBar):
            return [("Enter", "ask from the next round"), ("!text", "restart this round with it"), ("Esc", "back")]
        app = self.app
        out = [("/", "whisper")] if self._can_whisper() else []
        if app.replay:
            out += [("p", "resume" if app.replay.paused else "pause"), ("+ −", "speed"), ("n", "next round")]
        if app.state.unmasked:
            out.append(("b", "blueprint"))
        out.append(("m", f"mode: {MODE_NAMES[app.mode].lower()}"))
        if dead := len(app.state.graveyard()):
            out.append(("g", f"graveyard {dead}"))
        return [*out, ("t", "transcript"), ("q", "quit")]

    def check_action(self, action: str, parameters: tuple) -> bool:
        if action == "whisper":
            return self._can_whisper()
        if action in ("pause", "speed", "next_round"):
            return self.app.replay is not None
        if action == "graveyard":
            return bool(self.app.state.graveyard())
        if action == "blueprint":
            return self.app.state.unmasked is not None
        return True

    def on_descendant_focus(self) -> None:
        self.show_keys()

    def on_descendant_blur(self) -> None:
        self.call_after_refresh(self.show_keys)

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        order = WhisperBar.parse(event.value)
        event.input.value = ""
        if order:
            self.run_worker(self._send(*order), exit_on_error=False)

    async def _send(self, text: str, hard: bool) -> None:
        try:
            await self.app.session.inject_directive(text, hard)
        except Exception as error:  # losing the words silently would be worse
            self.app.notify(f"“{text}” was not sent: {error}", severity="error", markup=False)

    def action_whisper(self) -> None:
        self.query_one("#whisper").focus()

    def action_mode(self) -> None:
        modes = list(ArenaMode)
        self.app.set_mode(modes[(modes.index(self.app.mode) + 1) % len(modes)])

    def action_graveyard(self) -> None:
        self.app.push_screen(GraveyardScreen(self.app.state))

    def action_transcript(self) -> None:
        self.app.push_screen(TranscriptScreen())

    def action_blueprint(self) -> None:
        self.app.show_reveal(again=True)

    def action_pause(self) -> None:
        self.app.replay.toggle_pause()
        self.tick()

    def action_speed(self, step: int) -> None:
        self.app.replay.set_speed(self.app.replay.speed + step)
        self.tick()

    def action_next_round(self) -> None:
        kinds = [k for k in RoundKind if k is not RoundKind.CROSS_EXAM or MODE_RULES[self.app.session.mode].cross_exam]
        kind = self.app.state.round_kind
        after = kinds.index(kind) + 1 if kind in kinds else 0
        if after < len(kinds):
            self.app.replay.jump_to_round(kinds[after])


class PageScreen(ModeScreen):
    """A page of text to scroll through."""

    BINDINGS = [
        Binding("escape", "app.pop_screen", show=False),
        Binding("q", "app.quit", show=False),
    ]

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="page"):
            yield Static(id="words")
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one("#words", Static).update(self.words())
        self.query_one(VerticalScroll).focus()

    def words(self) -> RenderableType:
        raise NotImplementedError

    def keys(self) -> list[tuple[str, str]]:
        return [("↑ ↓", "scroll"), ("Esc", "back"), ("q", "quit")]


class GraveyardScreen(PageScreen):
    """The ideas that died, what killed them, and (only after the unmask) who had written them."""

    BINDINGS = [Binding("g", "app.pop_screen", show=False)]

    def __init__(self, state: ArenaState):
        super().__init__()
        self.state = state

    def words(self) -> Text:
        t = self.palette
        ink, dim, red = (Style(color=hexes(k)) for k in (t.text, t.dim, t.damage_text))
        bold = Style(bold=True)
        out = Text().append("Graveyard\n\n", ink + bold)
        authors = (self.state.unmasked or {}).get("authors", {})
        for concept in self.state.graveyard():
            out.append(f"{concept.slot}  ", dim)
            out.append(concept.codename, ink + Style(bold=True, strike=True))
            if author := authors.get(concept.slot):
                out.append(f"   {_name(author)} wrote it", dim)
            out.append(f"\n{concept.one_liner}\n", dim)
            out.append(f"{concept.reason}\n", red + bold)
            for hit in (h for h in self.state.hits if h.slot == concept.slot):
                out.append(f"\n{NAMES.get(hit.agent, 'A rival')}, ", dim)
                out.append(f"{hit.tag.lower()}, {hit.severity.lower()}\n", red)
                out.append(f"{hit.argument}\n", ink)
                for url in hit.urls:
                    out.append(f"{url}\n", dim)
            out.append("\n\n")
        return out


def _name(agent: str) -> str:
    return next((words for key, words in NAMES.items() if key.value == agent), agent)


class TranscriptScreen(PageScreen):
    BINDINGS = [Binding("t", "app.pop_screen", show=False)]

    def words(self) -> RenderableType:
        return transcript(self.app.events, self.palette)

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one(VerticalScroll).scroll_end(animate=False)


class QuitScreen(ModalScreen):
    BINDINGS = [Binding("q", "stop", show=False), Binding("escape,n", "app.pop_screen", show=False)]

    def compose(self) -> ComposeResult:
        yield Static(id="quit")

    def on_mount(self) -> None:
        self._say("Stop the run?", "The three CLIs are ended. What has been said so far is saved.", True)

    def _say(self, head: str, body: str, ask: bool) -> None:
        t = THEMES[self.app.mode]
        key = Style(color=hexes(t.accent), bold=True)
        words = Text().append(f"{head}\n", Style(color=hexes(t.text), bold=True))
        words.append(f"{body}\n", Style(color=hexes(t.dim)))
        if ask:
            words.append("\nq", key).append(" stop and leave    ", Style(color=hexes(t.dim)))
            words.append("Esc", key).append(" keep watching", Style(color=hexes(t.dim)))
        self.query_one("#quit", Static).update(words)

    def tick(self) -> None:
        """A question does not move."""

    async def action_stop(self) -> None:
        self._say("Stopping", "Waiting for the three CLIs to end.", False)
        self.run_worker(self.app.leave(), exit_on_error=False)
