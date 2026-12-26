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
from .story import KEY_HELP, MEANING, ROOM_HELP, draw_card, draw_prompt, draw_strip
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
    _fast = _slow = _due = None  # the timers exist once the screen is mounted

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
            if not self._due:  # a flood of events is one picture
                self._due = self.set_timer(0.1, self._draw_due)
        elif not self.animating:
            self._fast.resume()

    def _draw_due(self) -> None:
        self._due = None
        self.tick()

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

    SMALLEST = (80, 18)

    def paint(self, canvas: Canvas) -> None:
        view = self.app.view()
        over, theme = self.app.overlay, THEMES[self.app.mode]
        if over == "prompt":
            draw_prompt(canvas, view, theme)
            return
        STAGES[self.app.mode].draw(canvas, view)
        if over == "card":
            draw_card(canvas, view, theme, "Enter to go on" if self.app.holding else "Enter closes this")
        if view.s.fatal:
            self._stopped(canvas, view.s.fatal, THEMES[self.app.mode])

    @staticmethod
    def _stopped(c: Canvas, message: str, theme) -> None:
        lines = wrap(message, min(84, c.w - 12), 6)
        y = (c.h - len(lines) - 4) // 2
        c.fill(0, y, c.w, len(lines) + 4, theme.raised)
        centre(c, 0, c.w, y + 1, "The run stopped", theme.damage_text, attr=BOLD)
        for i, line in enumerate(lines):
            centre(c, 0, c.w, y + 2 + i, line, theme.text)


class Strip(CanvasView):
    """The two rows that explain, above every room."""

    def paint(self, canvas: Canvas) -> None:
        draw_strip(canvas, self.app.view(), THEMES[self.app.mode])


