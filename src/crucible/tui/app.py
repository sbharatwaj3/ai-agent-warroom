"""The application: owns the run, the state and the mode; the screens only show them."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

from textual.app import App
from textual.theme import Theme as TextualTheme
from textual.worker import Worker

from crucible.contracts import ArenaEvent, ArenaMode, IdeationBrief, ReplayPort, RunSession

from .builder import BriefScreen
from .reel import Reel
from .reveal import RevealScreen
from .screens import ArenaScreen, QuitScreen
from .state import ArenaState
from .theme import THEMES, View
from .widgets import WhisperBar


def _textual_theme(mode: ArenaMode) -> TextualTheme:
    t = THEMES[mode]
    h = "#{:06x}".format
    return TextualTheme(
        name=mode.value, dark=mode is not ArenaMode.STUDIO, primary=h(t.accent), secondary=h(t.dim),
        accent=h(t.accent), error=h(t.damage_text), warning=h(t.accent), foreground=h(t.text),
        background=h(t.bg), surface=h(t.raised), panel=h(t.raised),
        variables={
            "raised": h(t.raised), "dim": h(t.dim),
            "input-cursor-background": h(t.accent), "input-cursor-foreground": h(t.bg),
            "input-selection-background": h(t.accent) + " 35%",
            **{f"markdown-h{i}-color": h(t.accent if i < 3 else t.text) for i in range(1, 7)},
        },
    )  # fmt: skip


class WarRoomApp(App):
    """Watch one session. Without a session, build a brief first and `launch` it."""

    CSS_PATH = "crucible.tcss"
    TITLE = "crucible"
    ENABLE_COMMAND_PALETTE = False
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (130, "-wide")]

    def __init__(
        self,
        session: RunSession | None = None,
        *,
        launch: Callable[[IdeationBrief], RunSession] | None = None,
        mode: ArenaMode = ArenaMode.WARROOM,
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__()
        for each in ArenaMode:
            self.register_theme(_textual_theme(each))
        self.session, self.launch, self.clock = session, launch, clock
        self.mode = session.mode if session else mode
        self.theme = self.mode.value  # before the stylesheet is read: it uses the theme's own variables
        self.state = self._live = ArenaState()  # what is on show; the reel shows a second state
        self.events: list[ArenaEvent] = []
        self.reel: Reel | None = None
        self.reveal_waits = False  # the winner is known, but somebody is in the middle of a sentence
        self._run: asyncio.Task | None = None
        self._stop: asyncio.Task | None = None
        self._reel_run: Worker | None = None

    # --- what the screens ask ---------------------------------------------------------------------

    @property
    def still(self) -> bool:
        return self.animation_level == "none"

    @property
    def now(self) -> float:
        """The moment on show. With animations off every scene is long over."""
        return 1e9 if self.still else self.clock()

    @property
    def replay(self) -> ReplayPort | None:
        return self.reel or (self.session.replay if self.session else None)

    def view(self) -> View:
        port = self.replay
        words = "" if port is None else "replay paused" if port.paused else f"replay {port.speed:g}×"
        return View(self.state, self.now, self.state.elapsed_ms(self.clock(), live=port is None), words)

    # --- life of a run ----------------------------------------------------------------------------

    def on_mount(self) -> None:
        if self.session:
            self._begin()
        else:
            self.push_screen(BriefScreen())

    def start(self, brief: IdeationBrief) -> None:
        """Called by the brief builder. Whatever `launch` raises is the builder's to show."""
        self.session = self.launch(brief)
        self._begin()

    def _begin(self) -> None:
        self.set_mode(self.session.mode)
        self.push_screen(ArenaScreen())
        self._run = asyncio.create_task(self._drive())  # not a Textual worker: only we may cancel it, and once

    async def _drive(self) -> None:
        try:
            await self.session.run(self.event_sink)
        except Exception as error:  # the run is over either way; say why instead of dying with a traceback
            await self.event_sink(
                ArenaEvent(
                    timestamp_ms=self._live.last_ms,
                    event_type="run_error",
                    summary=str(error) or type(error).__name__,
                    payload={"fatal": True},
                )
            )

    async def event_sink(self, event: ArenaEvent) -> None:
        """The callback for `session.run`."""
        if event.event_type == "run_started":
            self.events.clear()
        self.events.append(event)
        self._take(event, self._live)

    async def _reel_sink(self, event: ArenaEvent) -> None:
        self._take(event, self.state)

    def _take(self, event: ArenaEvent, state: ArenaState) -> None:
        try:
            state.apply(event, self.clock())
            if state is self.state and self.is_running:
                self._react(event, state)
        except Exception as error:  # a picture that cannot be drawn must not end a ten-minute run
            self.log.error(f"cannot show {event.event_type}: {error!r}")

    def _react(self, event: ArenaEvent, state: ArenaState) -> None:
        if event.event_type == "champion_unmasked":
            typing = self.focused if isinstance(self.focused, WhisperBar) else None
            if typing and typing.value:
                self.reveal_waits = True
            else:
                self.show_reveal()
        elif event.event_type == "run_error" and not state.fatal:
            self.notify(event.summary, severity="warning", markup=False)
        if wake := getattr(self.screen, "wake", None):
            wake()

    # --- what the screens do ----------------------------------------------------------------------

    def set_mode(self, mode: ArenaMode) -> None:
        self.mode = mode
        self.theme = mode.value
        for screen in self.screen_stack:
            if restage := getattr(screen, "restage", None):
                restage()

    def tick(self) -> None:
        """Draw the current moment now (tests and captures; the timers do this on their own)."""
        self.screen.tick()

    def action_back_to_arena(self) -> None:
        self.back_to_arena()

    def back_to_arena(self) -> None:
        while not isinstance(self.screen, ArenaScreen):
            self.pop_screen()

    def release_reveal(self) -> None:
        if self.reveal_waits:
            self.reveal_waits = False
            self.show_reveal()

    def show_reveal(self, again: bool = False) -> None:
        """The unmask plays once; opened again it goes straight to the page."""
        self.back_to_arena()
        self.push_screen(RevealScreen(self.state, self.clock() - (1000 if again else 0)))

    def play_reel(self) -> None:
        if self._reel_run:
            self._reel_run.cancel()
        self.back_to_arena()
        self.state = ArenaState()
        self.reel = Reel(list(self.events), self.mode)
        self._reel_run = self.run_worker(self.reel.run(self._reel_sink), group="reel", exit_on_error=False)
        self.tick()

    @property
    def stopping(self) -> bool:
        return self._stop is not None

    async def action_quit(self) -> None:
        if self.stopping:
            return
        live = self._run and not self._run.done() and self.session.replay is None and not self._live.finished
        if live and not isinstance(self.screen, QuitScreen):
            self.push_screen(QuitScreen())
        else:
            self.run_worker(self.leave(), exit_on_error=False)

    async def leave(self) -> None:
        await self._stopped()
        self.exit()

    async def _stopped(self) -> None:
        """Cancel the session once and wait for it, however many times this is asked and whoever gives up
        waiting, so that no child CLI outlives the window."""
        if self._stop is None:
            self._stop = asyncio.create_task(self._stop_run())
        await asyncio.shield(self._stop)

    async def _stop_run(self) -> None:
        if self._run:
            self._run.cancel()
            await asyncio.gather(self._run, return_exceptions=True)

    async def on_unmount(self) -> None:
        await self._stopped()
