"""Asking, one thing at a time: your prompt, who debates it, in which room, then check and send."""

from __future__ import annotations

from dataclasses import dataclass, field

from rich.style import Style
from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.reactive import reactive
from textual.widgets import Button, ContentSwitcher, Label, Static, TextArea

from crucible.contracts import FAMILIES, AgentId, AgentVisualState, ArenaMode, IdeationBrief
from crucible.providers.catalog import ModelOption
from crucible.providers.registry import Pick, describe

from .arena_canvas import BOLD, Canvas, CanvasView
from .icons import WIDTH, draw_emblem
from .previews import CHARACTER, draw_preview
from .screens import Animated, hexes
from .stages import MODE_NAMES
from .story import step_note
from .text import wrap
from .theme import NAMES, THEMES
from .widgets import KeyLine, centre

STEPS = ("Your prompt", "Who debates", "The room", "Check and send")
EFFORTS = ("standard", "high", "max")
EFFORT_WORDS = {
    "standard": "Quicker, and uses less of your plans.",
    "high": "The usual choice.",
    "max": "The models think longest. Slow, and uses the most.",
}
# (what kind of question it is, its short form for the list, the prompt itself). They double as lessons: each one says what
# was tried, what matters and what there is to work with.
EXAMPLES = (
    ("Fix something", "Friday night dies in the group chat",
     "Every Friday my six friends and I spend an hour in the group chat deciding what to do, and then nobody does anything. "
     "Polls and shared calendars did not help. Find something that gets us out of the door by seven."),
    ("Build something", "One weekend, and strangers say “wait, show me that again”",
     "I can program a little and I have one free weekend. Give me something to build that makes people say “wait, show me that "
     "again”. I like cooking, old maps and music, but surprise me. It has to run on an ordinary laptop and cost nothing."),
    ("Rescue an idea", "Neighbours sharing leftovers, if only they trusted each other",
     "My idea: neighbours give away leftovers instead of throwing them out. Two things worry me. Nobody trusts food from a "
     "stranger, and it is useless until half the street takes part. Find the version that works, or a better answer to the same waste."),
    ("Plan something", "A 40th birthday for somebody who hates attention",
     "My sister turns 40 in six weeks. She hates being the centre of attention and loves puzzles, long walks and terrible films. "
     "There are 15 of us, 300 euros and one Saturday. Plan a day she will still talk about in ten years."),
    ("Start something", "A small business on two evenings a week",
     "I have two evenings a week, 500 euros and good hands: I repair bikes and furniture for friends. I want to earn something with "
     "that by the end of next month, without followers, ads or selling a course. What should I start?"),
)  # fmt: skip


class PromptBox(TextArea):
    """Enter goes on, as in any AI chat; Ctrl+J starts a new line."""

    async def _on_key(self, event) -> None:
        if event.key == "enter":
            event.stop()
            event.prevent_default()
            self.screen.action_next()
        elif event.key in ("ctrl+j", "shift+enter"):
            event.stop()
            event.prevent_default()
            self.insert("\n")
        else:
            await super()._on_key(event)


class Examples(Static, can_focus=True):
    """Prompts to borrow."""

    BINDINGS = [
        Binding("up", "move(-1)", show=False), Binding("down", "move(1)", show=False),
        Binding("enter,space", "take", show=False),
    ]  # fmt: skip
    index = reactive(0)

    def render(self) -> Text:
        t = THEMES[self.app.mode]
        out = Text("Or start from one of these, and change it as you like:\n", Style(color=hexes(t.dim)), no_wrap=True, overflow="ellipsis")
        for i, (kind, short, _) in enumerate(EXAMPLES):
            here = self.has_focus and i == self.index
            out.append("› " if here else "  ", Style(color=hexes(t.accent), bold=True))
            out.append(f"{kind:<17}", Style(color=hexes(t.accent if here else t.text)))
            out.append(short + "\n", Style(color=hexes(t.accent if here else t.dim), underline=here))
        return out

    def action_move(self, by: int) -> None:
        self.index = (self.index + by) % len(EXAMPLES)

    def action_take(self) -> None:
        self.screen.borrow(EXAMPLES[self.index][2])

    def on_click(self, event) -> None:
        if 1 <= event.y <= len(EXAMPLES):
            self.index = event.y - 1
            self.action_take()