class ArenaScreen(Animated):
    BINDINGS = [
        Binding("enter", "go_on", show=False),
        Binding("space", "freeze", show=False),
        Binding("i", "prompt", show=False),
        Binding("c", "copy_prompt", show=False),
        Binding("question_mark", "help", show=False),
        Binding("h", "home", show=False),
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
        self.strip = Strip(id="strip")
        yield self.strip
        self.stage = StageView(id="stage")
        yield self.stage
        yield WhisperBar()
        yield KeyLine(id="keys")

    def picture(self) -> CanvasView:
        return self.stage

    def moving(self) -> bool:
        view = self.app.view()
        if self.app.frozen:
            return False
        return not view.s.fatal and (bool(self.app.overlay) or STAGES[self.app.mode].moving(view))

    def frame(self) -> None:
        super().frame()
        self.strip.redraw()
        self.query_one("#whisper").display = self._can_whisper()
        self.show_keys()

    def restage(self) -> None:
        super().restage()
        self.tick()

    def _can_whisper(self) -> bool:
        return self.app.reveal_waits or self.app.replay is None and not self.app.state.finished

    def keys(self) -> list[tuple[str, str]]:
        if isinstance(self.focused, WhisperBar):
            return self._typing_keys()
        app = self.app
        over = app.overlay
        if app.holding or over == "prompt":
            copy = [("c", "copy your prompt")] if over == "prompt" else []
            go = "back" if app.showing_prompt else "go on" if app.holding else "watch them work"
            return [("Enter", go), *([("/", "add a rule")] if self._can_whisper() else []), *copy, ("q", "quit")]
        out = [("Enter", "close this")] if over else []
        out += [("/", "add a rule")] if self._can_whisper() else []
        if app.replay is None and not app.state.finished:
            out.append(("space", "go on" if app.frozen else "freeze"))
        if app.replay:
            out += [("p", "resume" if app.replay.paused else "pause"), ("+ −", "speed")]
            out += [("n", "next round")] if self._round_ahead() else []
        if app.state.unmasked:
            out.append(("b", "blueprint"))
        out.append(("m", f"mode: {MODE_NAMES[app.mode].lower()}"))
        if dead := len(app.state.graveyard()):
            out.append(("g", f"graveyard {dead}"))
        out += [("i", "your prompt"), ("t", "transcript"), ("?", "help")]
        return [*out, *([("h", "home")] if app.can_go_home else []), ("q", "quit")]

    def _typing_keys(self) -> list[tuple[str, str]]:
        if self.app.reveal_waits:
            return [("Enter", "send it and see the winner"), ("Esc", "see the winner")]
        if self.focused.value.lstrip().startswith("!"):
            return [("", f"Enter restarts round {self.app.state.round_index} with this"), ("Esc", "back")]
        return [("Enter", "applies it from the next round"), ("!", "in front restarts this one"), ("Esc", "back")]

    def show_keys(self) -> None:
        steering = isinstance(self.focused, WhisperBar) and self.focused.value.lstrip().startswith("!")
        words = self.palette.damage_text if steering and not self.app.reveal_waits else self.palette.dim
        self.query_one("#keys", KeyLine).show(self.keys(), hexes(self.palette.accent), hexes(words))

    def _round_ahead(self) -> RoundKind | None:
        """The next round of the recording, by the rules it was played under."""
        state = self.app.state
        kinds = [k for k in RoundKind if k is not RoundKind.CROSS_EXAM or MODE_RULES[state.recorded_mode].cross_exam]
        after = kinds.index(state.round_kind) + 1 if state.round_kind in kinds else 0
        return kinds[after] if after < len(kinds) else None

    def check_action(self, action: str, parameters: tuple) -> bool:
        if action == "whisper":
            return self._can_whisper()
        if action in ("pause", "speed", "next_round"):
            return self.app.replay is not None
        if action == "go_on":
            return bool(self.app.overlay)
        if action == "home":
            return self.app.can_go_home
        if action == "graveyard":
            return bool(self.app.state.graveyard())
        if action == "blueprint":
            return self.app.state.unmasked is not None
        return True

    def on_descendant_focus(self) -> None:
        self.show_keys()

    def on_descendant_blur(self) -> None:
        self.call_after_refresh(self.show_keys)

    def on_input_changed(self) -> None:
        self.show_keys()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        order = WhisperBar.parse(event.value)
        event.input.value = ""
        self.set_focus(None)  # so that "/" opens the bar again and the other keys work
        if order:
            self.app.run_worker(self._send(*order), exit_on_error=False)
        self.app.release_reveal()

    async def _send(self, text: str, hard: bool) -> None:
        if self.app.frozen:
            self.app.freeze()  # its effect should be seen
        try:
            await self.app.session.inject_directive(text, hard)
            when = "This step starts again with it." if hard else "It counts from the next step."
            self.app.notify(f"Your rule is in. {when}", markup=False)
        except Exception as error:  # losing the words silently would be worse
            self.app.notify(f"“{text}” was not sent: {error}", severity="error", markup=False)

    def action_go_on(self) -> None:
        self.app.dismiss()

    def action_freeze(self) -> None:
        if self.app.holding:
            self.app.dismiss()
        elif self.app.replay:
            self.action_pause()
        elif not self.app.state.finished:
            self.app.freeze()

    def action_prompt(self) -> None:
        if self.app.state.brief:
            self.app.showing_prompt = not self.app.showing_prompt
            self.tick()

    def action_copy_prompt(self) -> None:
        if self.app.state.brief:
            self.app.copy_prompt()

    def action_help(self) -> None:
        self.app.push_screen(HelpScreen())

    async def action_home(self) -> None:
        self.app.run_worker(self.app.go_home(), exit_on_error=False)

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
        if ahead := self._round_ahead():
            self.app.hurry()
            self.app.replay.jump_to_round(ahead)


class PageScreen(ModeScreen):
    """A page of text to scroll through."""


    BINDINGS = [
        Binding("escape", "app.pop_screen", show=False),
        Binding("q", "app.quit", show=False),
    ]

    def compose(self) -> ComposeResult:
        with VerticalScroll(classes="page", id="reading-room"):
            yield Static(id="words")
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one("#words", Static).update(self.words())
        self.query_one("#reading-room").focus()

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


class HelpScreen(PageScreen):
    """What everything on the screen means, in this room."""

    BINDINGS = [Binding("question_mark", "app.pop_screen", show=False)]

    def words(self) -> Text:
        t = self.palette
        ink, dim, lit = (Style(color=hexes(k)) for k in (t.text, t.dim, t.accent))
        bold = Style(bold=True)
        out = Text().append("What am I looking at?\n\n", lit + bold)
        out.append(f"{ROOM_HELP[self.app.mode]}\n\n", ink)
        out.append(
            "The two rows at the top are the same in every room: the five steps, and what is happening now. "
            "α, β, γ and so on are only labels for the ideas. They stand in for the authors, who stay secret until the end.\n\n",
            ink,
        )
        out.append("What the attacks mean\n", lit + bold)
        for tag, meaning in MEANING.items():
            out.append(f"{tag:<14}", Style(color=hexes(t.damage_text), bold=True))
            out.append(meaning.removeprefix("it says ") + "\n", ink)
        out.append("fatal, major and minor say how bad it is: the worse, the more health it costs.\n\n", dim)
        out.append("Keys\n", lit + bold)
        for key, what in KEY_HELP:
            out.append(f"{key:<14}", ink + bold)
            out.append(what + "\n", ink)
        return out


def _name(agent: str) -> str:
    return next((words for key, words in NAMES.items() if key.value == agent), agent)


class TranscriptScreen(PageScreen):
    """What has been said, growing while it is open."""

    BINDINGS = [Binding("t", "app.pop_screen", show=False)]

    def words(self) -> RenderableType:
        self._told = len(self.app.events)
        return transcript(self.app.events, self.palette)

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one("#reading-room").scroll_end(animate=False)
        self.set_interval(1.0, self.tick)

    def tick(self) -> None:
        if len(self.app.events) == self._told:
            return
        room = self.query_one("#reading-room")
        at_the_end = room.scroll_offset.y >= room.max_scroll_y - 1
        self.query_one("#words", Static).update(self.words())
        if at_the_end:  # somebody reading further up is left where they are
            self.call_after_refresh(room.scroll_end, animate=False)


class QuitScreen(ModalScreen):
    BINDINGS = [Binding("q", "stop", show=False), Binding("escape,n", "stay", show=False)]

    def compose(self) -> ComposeResult:
        yield Static(id="quit")

    def on_mount(self) -> None:
        if self.app.state.build:
            self._say("Stop the build?", "Every model stops at once and uses nothing more of your plans. Parts that have joined are kept: `warroom resume` goes on from there.", True)
        else:
            self._say("Stop the run?", "Every model stops at once and uses nothing more of your plans. What has been said so far is saved, but there is no winner.", True)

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

    def action_stay(self) -> None:
        if not self.app.stopping:
            self.app.pop_screen()

    def action_stop(self) -> None:
        if not self.app.stopping:
            self._say("Stopping", "Waiting for the models to stop.", False)
            self.app.run_worker(self.app.leave(), exit_on_error=False)
