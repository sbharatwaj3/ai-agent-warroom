"""The reveal screen: it plays the unmask, then becomes a calm page to read."""

from __future__ import annotations

import re

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Markdown

from crucible.contracts import AgentId, ChampionBlueprint

from .arena_canvas import BOLD, Canvas, CanvasView
from .lettering import SMALL, draw_banner, name_plate
from .screens import Animated, GraveyardScreen
from .state import ArenaState, clean
from .text import cells, fit, wrap
from .theme import GLYPHS, NAMES, THEMES
from .unmask import AUTHOR, Story, draw_unmask
from .widgets import KeyLine

PAGE = 90  # columns of the reading view


def tidy(markdown: str) -> str:
    """A model's document made to sit under our own headings: its title, which repeats the name above it, is
    dropped, and the rest starts at the second level."""
    fences = re.split(r"(^```.*?^```)", markdown.strip(), flags=re.M | re.S)
    prose = fences[::2]
    levels = [len(m) for part in prose for m in re.findall(r"^(#+) ", part, re.M)]
    if levels.count(1) == 1 and prose[0].startswith("# ") and len(levels) > 1:
        prose[0] = prose[0].partition("\n")[2].lstrip("\n")
        levels.remove(1)
    down = "#" * max(0, 2 - min(levels, default=2))
    fences[::2] = [re.sub(r"^(#+ )", rf"{down}\1", part, flags=re.M) for part in prose]
    return "".join(fences).strip()


def saved_in(path: str, width: int) -> str:
    """The folder's own name matters most, so a long path loses its beginning."""
    whole = f"Saved in {path}"
    if cells(whole) <= width:
        return whole
    folder = re.search(r"[\\/][^\\/]*$", path.rstrip("\\/"))
    end = folder.group() if folder else path
    room = width - len("Saved in …")
    return "Saved in …" + (end if cells(end) <= room else end[-room:])


