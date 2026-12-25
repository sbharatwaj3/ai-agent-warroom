"""The first screen: what should they fight about, and in which room."""

from __future__ import annotations

from rich.style import Style
from rich.text import Text
from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.message import Message
from textual.reactive import reactive
from textual.widgets import Button, Input, Label, Static, TextArea

from crucible.contracts import ArenaMode, IdeationBrief

from .arena_canvas import BOLD, Canvas, CanvasView
from .previews import CHARACTER, draw_preview, draw_wordmark
from .screens import Animated, hexes
from .stages import MODE_NAMES
from .text import wrap
from .theme import THEMES
from .widgets import KeyLine

EFFORTS = ("standard", "high", "max")


class Front(CanvasView):
    """The wordmark and what the program does."""

    def paint(self, c: Canvas) -> None:
        t, x = THEMES[self.app.mode], 4 if c.w < 130 else 20
        c.clear(t.bg)
        width = draw_wordmark(c, x, 1, self.app.mode, self.app.now)
        room = c.w - x - width - 8
        for i, line in enumerate(wrap("Three models pitch, attack and kill ideas blind until one is left.", min(room, 40), 4)):
            c.text(x + width + 4, 1 + i, line, t.dim)


class ModePicker(CanvasView, can_focus=True):
    """Four rooms side by side, each alive in its own colours."""

    BINDINGS = [Binding("left", "step(-1)", show=False), Binding("right,space", "step(1)", show=False)]

    def paint(self, c: Canvas) -> None:
        t = THEMES[self.app.mode]
        c.clear(t.bg)
        gap = 2
        w = (c.w - 3 * gap) // 4
        high = c.h - (4 if c.w < 110 else 5) - 1
        for i, mode in enumerate(ArenaMode):
            x, chosen = i * (w + gap), mode is self.app.mode
            draw_preview(c, x, 0, w, high, mode, self.app.now if chosen else i * 3.0, 0.0 if chosen else 0.3)
            ink = t.accent if chosen else t.dim
            c.text(x, high, ("● " if chosen else "○ ") + MODE_NAMES[mode], ink, attr=BOLD if chosen else 0)
            for k, line in enumerate(wrap(CHARACTER[mode], w - 2, 3)):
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

    def __init__(self, options: tuple[str, ...], index: int, **kw):
        super().__init__(**kw)
        self.options = options
        self.set_reactive(Choice.index, index)

    @property
    def value(self) -> str:
        return self.options[self.index]

    def render(self) -> Text:
        t = THEMES[self.app.mode]
        out = Text(no_wrap=True)
        for i, option in enumerate(self.options):
            chosen = i == self.index
            color = t.accent if chosen and self.has_focus else t.text if chosen else t.dim
            mark = "● " if chosen else "○ "
            here = chosen and self.has_focus  # underlined too, so the focus is not carried by colour alone
            out.append(mark + option, Style(color=hexes(color), bold=chosen, underline=here)).append("   ")
        return out

    def action_step(self, by: int) -> None:
        self.index = (self.index + by) % len(self.options)

    def on_click(self) -> None:
        self.action_step(1)


class BriefScreen(Animated):
    BINDINGS = [
        Binding("ctrl+s", "start", show=False, priority=True),
        Binding("escape", "app.quit", show=False),
    ]

    def compose(self) -> ComposeResult:
        blank = IdeationBrief(topic="-")
        self.front = Front(id="front")
        yield self.front
        with VerticalScroll(id="form", can_focus=False):
            with Horizontal(classes="field first"):
                yield Label("Topic")
                yield Input(placeholder="What should they fight about?", id="topic", compact=True)
            with Horizontal(classes="field"):
                yield Label("Domain")
                yield Input(placeholder="general (default)", id="domain", compact=True)
            with Horizontal(classes="field"):
                yield Label("It must")
                yield TextArea(placeholder="Constraints, one per line", id="constraints", compact=True)
            with Horizontal(classes="field"):
                yield Label("It must not be")
                yield TextArea("\n".join(blank.kill_list), id="kill", compact=True)
            self.picker = ModePicker(id="mode")
            yield self.picker
            with Horizontal(classes="field choices"):
                yield Label("Web research")
                yield Choice(("on", "off"), 0 if blank.web_research else 1, id="web")
                yield Label("Effort", id="effort-label")
                yield Choice(EFFORTS, EFFORTS.index(blank.effort), id="effort")
            with Horizontal(id="go"):
                yield Button("Start the debate", id="start", compact=True)
                yield Static("A real run takes 15 to 20 minutes.", id="trouble")
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one("#topic").focus()

    def picture(self) -> CanvasView:
        return self.front

    def frame(self) -> None:
        super().frame()
        self.picker.redraw()

    def moving(self) -> bool:
        return True

    def restage(self) -> None:
        super().restage()
        for choice in self.query(Choice):
            choice.refresh()

    def keys(self) -> list[tuple[str, str]]:
        out = [("Tab", "next field")]
        if isinstance(self.focused, (ModePicker, Choice)):
            out.append(("← →", "change"))
        return [*out, ("Ctrl+S", "start"), ("Esc", "quit")]

    def on_descendant_focus(self) -> None:
        for field in self.query(".field"):
            field.set_class(self.focused in field.children, "here")
        self.show_keys()

    def on_input_submitted(self) -> None:
        self.focus_next()

    @on(Button.Pressed)
    def _pressed(self) -> None:
        self.action_start()

    def brief(self) -> IdeationBrief:
        def lines(name: str) -> list[str]:
            return [line.strip() for line in self.query_one(name, TextArea).text.splitlines() if line.strip()]

        return IdeationBrief(
            topic=self.query_one("#topic", Input).value,
            domain=self.query_one("#domain", Input).value.strip() or "general",
            constraints=lines("#constraints"),
            kill_list=lines("#kill"),
            mode=self.app.mode,
            web_research=self.query_one("#web", Choice).value == "on",
            effort=self.query_one("#effort", Choice).value,
        )

    def action_start(self) -> None:
        trouble = self.query_one("#trouble", Static)
        if not self.query_one("#topic", Input).value.strip():
            trouble.add_class("wrong")
            trouble.update(Text("Say what they should fight about first."))
            self.query_one("#topic").focus()
            return
        try:
            self.app.start(self.brief())
        except Exception as error:  # a launch can fail for reasons only its message explains
            trouble.add_class("wrong")
            trouble.update(Text(f"Could not start: {error}"))
