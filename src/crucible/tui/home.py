"""Where everything starts: the menu, how it works, the models on this machine, and past debates."""

from __future__ import annotations

from collections.abc import Callable

from rich.style import Style
from rich.text import Text
from textual.binding import Binding
from textual.widgets import Static

from crucible.contracts import FAMILIES, AgentId, AgentVisualState, ArenaMode, RunSession

from .arena_canvas import BOLD, Canvas, CanvasView, mix
from .factory_canvas import Floor
from .floor import FLOORS
from .floor_sample import LOOP, sample
from .icons import WIDTH, draw_emblem
from .previews import CHARACTER, draw_preview, draw_wordmark
from .screens import Animated, PageScreen, hexes
from .stages import MODE_NAMES
from .state import ease
from .text import fit, wrap
from .theme import NAMES, THEMES
from .widgets import KeyLine, bar, right

TAGLINE = "Several AIs argue about your question until one idea is left."
MENU = (
    ("a", "Ask a question", "Write a prompt, choose who debates it, and watch."),
    ("d", "Watch the demo", "A few minutes, step by step. Free, and no AI is used."),
    ("b", "Build something", "From a plan you have, or something new in a project of yours. Built and tested."),
    ("w", "How it works", "The whole thing on six short pages."),
    ("m", "My models", "Which AIs are ready on this computer, and how to add one."),
    ("p", "Past debates", "Watch an old one again, or go on with a build that was stopped."),
)


class HomeView(CanvasView, can_focus=True):
    BINDINGS = [
        Binding("up,k", "move(-1)", show=False), Binding("down,j,tab", "move(1)", show=False),
        Binding("enter,space", "open", show=False),
    ]  # fmt: skip
    chosen = 0
    _rows: tuple[int, int] = (0, 3)  # first row of the menu, rows per entry

    def paint(self, c: Canvas) -> None:
        t = THEMES[self.app.mode]
        c.clear(t.bg)
        roomy = c.w >= 130 and c.h >= 36
        m = 20 if c.w >= 130 else 4
        y = 2 if roomy else 1
        draw_wordmark(c, m, y, self.app.mode, self.app.now)
        y += 6 if roomy else 5
        c.text(m, y, TAGLINE, t.text, attr=BOLD)
        y += 3 if roomy else 2
        size, each = WIDTH[roomy], (c.w - 2 * m) // 3
        ready = self.app.ready
        for i, family in enumerate(FAMILIES):
            x, on = m + i * each, family in ready
            draw_emblem(c, x, y, family, AgentVisualState.IDLE if on else AgentVisualState.ERROR, t, self.app.now, roomy)
            c.text(x + size + 2, y + (1 if roomy else 0), NAMES[family], t.agents[family][0] if on else t.dim, attr=BOLD)
            c.text(x + size + 2, y + (2 if roomy else 1), "installed" if on else "not installed", t.text if on else t.dim)
        y += 8 if roomy else 4
        step = 3 if roomy else 2
        self._rows = (y, step)
        for i, (key, title, note) in enumerate(MENU):
            row, here = y + i * step, i == self.chosen
            if here:
                c.fill(m - 2, row, min(100, c.w - 2 * m) + 2, step if roomy else 1, t.raised)
                for k in range(step if roomy else 1):
                    c.text(m - 2, row + k, "┃", t.accent)
            row += 1 if roomy else 0
            c.text(m, row, key, t.accent, attr=BOLD)
            c.text(m + 3, row, title, t.accent if here else t.text, attr=BOLD)
            c.text(m + 22, row, fit(note, c.w - m - 23), t.text if here else t.dim)

    def action_move(self, by: int) -> None:
        self.chosen = (self.chosen + by) % len(MENU)
        self.redraw()

    def action_open(self) -> None:
        self.screen.open(MENU[self.chosen][0])

    def on_click(self, event) -> None:
        first, step = self._rows
        if 0 <= (row := event.y - first) < step * len(MENU):
            self.chosen = row // step
            self.action_open()