class Unveil(CanvasView):
    """The show while it runs, and a quiet title block once it has settled."""

    def paint(self, c: Canvas) -> None:
        screen: RevealScreen = self.screen
        if screen.settled:
            self._title(c, screen)
        else:
            draw_unmask(c, self.app.mode, screen.story, screen.age, self.app.now)

    @staticmethod
    def rows(screen: RevealScreen, width: int) -> int:
        """How many rows the title block needs in a window this wide."""
        w = min(PAGE, width - 6)
        name = 3 if name_plate(screen.story.name, w, 4, ((SMALL, 1),)) else 1
        return 1 + name + len(wrap(clean(screen.blueprint.tagline), w, 3)) + 2

    def _title(self, c: Canvas, screen: RevealScreen) -> None:
        t, b = THEMES[self.app.mode], screen.blueprint
        c.clear(t.bg)
        w = min(PAGE, c.w - 6)
        x = max(3, (c.w - PAGE - 2) // 2 - 1)
        if plate := name_plate(screen.story.name, w, 4, ((SMALL, 1),)):
            draw_banner(c, x, 2, plate[2][0], t.accent, SMALL)
            y = 4
        else:
            c.text(x, 1, fit(screen.story.name, w), t.accent, attr=BOLD)
            y = 2
        for line in wrap(clean(b.tagline), w, 3):
            c.text(x, y, line, t.text)
            y += 1
        end = x
        fix = screen.story.fix
        for agent, did in ((b.origin_agent, "wrote it"), (fix[0].agent if fix else None, "forced the fix")):
            if agent:
                end = c.text(end, y, f"{GLYPHS[agent]} {NAMES[agent]}", t.agents[agent][0], attr=BOLD)
                version = screen.state.agents[agent].model if agent in screen.state.agents else ""
                end = c.text(end, y, f" {version} {did}   ".replace("  ", " ", 1), t.dim)
        if screen.state.mock:
            c.text(end, y, "demo", t.accent)
        if screen.state.export_dir:
            c.text(x, y + 1, saved_in(clean(screen.state.export_dir), w), t.dim)


class RevealScreen(Animated):
    BINDINGS = [
        Binding("enter", "build_it", show=False),
        Binding("b", "build", show=False),
        Binding("c", "copy", show=False),
        Binding("g", "graveyard", show=False),
        Binding("r", "reel", show=False),
        Binding("h", "home", show=False),
        Binding("escape", "app.back_to_arena", show=False),
        Binding("q", "app.quit", show=False),
    ]

    def __init__(self, state: ArenaState, opened: float):
        super().__init__()
        self.state, self.opened = state, opened
        self.blueprint = ChampionBlueprint.model_validate(state.unmasked["blueprint"])
        self.story = Story(
            clean(self.blueprint.codename), self.blueprint.origin_agent, list(state.agents), state.fix()
        )
        self.settled = False
        self.showing_build = False

    def compose(self) -> ComposeResult:
        self.unveil = Unveil(id="unveil")
        yield self.unveil
        with VerticalScroll(id="reading", classes="page"):
            yield Markdown(self.page(), open_links=False)
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        super().on_mount()
        if self.app.still:
            self.settle()

    # --- what it says ------------------------------------------------------------------------------

    def page(self) -> str:
        b = self.blueprint
        if self.showing_build:
            return b.build_prompt_markdown
        parts = [b.executive_pitch, "## Why it won", b.why_it_won, tidy(b.architecture_markdown)]
        for title, items in (("What you asked for", b.directives_honored), ("Sources", b.sources)):
            if items:
                parts += [f"## {title}", "\n".join(f"- {item}" for item in items)]
        return "\n\n".join([*parts, "## Who wrote what", self._authors()])

    def _authors(self) -> str:
        rows = ["| Idea | Written by | In the end |", "| --- | --- | --- |"]
        for concept in sorted(self.state.concepts.values(), key=lambda k: k.slot):
            agent = AgentId(self.state.unmasked["authors"][concept.slot])
            author = f"{NAMES[agent]} {self.state.agents[agent].model}".strip() if agent in self.state.agents else NAMES[agent]
            end = "won" if concept.slot == self.state.champion else "lost the vote" if concept.alive else "given up"
            name = concept.codename.replace("|", "\\|")
            rows.append(f"| {name} | {author} | {end} |")
        return "\n".join(rows)

    # --- time ------------------------------------------------------------------------------------

    @property
    def age(self) -> float:
        return self.app.now - self.opened

    def picture(self) -> CanvasView:
        return self.unveil

    def moving(self) -> bool:
        return not self.settled

    def frame(self) -> None:
        if not self.settled and self.age > self.story.length:
            self.settle()
        super().frame()
        self.show_keys()

    def settle(self) -> None:
        self.settled = True
        self.add_class("settled")
        self._fit_title()
        self.query_one("#reading").focus()
        self.show_keys()
        self.call_after_refresh(self.unveil.redraw)

    def _fit_title(self) -> None:
        if self.settled:
            self.unveil.styles.height = Unveil.rows(self, self.app.size.width)

    def on_resize(self) -> None:
        self._fit_title()

    def on_key(self, event) -> None:
        """The first key names the author, the next opens the page."""
        if self.settled or event.key in ("escape", "q"):
            return
        event.stop()
        event.prevent_default()
        if self.age < AUTHOR:
            self.opened = self.app.now - AUTHOR
            self.tick()
        else:
            self.settle()

    def keys(self) -> list[tuple[str, str]]:
        if not self.settled:
            return [("any key", "name the author" if self.age < AUTHOR else "open the blueprint")]
        what = "blueprint" if self.showing_build else "build prompt"
        out = [("Enter", "watch it being built" if self.state.mock else "build it")] if self.app.can_build else []
        out += [("b", what), ("c", "copy this page"), ("r", "replay the debate")]
        if self.state.graveyard():
            out.append(("g", "graveyard"))
        return [*out, ("Esc", "arena"), *([("h", "home")] if self.app.can_go_home else []), ("q", "quit")]

    def check_action(self, action: str, parameters: tuple) -> bool:
        if action in ("build", "copy", "graveyard", "reel"):
            return self.settled
        if action == "build_it":
            return self.settled and self.app.can_build
        if action == "home":
            return self.settled and self.app.can_go_home
        return True

    # --- keys -------------------------------------------------------------------------------------

    async def action_build(self) -> None:
        self.showing_build = not self.showing_build
        await self.query_one(Markdown).update(self.page())
        self.query_one("#reading").scroll_home(animate=False)
        self.show_keys()

    def action_build_it(self) -> None:
        self.app.build_this()

    def action_copy(self) -> None:
        self.app.copy_to_clipboard(self.page())
        self.app.notify("Build prompt copied" if self.showing_build else "Blueprint copied", markup=False)

    def action_graveyard(self) -> None:
        self.app.push_screen(GraveyardScreen(self.state))

    async def action_home(self) -> None:
        self.app.run_worker(self.app.go_home(), exit_on_error=False)

    def action_reel(self) -> None:
        self.app.play_reel()
