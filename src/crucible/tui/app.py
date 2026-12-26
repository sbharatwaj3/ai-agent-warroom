"""The application: owns the run, the state and the mode; the screens only show them."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

from textual.app import App
from textual.theme import Theme as TextualTheme
from textual.worker import Worker

from crucible.contracts import (
    AgentId,
    ArenaEvent,
    ArenaMode,
    ChampionBlueprint,
    IdeationBrief,
    ReplayPort,
    RoundKind,
    RunSession,
)

from .ask import AskScreen
from .build_state import BuildState
from .debrief_screen import DebriefScreen
from .factory_canvas import Floor
from .floor import FloorScreen
from .home import HomeScreen
from .launch_gate import LaunchGateScreen
from .order import OrderScreen
from .reel import Reel
from .reveal import RevealScreen
from .screens import ArenaScreen, QuitScreen
from .state import ArenaState
from .story import CARDS, prompt_text
from .theme import THEMES, View
from .widgets import WhisperBar

if TYPE_CHECKING:
    from crucible.desk import Desk
    from crucible.providers.registry import Pick

CARD_TIME = 9.0  # seconds a round's card stays by itself
PROMPT_TIME = 12.0  # seconds the prompt stays once a model has read it back
PROMPT_LIMIT = 60.0  # and at most, if none does
ADMIRE = 4.0  # seconds the finished floor stays before the result opens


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
    """Watch one session, or start at home and choose. `desk` is the way to everything outside the interface."""

    CSS_PATH = "crucible.tcss"
    TITLE = "crucible"
    ENABLE_COMMAND_PALETTE = False
    explain = True  # open a card at each step; tests of the rooms themselves turn it off
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (130, "-wide")]

    def __init__(
        self,
        session: RunSession | None = None,
        *,
        desk: Desk | None = None,
        start: str = "home",
        mode: ArenaMode = ArenaMode.WARROOM,
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__()
        for each in ArenaMode:
            self.register_theme(_textual_theme(each))
        self.session, self.desk, self.opening, self._time = session, desk, start, clock
        self.ready: list[AgentId] = desk.installed() if desk else []
        self._frozen_at: float | None = None  # the picture stands still from here; the models do not
        self._lost = 0.0  # seconds spent frozen so far
        self._thaw = asyncio.Event()
        self._thaw.set()
        self.gate: asyncio.Event | None = None  # clear while a demo waits for its viewer
        self.holding = False  # a card waits for Enter
        self._go_on = asyncio.Event()
        self._card_gone = -1.0  # start of the round whose card was dismissed
        self.showing_prompt = False  # asked for with i
        self._hurry = False
        self.mode = session.mode if session else mode
        self.theme = self.mode.value  # before the stylesheet is read: it uses the theme's own variables
        self.state = self._live = ArenaState()  # what is on show; the reel shows a second state
        self.events: list[ArenaEvent] = []
        self.reel: Reel | None = None
        self.reveal_waits = False  # the winner is known, but somebody is in the middle of a sentence
        self._run: asyncio.Task | None = None
        self._stop: asyncio.Task | None = None
        self._reel_run: Worker | None = None
        self._debriefed = False  # the result has been opened by itself once

    # --- what the screens ask ---------------------------------------------------------------------

    def clock(self) -> float:
        return (self._time() if self._frozen_at is None else self._frozen_at) - self._lost

    @property
    def frozen(self) -> bool:
        return self._frozen_at is not None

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
        return View(self.state, self.now, self.state.elapsed_ms(self.clock(), live=port is None), self._replay_words())

    def _replay_words(self) -> str:
        port = self.replay
        if self.frozen:
            return "frozen"
        return "" if port is None else "replay paused" if port.paused else f"replay {port.speed:g}×"

    def floor(self) -> Floor:
        """The second act as it is now, for whoever draws it."""
        build = self.state.build or BuildState()
        return Floor(build, self.now, build.elapsed_ms(self.clock(), live=self.replay is None), self._replay_words())

    # --- life of a run ----------------------------------------------------------------------------

    def on_mount(self) -> None:
        if self.session:
            self.begin(self.session, self.gate)
            return
        self.push_screen(HomeScreen())
        if self.opening == "ask":
            self.push_screen(AskScreen())
        elif self.opening == "demo":
            self.play_demo()

    def look_for_models(self) -> None:
        self.ready = self.desk.installed()

    def ask(self) -> None:
        self.look_for_models()
        self.push_screen(AskScreen())

    def order(self) -> None:
        self.look_for_models()
        self.push_screen(OrderScreen())

    def leave_ask(self) -> None:
        self.pop_screen()

    def play_demo(self) -> None:
        """The scripted debate, which waits at every step until its viewer goes on."""
        gate = asyncio.Event()
        gate.set()
        self.begin(self.desk.demo(self.mode, gate), gate)

    def start(self, brief: IdeationBrief, picks: Sequence[Pick], build: bool = False) -> None:
        """Whatever the desk raises is for the caller to show."""
        self.begin(self.desk.start(brief, picks, build=True) if build else self.desk.start(brief, picks))

    def begin(self, session: RunSession, gate: asyncio.Event | None = None) -> None:
        self.session, self.gate = session, gate
        self.state = self._live = ArenaState()
        self.events, self.reel, self.reveal_waits, self._stop = [], None, False, None
        self.holding = self.showing_prompt = self._debriefed = False
        self._card_gone = -1.0
        self.set_mode(session.mode)
        self.push_screen(ArenaScreen())
        self._run = asyncio.create_task(self._drive())  # not a Textual worker: only we may cancel it, and once

    def open_result(self, session: RunSession) -> None:
        """The end of an old debate, without watching it. One that has no winner is played instead."""
        state, long_ago = ArenaState(), self.clock() - 10_000
        for event in session.replay.events:
            state.apply(event, long_ago)
        if state.unmasked is None:
            self.begin(session)
            return
        self.session, self.gate, self._run, self._stop, self.reel = session, None, None, None, None
        self.events = session.replay.events
        self.state = self._live = state
        self.holding = self.showing_prompt = False
        self.set_mode(session.mode)
        self.push_screen(ArenaScreen())
        self.show_reveal(again=True)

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
        await self._curtain(event)
        if event.event_type == "run_started":
            self.events.clear()
        self.events.append(event)
        self._take(event, self._live)
        if self.gate and self._is_a_stop(event):
            await self._hold()

    def _is_a_stop(self, event: ArenaEvent) -> bool:
        """Where a demo waits: at each step, and in the first one once the prompt has been read back."""
        if event.event_type == "brief_read":
            return self._card_gone != self._live.round_at  # unless its viewer has already gone on
        return event.event_type == "round_started" and event.round_kind is not RoundKind.DIVERGE

    async def _curtain(self, event: ArenaEvent) -> None:
        """Wait while the picture is frozen, and let the last scenes play out before the next step begins. Only
        the picture waits: the models are already working on, and their events queue up."""
        while self.frozen:
            await self._thaw.wait()
        if not self._ends_a_scene(event):
            return
        if self.gate:
            self.gate.clear()
        self._hurry = False
        # The end of a scene is a moment on our clock, not something that happens.
        while not (self.still or self._hurry) and self.clock() < self._live.busy_until - 1.5:  # noqa: ASYNC110
            await asyncio.sleep(0.05)
        if self.gate and not self.frozen:
            self.gate.set()

    def _ends_a_scene(self, event: ArenaEvent) -> bool:
        if not self.explain:
            return False
        if self.gate and event.event_type in ("champion_crowned", "champion_unmasked"):
            return True
        port = self.session.replay if self.session else None
        fast = port is not None and port.speed > 4  # somebody who wants it over with
        return event.event_type == "round_started" and not event.payload["restart"] and not fast

    def hurry(self) -> None:
        """Skip what is still being shown."""
        self._hurry = True

    async def _hold(self) -> None:
        self.holding = True
        self.gate.clear()
        self._go_on.clear()
        if wake := getattr(self.screen, "wake", None):
            wake()
        try:
            await self._go_on.wait()
        finally:
            self.holding = False
            self.gate.set()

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
        elif state.build:
            self._follow_build(event, state)
        if wake := getattr(self.screen, "wake", None):
            wake()

    # --- the second act ---------------------------------------------------------------------------

    def _follow_build(self, event: ArenaEvent, state: ArenaState) -> None:
        """Move on when the build does. Whoever is still reading the winning idea is only told."""
        kind, build = event.event_type, state.build
        reading = isinstance(self.screen, RevealScreen)
        if kind == "build_started" and not state.unmasked:
            self.show_build()
        elif kind == "gate_decided" and not event.payload["approved"]:
            if state.unmasked:
                self.show_reveal(again=True)
            else:
                self.run_worker(self.go_home() if self.desk else self.leave(), exit_on_error=False)
        elif kind == "node_status" and build.approved is not False and not isinstance(self.screen, FloorScreen):
            if not reading and isinstance(self.screen, (LaunchGateScreen, ArenaScreen)) or reading and self.replay:
                self.show_build()
            elif reading and build.work_at == build.last_at:
                self.notify("The build has started. Enter shows it.", markup=False)

    def show_build(self) -> None:
        """The gate while there is something to decide, the floor afterwards."""
        self.back_to_arena()
        self.push_screen(FloorScreen() if self.state.build and self.state.build.active else LaunchGateScreen())

    @property
    def can_build(self) -> bool:
        """The idea on show can go on to be built, or already is."""
        build = self.state.build
        if build:
            return build.approved is not False
        return self.can_go_home and self.state.unmasked is not None and hasattr(self.desk, "build_champion")

    def build_this(self) -> None:
        if self.state.build:
            self.show_build()
            return
        try:
            blueprint = ChampionBlueprint.model_validate(self.state.unmasked["blueprint"])
            session = self.desk.build_champion(blueprint, self.mode, demo=self.state.mock)
        except Exception as error:  # no model ready, say: stay with the idea and tell why
            self.notify(f"Could not start: {error}", severity="error", markup=False)
            return
        while len(self.screen_stack) > 1 and not isinstance(self.screen, HomeScreen):
            self.pop_screen()  # the debate is over; the build gets a stage of its own
        self.begin(session)

    def maybe_debrief(self) -> None:
        """Once, by itself, when the last part has been seen to join."""
        build = self.state.build
        if build and build.debrief and not self._debriefed and self.now >= build.done_at + ADMIRE:
            self._debriefed = True
            self.show_debrief()

    def show_debrief(self) -> None:
        self.push_screen(DebriefScreen(self.state.build, self.now))

    # --- the explaining layer ---------------------------------------------------------------------

    @property
    def overlay(self) -> str:
        """What lies over the room: "prompt", "card" or nothing."""
        s, now = self.state, self.clock()
        if s.fatal or not s.brief or s.build:
            return ""
        if self.showing_prompt:
            return "prompt"
        if s.unmasked or s.finished or self._card_gone == s.round_at:
            return ""
        age = now - s.round_at
        first = s.round_kind is RoundKind.DIVERGE
        if self.holding and self.state is self._live:
            return "prompt" if first else "card"
        if self.still or s.restarted or not self.explain:
            return ""
        if first and not s.concepts:
            shown = now - s.read_at < PROMPT_TIME if s.reading else now - s.began < PROMPT_LIMIT
            return "prompt" if shown and (self.replay is None or now - s.began < PROMPT_TIME) else ""
        return "card" if s.round_kind in CARDS and age < (CARD_TIME if self.replay is None else CARD_TIME / 2) else ""

    def dismiss(self) -> None:
        """Enter: on with it."""
        if self.showing_prompt:
            self.showing_prompt = False
        else:
            self._card_gone = self.state.round_at
            self._go_on.set()
        self.tick()

    def copy_prompt(self) -> None:
        self.copy_to_clipboard(prompt_text(self.state.brief))
        self.notify("Your prompt is copied", markup=False)

    def freeze(self) -> None:
        if self._frozen_at is None:
            self._frozen_at = self._time()
            self._thaw.clear()
            if self.gate:
                self.gate.clear()
        else:
            self._lost += self._time() - self._frozen_at
            self._frozen_at = None
            self._thaw.set()
            if self.gate:
                self.gate.set()
        self.tick()

    # --- what the screens do ----------------------------------------------------------------------

    def set_mode(self, mode: ArenaMode) -> None:
        self.mode = mode
        self.theme = mode.value
        for screen in self.screen_stack:
            if restage := getattr(screen, "restage", None):
                restage()

    def next_mode(self) -> None:
        modes = list(ArenaMode)
        self.set_mode(modes[(modes.index(self.mode) + 1) % len(modes)])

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
        self._debriefed = False
        self.reel = Reel(list(self.events), self.mode)
        self._reel_run = self.run_worker(self.reel.run(self._reel_sink), group="reel", exit_on_error=False)
        self.tick()

    async def go_home(self) -> None:
        """Only once a run is over, or from a recording: a live debate is stopped with q."""
        if self.desk is None:
            return
        await self._stopped()
        if self._reel_run:
            self._reel_run.cancel()
        if self.frozen:
            self.freeze()
        self._run = self._stop = None  # nothing runs any more, so the next q or debate starts clean
        while len(self.screen_stack) > 1 and not isinstance(self.screen, HomeScreen):
            self.pop_screen()
        if not isinstance(self.screen, HomeScreen):
            self.push_screen(HomeScreen())
        self.session = None

    @property
    def can_go_home(self) -> bool:
        over = self._run is None or self._run.done() or self._live.finished
        return self.desk is not None and (over or self.session is None or self.session.replay is not None or self._live.mock)

    @property
    def stopping(self) -> bool:
        return self._stop is not None

    async def action_quit(self) -> None:
        if self.stopping:
            return
        live = not self.can_go_home if self.desk else self._run and not self._run.done() and self.session.replay is None and not self._live.finished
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