class HomeScreen(Animated):
    BINDINGS = [
        *(Binding(key, f"open('{key}')", show=False) for key, _, _ in MENU),
        Binding("q,escape", "app.quit", show=False),
    ]

    def compose(self):
        self.home = HomeView(id="home")
        yield self.home
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        super().on_mount()
        desk = self.app.desk
        if not desk.settings.seen_home:  # somebody new: point at the demo
            self.home.chosen = [key for key, _, _ in MENU].index("d")
            desk.settings.seen_home = True
            desk.save()
        self.home.focus()

    def on_screen_resume(self) -> None:
        super().on_screen_resume()
        self.home.focus()

    def picture(self) -> CanvasView:
        return self.home

    def moving(self) -> bool:
        return True

    def keys(self) -> list[tuple[str, str]]:
        return [("↑ ↓", "choose"), ("Enter", "open"), ("q", "quit")]

    def action_open(self, key: str) -> None:
        self.open(key)

    def open(self, key: str) -> None:
        self.home.chosen = [k for k, _, _ in MENU].index(key)
        if key == "a":
            self.app.ask()
        elif key == "b":
            self.app.order()
        elif key == "d":
            self.app.play_demo()
        else:
            self.app.push_screen({"w": GuideScreen, "m": ModelsScreen, "p": PastScreen}[key]())


# --- how it works -----------------------------------------------------------------------------------

PAGES = (
    ("One question, several AIs, one idea left",
     "Ask one AI for ideas and you mostly get the safe ones, and it likes all of them. Here every model brings two "
     "ideas, and then they attack each other's. Weak ideas die. The strong ones get repaired. At the end you have "
     "one idea that survived, and a full plan for building it."),
    ("Every debate has five steps",
     "A line at the top of the screen always shows which step you are in and says in plain words what is happening."),
    ("How to read an idea",
     "Every idea has a name, one sentence and a health bar. An attack takes health away and leaves two or three words that "
     "say what is wrong. Greek letters are only labels: they stand in for the author, whose name stays secret until the end."),
    ("Four rooms",
     "It is the same debate in a different place, and each room changes the rules a little. Press m at any time to "
     "look at a debate in another room."),
    ("And then it can be built",
     "If the winner is a program, one key has it built: by several models at once, each part in a copy of its own. A part "
     "only joins the project after a rival has tried to break it with real tests. Broken parts go back and are fixed. You see "
     "the plan first and decide. It also works with a plan you already have, or inside a project of yours."),
    ("While it runs",
     "A real debate takes 10 to 20 minutes and uses the plans you already have: there is nothing to pay here and no key to "
     "paste. You can leave it alone. When it is done, the winner is explained in plain words, with the full plan behind it. Both "
     "are saved in the folder named warroom in your home folder."),
)  # fmt: skip
STEP_WORDS = (
    ("Pitch", "Each model invents two ideas alone."),
    ("Attack", "They hunt for flaws in ideas they did not write."),
    ("Kill one, fix one", "Each author gives up one idea and repairs the other."),
    ("Vote", "They rank what is left. Voting for yourself does not count."),
    ("Blueprint", "The winner becomes a plan you can build from."),
)
KEYS = (
    ("/", "add a rule or answer a question, such as “it must work offline”"),
    ("space", "freeze the picture to read in peace; the models keep working"),
    ("i", "show your prompt again, and how it was understood"),
    ("?", "explain what is on the screen"),
    ("q", "quit; it asks first, and then every model stops at once"),
)


