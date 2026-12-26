"""Ordering a build without a debate: from a plan the user has, or as something new in a project of theirs."""

from __future__ import annotations

from pathlib import Path

from rich.style import Style
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Input, Label, Static

from crucible.contracts import AGENT_NAMES, PipelineEntryKind

from .ask import AskScreen, Choice, PromptBox
from .screens import hexes
from .stages import MODE_NAMES
from .text import wrap

PLAN, PROJECT = "a plan I have", "something new in my project"
NOTES = {
    PLAN: "In a new folder.",
    PROJECT: "On its own branch.",
}
LIMIT = 400_000  # characters of a plan worth reading


class OrderScreen(AskScreen):
    STEPS = ("What to build", "Who builds it", "The room", "Check and start")
    WHO = "Who should build it?"

    def what(self) -> ComposeResult:
        yield Static("What should be built?", classes="head")
        with Horizontal(classes="field"):
            yield Label("Build")
            yield Choice(tuple(NOTES), 0, NOTES, id="kind")
        with Horizontal(classes="field"):
            yield Label("File or folder")
            yield Input(placeholder="a plan as a text file, or the folder of your project", id="place", compact=True)
        yield PromptBox(placeholder="Or write it here: what it should do, for whom, and what matters most.", id="topic", compact=True)
        yield Static("No idea yet? Go back and ask a question first: the winner of a debate can be built with one key.", classes="hint")

    def afterwards(self) -> ComposeResult:
        yield from ()

    def keys(self) -> list[tuple[str, str]]:
        if self.step:
            return super().keys()
        here = self.focused.id if self.focused else ""
        if here == "topic":
            return [("Enter", "next step"), ("Ctrl+J", "new line"), ("Tab", "next field"), ("Esc", "back")]
        change = [("← →", "change")] if here == "kind" else []
        return [*change, ("Tab", "next field"), ("Ctrl+S", "next step"), ("Esc", "back")]

    def on_input_submitted(self) -> None:
        self.action_next()

    # --- reading the form --------------------------------------------------------------------------

    @property
    def for_project(self) -> bool:
        return self.query_one("#kind", Choice).value == PROJECT

    @property
    def place(self) -> Path | None:
        words = self.query_one("#place", Input).value.strip().strip('"')
        return Path(words).expanduser() if words else None

    def words(self) -> str:
        return self.query_one("#topic", PromptBox).text.strip()

    def missing(self) -> str:
        place = self.place
        if self.for_project:
            if not place or not place.is_dir():
                return "Name the folder of your project first." if not place else f"There is no folder {place}."
            return "" if self.words() else "Write what should be new in it."
        if place and not place.is_file():
            return f"There is no file {place}."
        return "" if place or self.words() else "Name a file with your plan, or write what you want."

    def spec(self) -> str:
        parts = [self.words()]
        if not self.for_project and self.place:
            parts.insert(0, self.place.read_text(encoding="utf-8", errors="replace")[:LIMIT])
        return "\n\n".join(filter(None, parts))

    def _review(self) -> None:
        t = self.palette
        ink, dim = Style(color=hexes(t.text)), Style(color=hexes(t.dim))
        out = Text().append("Ready to plan\n\n", Style(color=hexes(t.accent), bold=True))
        room = max(20, self.app.size.width - (40 if self.app.size.width >= 130 else 8))
        names = [f"{AGENT_NAMES[p.family]} {p.label}".strip() for p in self.picks()]
        who = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
        where = f"Something new in {self.place}, on a branch of its own." if self.for_project else "A new project in a folder of its own."
        for line in (where, f"{who}. {MODE_NAMES[self.app.mode]}, {self.query_one('#effort', Choice).value} thinking."):
            for row in wrap(line, room, 2):
                out.append(row + "\n", ink)
        if len(names) == 1:
            out.append("With only one model, copies of it build and attack. That finds less than a real rival.\n", ink)
        out.append("\nFirst one model makes a plan of the parts. Nothing is built before you have seen it and said yes.", dim)
        self.query_one("#summary", Static).update(out)
        self.query_one("#prompt", Static).update(Text(self.spec(), dim))

    def launch(self) -> None:
        kind = PipelineEntryKind.FEAT if self.for_project else PipelineEntryKind.BUILD
        session = self.app.desk.build(
            kind, self.spec(), folder=str(self.place.resolve()) if self.for_project else "", picks=self.picks(), mode=self.app.mode,
            effort=self.query_one("#effort", Choice).value,
        )  # fmt: skip
        self.app.begin(session)

    def _remember(self) -> None:
        saved = self.app.desk.settings
        saved.off = [c.family for c in self.chairs if c.ready and not c.on]
        saved.models |= {c.family: c.option.id for c in self.chairs if c.option}
        saved.mode, saved.effort = self.app.mode, self.query_one("#effort", Choice).value
        self.app.desk.save()