@dataclass
class Chair:
    """One family in the line-up."""

    family: AgentId
    ready: bool
    on: bool
    options: list[ModelOption] = field(default_factory=list)
    index: int = 0

    @property
    def option(self) -> ModelOption | None:
        return self.options[self.index] if self.options else None

    @property
    def pick(self) -> Pick:
        return Pick(self.family, self.option.id, self.option.label) if self.option else Pick(self.family)


class LineUp(CanvasView, can_focus=True):
    """Three chairs: in or out, and which version sits in each."""

    BINDINGS = [
        Binding("left", "move(-1)", show=False), Binding("right", "move(1)", show=False),
        Binding("up", "version(-1)", show=False), Binding("down", "version(1)", show=False),
        Binding("space", "toggle", show=False),
    ]  # fmt: skip
    here = 0

    @property
    def chairs(self) -> list[Chair]:
        return self.screen.chairs

    def paint(self, c: Canvas) -> None:
        t = THEMES[self.app.mode]
        c.clear(t.bg)
        gap = 2
        each = (c.w - 2 * gap) // 3
        for i, chair in enumerate(self.chairs):
            x, here = i * (each + gap), i == self.here and self.has_focus
            c.fill(x, 0, each, c.h, t.raised if chair.on else t.bg)
            for k in range(each):
                c.px(x + k, 0, t.accent if here else t.agents[chair.family][0] if chair.on else t.line)
            look = AgentVisualState.THINKING if chair.on and here else AgentVisualState.DONE if chair.on else AgentVisualState.ERROR
            draw_emblem(c, x + (each - WIDTH[True]) // 2, 2, chair.family, look, t, self.app.now)
            y = 8
            name = t.agents[chair.family][0] if chair.on else t.dim
            centre(c, x, each, y, NAMES[chair.family], name, attr=BOLD)
            if not chair.ready:
                centre(c, x, each, y + 1, "not installed", t.dim)
                centre(c, x, each, y + 3, "see My models", t.dim)
                continue
            centre(c, x, each, y + 1, "● in the debate" if chair.on else "○ sitting out", t.text if chair.on else t.dim)
            label = chair.option.label if chair.option else "looking..."
            if len(chair.options) > 1:
                label = f"‹ {label} ›" if not here else f"▴ {label} ▾"
            centre(c, x, each, y + 3, label, t.accent if here else t.text if chair.on else t.dim, attr=BOLD)
            if chair.option:
                for k, line in enumerate(wrap(chair.option.note, each - 4, 2)):
                    centre(c, x, each, y + 4 + k, line, t.dim)

    def action_move(self, by: int) -> None:
        self.here = (self.here + by) % 3
        self.screen.changed()

    def action_version(self, by: int) -> None:
        chair = self.chairs[self.here]
        if chair.options:
            chair.index = (chair.index + by) % len(chair.options)
        self.screen.changed()

    def action_toggle(self) -> None:
        chair = self.chairs[self.here]
        if chair.ready:
            chair.on = not chair.on
        self.screen.changed()

    def on_click(self, event) -> None:
        at = min(2, event.x * 3 // max(1, self.size.width))
        if at == self.here:
            self.action_version(1) if event.y >= 11 else self.action_toggle()
        else:
            self.here = at
            self.screen.changed()


class ModePicker(CanvasView, can_focus=True):
    """Four rooms side by side, each alive in its own colours."""

    BINDINGS = [Binding("left", "step(-1)", show=False), Binding("right,space", "step(1)", show=False)]

    def paint(self, c: Canvas) -> None:
        t = THEMES[self.app.mode]
        c.clear(t.bg)
        gap = 2
        w = (c.w - 3 * gap) // 4
        high = c.h - (6 if c.w < 110 else 5) - 1
        for i, mode in enumerate(ArenaMode):
            x, chosen = i * (w + gap), mode is self.app.mode
            draw_preview(c, x, 0, w, high, mode, self.app.now if chosen else i * 3.0, 0.0 if chosen else 0.3)
            ink = t.accent if chosen else t.dim
            c.text(x, high, ("● " if chosen else "○ ") + MODE_NAMES[mode], ink, attr=BOLD if chosen else 0)
            for k, line in enumerate(wrap(CHARACTER[mode], w - 2, 5)):
                c.text(x + 2, high + 1 + k, line, t.text if chosen else t.dim)
            if chosen and self.has_focus:
                c.text(x, c.h - 1, "━" * w, t.accent)

    def action_step(self, by: int) -> None:
        modes = list(ArenaMode)
        self.app.set_mode(modes[(modes.index(self.app.mode) + by) % len(modes)])

    def on_click(self, event) -> None:
        modes = list(ArenaMode)
        self.app.set_mode(modes[min(3, event.x * 4 // max(1, self.size.width))])


class Choice(Static, can_focus=True):
    """One of a few words, changed with the arrow keys or space."""

    BINDINGS = [Binding("left", "step(-1)", show=False), Binding("right,space", "step(1)", show=False)]
    index = reactive(0)

    class Changed(Message):
        pass

    def __init__(self, options: tuple[str, ...], index: int, notes: dict[str, str], **kw):
        super().__init__(**kw)
        self.options, self.notes = options, notes
        self.set_reactive(Choice.index, index)

    @property
    def value(self) -> str:
        return self.options[self.index]

    def render(self) -> Text:
        t = THEMES[self.app.mode]
        out = Text(no_wrap=True, overflow="ellipsis")
        for i, option in enumerate(self.options):
            chosen = i == self.index
            color = t.accent if chosen and self.has_focus else t.text if chosen else t.dim
            mark = "● " if chosen else "○ "
            here = chosen and self.has_focus  # underlined too, so the focus is not carried by colour alone
            out.append(mark + option, Style(color=hexes(color), bold=chosen, underline=here)).append("   ")
        out.append(self.notes[self.value], Style(color=hexes(t.dim)))
        return out

    def action_step(self, by: int) -> None:
        self.index = (self.index + by) % len(self.options)

    def on_click(self) -> None:
        self.action_step(1)


class Trail(CanvasView):
    """Which of the four steps this is."""

    def paint(self, c: Canvas) -> None:
        t = THEMES[self.app.mode]
        c.clear(t.bg)
        x = 4 if c.w < 130 else 20
        x = c.text(x, 1, "crucible", t.accent, attr=BOLD) + 4
        for i, name in enumerate(self.screen.STEPS):
            here = i == self.screen.step
            mark = "✓" if i < self.screen.step else str(i + 1)
            x = c.text(x, 1, f"{mark} {name}", t.accent if here else t.dim, attr=BOLD if here else 0)
            if i < len(self.screen.STEPS) - 1:
                x = c.text(x, 1, "  ›  ", t.line)


class AskScreen(Animated):
    STEPS = STEPS
    WHO = "Who should debate it?"
    FIRST = "#topic"  # what the first step is about
    BINDINGS = [
        Binding("ctrl+s", "next", show=False, priority=True),
        Binding("enter", "next", show=False),
        Binding("escape", "back", show=False),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.step = 0
        self.chairs: list[Chair] = []

    def compose(self) -> ComposeResult:
        chosen = self.app.desk.settings
        ready = self.app.ready
        self.chairs = [Chair(f, f in ready, f in ready and f not in chosen.off) for f in FAMILIES]
        self.trail = Trail(id="trail")
        yield self.trail
        with ContentSwitcher(initial="step0", id="steps"):
            with VerticalScroll(id="step0", classes="step", can_focus=False):
                yield from self.what()
            with Vertical(id="step1", classes="step"):
                yield Static(self.WHO, classes="head")
                self.lineup = LineUp(id="lineup")
                yield self.lineup
                yield Static(id="table")
            with VerticalScroll(id="step2", classes="step", can_focus=False):
                yield Static("Which room?", classes="head")
                self.picker = ModePicker(id="mode")
                yield self.picker
                with Horizontal(classes="field"):
                    yield Label("Thinking")
                    yield Choice(EFFORTS, EFFORTS.index(chosen.effort), EFFORT_WORDS, id="effort")
                with Horizontal(classes="field"):
                    yield Label("Web research")
                    notes = {"on": "They look up what exists. Better, and slower.", "off": "They use only what they know."}
                    yield Choice(("on", "off"), 0 if chosen.web else 1, notes, id="web")
                yield from self.afterwards()
            with Vertical(id="step3", classes="step"):
                yield Static(id="summary")
                with VerticalScroll(id="exact"):
                    yield Static(id="prompt")
        with Horizontal(id="go"):
            yield Button("Next", id="next", compact=True)
            yield Static(id="trouble")
        yield KeyLine(id="keys")

    def what(self) -> ComposeResult:
        yield Static("What should they work on?", classes="head")
        yield PromptBox(placeholder="Write it the way you would ask any AI. An idea, a problem, a plan, anything.", id="topic", compact=True)
        yield Examples(id="examples")
        yield Static("Only if you like. One per line.", classes="hint")
        with Horizontal(classes="field"):
            yield Label("It must")
            yield TextArea(placeholder="such as: cost less than 20 euros", id="constraints", compact=True)
        with Horizontal(classes="field"):
            yield Label("It must not be")
            yield TextArea("\n".join(IdeationBrief(topic="-").kill_list), id="kill", compact=True)

    def afterwards(self) -> ComposeResult:
        notes = {"stop at the plan": "You get a full plan, and can still have it built later.",
                 "build it": "For ideas that are programs. The winner is built and tested; you see the plan first."}  # fmt: skip
        with Horizontal(classes="field"):
            yield Label("Afterwards")
            yield Choice(tuple(notes), 0, notes, id="then")

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one(self.FIRST).focus()
        self.run_worker(self._find_models, thread=True, exit_on_error=False)
        self.changed()

    def _find_models(self) -> None:
        """In a thread: one of the CLIs takes a second to answer."""
        for chair in self.chairs:
            if chair.ready:
                options = self.app.desk.models(chair.family)
                self.app.call_from_thread(self._offer, chair, options)

    def _offer(self, chair: Chair, options: list[ModelOption]) -> None:
        chair.options = options
        before = self.app.desk.settings.models.get(chair.family)
        chair.index = next((i for i, option in enumerate(options) if before and option.id == before), 0)
        self.changed()
        if self.step == 3:
            self._review()

    # --- the picture -------------------------------------------------------------------------------

    def picture(self) -> CanvasView:
        return self.trail

    def frame(self) -> None:
        super().frame()
        if self.step == 1:
            self.lineup.redraw()
        elif self.step == 2:
            self.picker.redraw()

    def moving(self) -> bool:
        return self.step in (1, 2)

    def restage(self) -> None:
        super().restage()
        for widget in (*self.query(Choice), *self.query(Examples)):
            widget.refresh()
        if self.is_mounted:
            self.changed()

    def changed(self) -> None:
        """Say what the choices so far add up to."""
        t, picks = self.palette, self.picks()
        words = Text(describe(picks) if picks else "Nobody is in yet. Press space to bring one in.", Style(color=hexes(t.text), bold=True))
        if len(picks) == 1:
            words.append("\nBring in a second model for more disagreement.", Style(color=hexes(t.dim), bold=False))
        elif picks and (note := step_note(self.app.mode, len(picks))):
            words.append(f"\n{note}", Style(color=hexes(t.dim), bold=False))
        self.query_one("#table", Static).update(words)
        self.wake()

    def keys(self) -> list[tuple[str, str]]:
        back = ("Esc", "back")
        if self.step == 0:
            if isinstance(self.focused, Examples):
                return [("↑ ↓", "choose"), ("Enter", "use it"), ("Tab", "next field"), back]
            if self.focused and self.focused.id == "topic":
                return [("Enter", "next step"), ("Ctrl+J", "new line"), ("Tab", "examples and rules"), back]
            return [("Tab", "next field"), ("Ctrl+S", "next step"), back]
        if self.step == 1:
            return [("← →", "choose"), ("space", "in or out"), ("↑ ↓", "version"), ("Enter", "next step"), back]
        if self.step == 2:
            return [("← →", "change"), ("Tab", "next field"), ("Enter", "next step"), back]
        return [("Enter", "send it"), ("↑ ↓", "read the whole prompt"), back]

    def on_descendant_focus(self) -> None:
        for box in self.query(".field"):
            box.set_class(self.focused in box.children, "here")
        self.show_keys()

    # --- moving through ----------------------------------------------------------------------------

    def borrow(self, words: str) -> None:
        box = self.query_one("#topic", PromptBox)
        box.text = words
        box.focus()
        box.move_cursor(box.document.end)

    def _go(self, step: int) -> None:
        self.step = step
        self.query_one("#steps", ContentSwitcher).current = f"step{step}"
        self._complain("")
        self.query_one("#next", Button).label = "Send it" if step == 3 else "Next"
        if step == 3:
            self._review()
        self.query_one((self.FIRST, "#lineup", "#mode", "#exact")[step]).focus()
        self.show_keys()
        self.wake()
        self.call_after_refresh(self.tick)

    def _complain(self, words: str) -> None:
        line = self.query_one("#trouble", Static)
        line.set_class(bool(words), "wrong")
        line.update(Text(words))

    @on(Button.Pressed)
    def _pressed(self) -> None:
        self.action_next()

    def action_next(self) -> None:
        if self.step == 0 and (missing := self.missing()):
            self._complain(missing)
            self.query_one("#topic").focus()
        elif self.step == 1 and not self.picks():
            self._complain("At least one model has to take part. Press space to bring one in.")
        elif self.step < 3:
            self._go(self.step + 1)
        else:
            self._send()

    def missing(self) -> str:
        """Why the first step is not finished, if it is not."""
        if self.query_one("#topic", PromptBox).text.strip():
            return ""
        return "Write what they should work on first, or press Tab to borrow an example."

    def action_back(self) -> None:
        if self.step:
            self._go(self.step - 1)
        else:
            self.app.leave_ask()

    # --- what comes out ----------------------------------------------------------------------------

    def picks(self) -> list[Pick]:
        return [chair.pick for chair in self.chairs if chair.on]

    def brief(self) -> IdeationBrief:
        def lines(name: str) -> list[str]:
            return [line.strip() for line in self.query_one(name, TextArea).text.splitlines() if line.strip()]

        return IdeationBrief(
            topic=self.query_one("#topic", PromptBox).text,
            constraints=lines("#constraints"),
            kill_list=lines("#kill"),
            mode=self.app.mode,
            web_research=self.query_one("#web", Choice).value == "on",
            effort=self.query_one("#effort", Choice).value,
        )

    def _review(self) -> None:
        t, brief = self.palette, self.brief()
        ink, dim = Style(color=hexes(t.text)), Style(color=hexes(t.dim))
        out = Text().append("Ready to send\n\n", Style(color=hexes(t.accent), bold=True))
        room = max(20, self.app.size.width - (40 if self.app.size.width >= 130 else 8))
        for line in wrap(brief.topic, room, 3):
            out.append(line + "\n", ink + Style(bold=True))
        web = "with web research" if brief.web_research else "without web research"
        out.append(f"\n{describe(self.picks())}\n", ink)
        out.append(f"{MODE_NAMES[brief.mode]}, {brief.effort} thinking, {web}. Expect 10 to 20 minutes.\n", ink)
        if self.query_one("#then", Choice).value == "build it":
            out.append("Afterwards the winner is built. You see the plan for that first and can still say no.\n", ink)
        out.append("\nThis is the exact text each of them receives first. Your words are under “The brief”.", dim)
        self.query_one("#summary", Static).update(out)
        self.query_one("#prompt", Static).update(Text(self.app.desk.prompt(brief), dim))

    def _remember(self) -> None:
        saved, brief = self.app.desk.settings, self.brief()
        saved.off = [c.family for c in self.chairs if c.ready and not c.on]
        saved.models |= {c.family: c.option.id for c in self.chairs if c.option}
        saved.mode, saved.effort, saved.web = brief.mode, brief.effort, brief.web_research
        self.app.desk.save()

    def launch(self) -> None:
        if self.query_one("#then", Choice).value == "build it":
            self.app.start(self.brief(), self.picks(), build=True)
        else:
            self.app.start(self.brief(), self.picks())

    def _send(self) -> None:
        self._remember()
        try:
            self.launch()
        except Exception as error:  # a launch can fail for reasons only its message explains
            self._complain(f"Could not start: {error}")