class GuideView(CanvasView):
    def paint(self, c: Canvas) -> None:
        screen: GuideScreen = self.screen
        t, page = THEMES[self.app.mode], screen.page
        c.clear(t.bg)
        w = min(92, c.w - 6)
        x, y = (c.w - w) // 2, 3 if c.h >= 34 else 1
        for i in range(len(PAGES)):
            c.text(x + i * 5, y, "━━━━", t.accent if i <= page else t.line)
        head, words = PAGES[page]
        c.text(x, y + 2, head, t.accent, attr=BOLD)
        row = y + 4
        for line in wrap(words, w, 6):
            c.text(x, row, line, t.text)
            row += 1
        age = self.app.now - screen.turned
        (self._funnel, self._steps, self._card, self._rooms, self._foundry, self._keys)[page](c, x, row + 1, w, c.h - row - 2, age)

    def _funnel(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        """Three models, six ideas, three left, one."""
        t = THEMES[self.app.mode]
        big = h >= 16
        size, each = WIDTH[big], w // 3
        for i, family in enumerate(FAMILIES):
            draw_emblem(c, x + i * each + (each - size) // 2, y, family, AgentVisualState.THINKING, t, self.app.now, big)
        row = y + (6 if big else 4)
        for stage, (alive, note) in enumerate((((0, 1, 2, 3, 4, 5), "six ideas"), ((1, 2, 4), "three survive"), ((2,), "one wins"))):
            shown = ease((age - 0.5 - stage * 1.1) / 0.5)
            if shown <= 0 or row >= c.h - 1:
                break
            wide = w // 6 - 2
            for i in range(6):
                color = t.accent if i in alive else t.line
                for px in range(wide):
                    for py in range(2 if i in alive else 1):
                        c.px(x + i * (wide + 2) + px, row * 2 + py, mix(t.bg, color, shown))
            c.text(x, row + 1, note, mix(t.bg, t.dim, shown))
            row += 3

    def _steps(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        t = THEMES[self.app.mode]
        gap = 3 if h >= 15 else 2
        lit = int(age / 1.2) % (len(STEP_WORDS) + 1)
        for i, (name, words) in enumerate(STEP_WORDS):
            here = i == lit
            c.text(x, y + i * gap, str(i + 1), t.accent, attr=BOLD)
            c.text(x + 4, y + i * gap, name, t.accent if here else t.text, attr=BOLD)
            c.text(x + 24, y + i * gap, fit(words, w - 24), t.text if here else t.dim)

    def _card(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        """A sample idea taking a hit, with what each part means beside it."""
        t = THEMES[self.app.mode]
        wide = min(44, w // 2)
        hit = age % 5 > 1.5
        health = 100 - 40 * ease((age % 5 - 1.5) / 0.8)
        c.fill(x, y, wide, 7, mix(t.raised, t.damage, 0.35 if hit and age % 5 < 2.8 else 0))
        c.text(x + 2, y + 1, "β", t.accent, attr=BOLD)
        c.text(x + 4, y + 1, "Porch Light", t.text, attr=BOLD)
        right(c, x + wide - 2, y + 1, str(round(health)), t.text, attr=BOLD)
        for k, line in enumerate(wrap("A small lamp that glows when a far-away friend is free to talk.", wide - 6, 2)):
            c.text(x + 4, y + 2 + k, line, t.dim)
        bar(c, x + 4, y + 4, wide - 6, health, 100 if hit and age % 5 < 2.4 else health, t.accent, t.damage, t.line)
        if hit:
            c.text(x + 4, y + 5, " WON'T WORK ", 0xFFFFFF, t.stamp, BOLD)
        notes = (
            (1, "its letter and name, and its health"), (2, "the idea in one sentence"), (4, "health left"),
            (5, "what the last attack found wrong"),
        )
        for row, words in notes:
            c.text(x + wide + 2, y + row, "‹ " + fit(words, w - wide - 4), t.text)
        meanings = (("clone found", "it already exists"), ("gimmick", "fun once, useless later"),
                    ("too shallow", "nothing special inside"), ("bloated", "tries to do too much"),
                    ("won't work", "cannot work as described"))  # fmt: skip
        for i, (tag, words) in enumerate(meanings):
            if y + 9 + i < c.h:
                c.text(x, y + 9 + i, tag, t.damage_text, attr=BOLD)
                c.text(x + 14, y + 9 + i, words, t.dim)

    def _rooms(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        t = THEMES[self.app.mode]
        each = (w - 6) // 4
        high = min(9, max(4, h - 7))
        for i, mode in enumerate(ArenaMode):
            left = x + i * (each + 2)
            draw_preview(c, left, y, each, high, mode, self.app.now, 0.0)
            c.text(left, y + high + 1, MODE_NAMES[mode], t.accent, attr=BOLD)
            for k, line in enumerate(wrap(CHARACTER[mode], each, 5)):
                c.text(left, y + high + 2 + k, line, t.text)

    def _foundry(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        """A small build, playing on its own round after round."""
        t = THEMES[self.app.mode]
        size = Canvas(w, max(16, min(h, 24)))
        at = age * 1.4 % (LOOP + 4)
        size.clear(t.bg)
        FLOORS[self.app.mode].draw(size, Floor(sample(at), at, int(at * 1000)))
        for row in range(min(size.h, h)):
            c.paste(size, row, 0, w, x, y + row)

    def _keys(self, c: Canvas, x: int, y: int, w: int, h: int, age: float) -> None:
        t = THEMES[self.app.mode]
        for i, (key, words) in enumerate(KEYS):
            row = y + i * (2 if h >= 11 else 1)
            c.text(x, row, key, t.accent, attr=BOLD)
            c.text(x + 8, row, fit(words, w - 8), t.text)


class GuideScreen(Animated):
    BINDINGS = [
        Binding("right,enter,space,down", "turn(1)", show=False),
        Binding("left,up,backspace", "turn(-1)", show=False),
        Binding("escape,w", "app.pop_screen", show=False),
        Binding("q", "app.quit", show=False),
    ]
    page = 0
    turned = 0.0

    def compose(self):
        self.view = GuideView(id="guide")
        yield self.view
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        self.turned = self.app.now
        super().on_mount()

    def picture(self) -> CanvasView:
        return self.view

    def moving(self) -> bool:
        return True

    def keys(self) -> list[tuple[str, str]]:
        out = [("Enter", "next page" if self.page < len(PAGES) - 1 else "done")]
        return [*out, *([("←", "back")] if self.page else []), ("Esc", "close")]

    def action_turn(self, by: int) -> None:
        if self.page + by >= len(PAGES):
            self.app.pop_screen()
            return
        self.page = max(0, self.page + by)
        self.turned = self.app.now
        self.show_keys()
        self.tick()


# --- the models on this machine ---------------------------------------------------------------------


class ModelsScreen(PageScreen):
    """Install, sign in, and one real test question each."""

    BINDINGS = [Binding("c", "check", show=False), Binding("m", "app.pop_screen", show=False)]

    def __init__(self) -> None:
        super().__init__()
        self.found: dict[AgentId, str] = {}

    def keys(self) -> list[tuple[str, str]]:
        return [("c", "ask each one a tiny test question"), ("Esc", "back")]

    def words(self) -> Text:
        t = self.palette
        ink, dim, bold = Style(color=hexes(t.text)), Style(color=hexes(t.dim)), Style(bold=True)
        out = Text().append("My models\n\n", ink + bold)
        out.append(
            "This uses the command line tools of Claude, Gemini and GPT with the accounts you already have. One is enough "
            "to start: it then debates against copies of itself. No keys are needed.\n\n", dim,
        )  # fmt: skip
        for family in FAMILIES:
            install, login = self.app.desk.how_to_get(family)
            ready = family in self.app.ready
            out.append(f"{NAMES[family]}  ", Style(color=hexes(t.agents[family][0]), bold=True))
            out.append(self.found.get(family) or ("installed" if ready else "not installed"), ink + bold)
            out.append("\n")
            if not ready:
                out.append(f"  1. Install it:  {install}\n  2. Sign in:     {login}\n  3. Come back here.\n", ink)
            else:
                out.append(f"  If it is not signed in yet, run:  {login}\n", dim)
            out.append("\n")
        return out

    def on_mount(self) -> None:
        self.app.look_for_models()
        super().on_mount()

    def action_check(self) -> None:
        for family in self.app.ready:
            if self.found.get(family) != "asking...":
                self.found[family] = "asking..."
                self.run_worker(self._check(family), exit_on_error=False)
        self._show()

    async def _check(self, family: AgentId) -> None:
        health = await self.app.desk.check(family)
        self.found[family] = f"ready, answered in {health.latency_ms / 1000:.0f} s" if health.ok else (
            f"not ready: {health.error}" + (f"\n  Try:  {health.fix}" if health.fix else ""))
        self._show()

    def _show(self) -> None:
        self.query_one("#words", Static).update(self.words())


# --- past debates -----------------------------------------------------------------------------------


class PastView(CanvasView, can_focus=True):
    BINDINGS = [
        Binding("up,k", "move(-1)", show=False), Binding("down,j", "move(1)", show=False),
        Binding("enter,space", "open", show=False),
    ]  # fmt: skip
    chosen = 0

    def paint(self, c: Canvas) -> None:
        t, runs = THEMES[self.app.mode], self.screen.runs
        c.clear(t.bg)
        m = 3
        c.text(m, 1, "Past debates and builds", t.accent, attr=BOLD)
        if not runs:
            c.text(m, 3, "There are none yet. Go back and press a to ask something. Demos are not kept here.", t.text)
            return
        room = max(1, (c.h - 4) // 2)
        first = max(0, min(self.chosen - room // 2, len(runs) - room))
        for k, run in enumerate(runs[first : first + room]):
            row, here = 3 + k * 2, first + k == self.chosen
            if here:
                c.fill(m - 1, row, c.w - 2 * m + 2, 2, t.raised)
            when = run.started_at[:16].replace("T", " ")
            c.text(m, row, fit(run.topic, c.w - 2 * m - 20), t.accent if here else t.text, attr=BOLD)
            right(c, c.w - m, row, when, t.dim)
            outcome = f"winner: {run.champion}" if run.champion else "built" if run.status == "completed" else "did not finish"
            if run.run_id in self.screen.open_builds:
                outcome += ", and the build can go on" if run.champion else ", but can go on"
            by = f", an idea by {NAMES[run.winner]}" if run.winner else ""
            c.text(m, row + 1, fit(f"{outcome}{by}", c.w - 2 * m), t.dim)

    def action_move(self, by: int) -> None:
        self.chosen = max(0, min(len(self.screen.runs) - 1, self.chosen + by))
        self.redraw()
        self.screen.show_keys()

    def action_open(self) -> None:
        if self.screen.runs:
            self.screen.play(self.screen.runs[self.chosen].run_id)


class PastScreen(Animated):
    BINDINGS = [
        Binding("g", "go_on", show=False),
        Binding("r", "read", show=False),
        Binding("c", "copy_prompt", show=False),
        Binding("escape,p", "app.pop_screen", show=False),
        Binding("q", "app.quit", show=False),
    ]

    def compose(self):
        self.runs = self.app.desk.past()
        self.open_builds = self.app.desk.unfinished()
        self.view = PastView(id="past")
        yield self.view
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        super().on_mount()
        self.view.focus()

    def picture(self) -> CanvasView:
        return self.view

    def moving(self) -> bool:
        return False

    def keys(self) -> list[tuple[str, str]]:
        more = [("g", "go on building it")] if self._can_go_on() else []
        read = [("r", "read the result")] if self._has_winner() else []
        copy = [("c", "copy the prompt")] if self.runs else []
        return [*([("↑ ↓", "choose"), ("Enter", "watch it")] if self.runs else []), *read, *copy, *more, ("Esc", "back")]

    def _has_winner(self) -> bool:
        return bool(self.runs) and self.runs[self.view.chosen].champion is not None

    def action_read(self) -> None:
        if self._has_winner():
            self._open(self.app.open_result, self.runs[self.view.chosen].run_id)

    def action_copy_prompt(self) -> None:
        if self.runs:
            self.app.copy_to_clipboard(self.runs[self.view.chosen].topic)
            self.app.notify("The prompt is copied", markup=False)

    def _can_go_on(self) -> bool:
        return bool(self.runs) and self.runs[self.view.chosen].run_id in self.open_builds

    def action_go_on(self) -> None:
        if not self._can_go_on():
            return
        try:
            session = self.app.desk.resume(self.runs[self.view.chosen].run_id)
        except Exception as error:  # its folder may be gone, or no model ready
            self.app.notify(f"That build cannot go on: {error}", severity="error", markup=False)
            return
        self.app.begin(session)

    def play(self, run_id: str) -> None:
        self._open(self.app.begin, run_id)

    def _open(self, how: Callable[[RunSession], None], run_id: str) -> None:
        try:
            session = self.app.desk.replay(run_id)
        except Exception as error:  # an old recording may be unreadable; say so and stay here
            self.app.notify(f"That one cannot be played: {error}", severity="error", markup=False)
            return
        how(session)


__all__ = ["HomeScreen", "GuideScreen", "ModelsScreen", "PastScreen"]
