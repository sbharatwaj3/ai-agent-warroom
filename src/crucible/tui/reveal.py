"""The unmask: the one big moment, then a calm page to read."""

from __future__ import annotations

from math import sin

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Markdown

from crucible.contracts import AgentId, AgentVisualState, ChampionBlueprint

from .arena_canvas import BOLD, Canvas, CanvasView, mix
from .icons import draw_emblem
from .lettering import BIG, SMALL, banner_width, draw_banner, name_plate
from .screens import Animated, GraveyardScreen
from .state import ArenaState, clean, ease
from .text import fit, wrap
from .theme import GLYPHS, NAMES, THEMES, Theme
from .widgets import KeyLine, centre

FILL, COOL, ORIGIN, CRITIC, SETTLE = 1.9, 0.9, 3.0, 4.6, 9.0  # seconds into the show
GOLD, WHITE_HOT = 0xE8B048, 0xFFF3DC


class Unveil(CanvasView):
    """The show while it runs, and a quiet title block once it has settled."""

    def paint(self, c: Canvas) -> None:
        screen: RevealScreen = self.screen
        t = THEMES[self.app.mode]
        c.clear(t.bg)
        if screen.settled:
            self._title(c, t, screen)
        else:
            self._show(c, t, screen, self.app.now - screen.opened)

    def _title(self, c: Canvas, t: Theme, screen: RevealScreen) -> None:
        b, x = screen.blueprint, max(2, (c.w - 92) // 2) - 1  # the page below gives a column to its scrollbar
        w = min(92, c.w - 4)
        plate = name_plate(clean(b.codename), w, 4, ((SMALL, 1),))
        y = 1
        if plate:
            draw_banner(c, x, 2, plate[2][0], t.accent, SMALL)
            y = 4
        else:
            c.text(x, 1, fit(clean(b.codename), w), t.accent, attr=BOLD)
            y = 2
        c.text(x, y, fit(clean(b.tagline), w), t.text)
        end = x
        for agent, did in screen.credits():
            end = c.text(end, y + 1, f"{GLYPHS[agent]} {NAMES[agent]}", t.agents[agent][0], attr=BOLD)
            end = c.text(end, y + 1, f" {did}   ", t.dim)
        if screen.state.mock:
            c.text(end, y + 1, "mock run", t.accent)
        if screen.state.export_dir:
            c.text(x, y + 2, fit(f"Saved in {screen.state.export_dir}", w), t.dim)

    def _show(self, c: Canvas, t: Theme, screen: RevealScreen, age: float) -> None:
        roomy = c.w >= 130 and c.h >= 36
        name = clean(screen.blueprint.codename)
        plate = name_plate(name, c.w - 8, c.h // 3, ((BIG, 2), (BIG, 1), (SMALL, 1)))
        rows = plate[0].height * plate[1] * len(plate[2]) // 2 + len(plate[2]) if plate else 2
        top = max(2, (c.h - rows - (20 if roomy else 17)) // 2)
        cooled = ease((age - FILL) / COOL)
        if plate:
            font, scale, lines = plate
            step = font.height * scale + 2
            height = len(lines) * step - 2
            surface = height * (1 - ease(age / FILL)) - 2 * ease(age / FILL)  # ends above the brim, ripples and all
            if age < FILL:
                self._stream(c, top * 2 + surface, age)
            for k, line in enumerate(lines):
                x = (c.w - banner_width(line, font, scale)) // 2

                def shade(px: int, py: int, k: int = k) -> int:
                    depth = k * step + py - surface - 0.8 * sin(px * 0.35 + age * 7)
                    if depth < 0:
                        return t.line
                    return mix(mix(WHITE_HOT, GOLD, depth / 5), t.accent, cooled)

                draw_banner(c, x, top * 2 + k * step, line, shade, font, scale)
            y = top + (height + 1) // 2
        else:
            y = top + 1
            centre(c, 0, c.w, top, fit(name, c.w - 4), mix(t.line, t.accent, ease(age / FILL)), attr=BOLD)
        y += 2 if roomy else 1
        if age > FILL:
            centre(c, 0, c.w, y, fit(clean(screen.blueprint.tagline), c.w - 8), mix(t.bg, t.text, cooled))
        y += 3 if roomy else 2
        credits = screen.credits()
        if age > ORIGIN:
            agent, did = credits[0]
            self._resolve(c, (c.w - 9) // 2, y, agent, t, (age - ORIGIN) / 1.0)
            label = f"{NAMES[agent]} {did}"
            centre(c, 0, c.w, y + 6, label, t.agents[agent][0], attr=BOLD)
        if age > CRITIC and len(credits) > 1:
            agent, did = credits[1]
            hit = screen.saving_hit(agent)
            y += 9 if roomy else 8
            head = f"{GLYPHS[agent]} {NAMES[agent]} {did}" + (f" with “{hit.tag.lower()}”" if hit else "")
            centre(c, 0, c.w, y, head, t.agents[agent][0], attr=BOLD)
            if hit:
                for i, line in enumerate(wrap(hit.argument, min(76, c.w - 8), max(1, min(4, c.h - y - 2)))):
                    centre(c, 0, c.w, y + 1 + i, line, t.text)

    @staticmethod
    def _stream(c: Canvas, surface: float, age: float) -> None:
        """Metal falling from the crucible's lip into the mould."""
        x = c.w // 2
        for y in range(int(min(surface, age * 60))):
            sway = round(0.8 * sin(y * 0.4 - age * 14))
            for dx in (0, 1):
                c.px(x + dx + sway, y, WHITE_HOT if dx else GOLD)

    @staticmethod
    def _resolve(c: Canvas, x: int, y: int, agent: AgentId, t: Theme, k: float) -> None:
        """The origin's emblem assembles out of scattered pixels."""
        tile = Canvas(9, 5)
        tile.clear(t.bg)
        draw_emblem(tile, 0, 0, agent, AgentVisualState.DONE, t, 0.0)
        for i in range(90):
            px, py = i % 9, i // 9
            cell = (py >> 1) * 9 + px
            color = t.bg if tile.ch[cell] != "▀" else tile.bg[cell] if py & 1 else tile.fg[cell]
            if color != t.bg:
                own = ease(k * 1.8 - (i * 37 % 90) / 90 * 0.8)
                away = (1 - own) * 26
                dx, dy = away * sin(i * 2.4), away * 0.5 * sin(i * 3.9 + 1)
                c.px(round(x + px + dx), round(y * 2 + py + dy), mix(t.bg, t.agents[agent][0], own))


class RevealScreen(Animated):
    BINDINGS = [
        Binding("b", "build", show=False),
        Binding("c", "copy", show=False),
        Binding("g", "graveyard", show=False),
        Binding("r", "reel", show=False),
        Binding("escape", "app.back_to_arena", show=False),
        Binding("q", "app.quit", show=False),
    ]

    def __init__(self, state: ArenaState, opened: float):
        super().__init__()
        self.state, self.opened = state, opened
        self.blueprint = ChampionBlueprint.model_validate(state.unmasked["blueprint"])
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

    def credits(self) -> list[tuple[AgentId, str]]:
        b = self.blueprint
        out = [(b.origin_agent, "wrote it")]
        if b.saving_critic_agent:
            out.append((b.saving_critic_agent, "saved it"))
        return out

    def saving_hit(self, critic: AgentId):
        slot = self.state.champion or self.blueprint.champion_slot
        return next((h for h in reversed(self.state.hits) if h.slot == slot and h.agent is critic), None)

    def page(self) -> str:
        b = self.blueprint
        if self.showing_build:
            return b.build_prompt_markdown
        parts = [b.executive_pitch, "## Why it won", b.why_it_won, b.architecture_markdown]
        for title, items in (("What you asked for", b.directives_honored), ("Sources", b.sources)):
            if items:
                parts += [f"## {title}", "\n".join(f"- {item}" for item in items)]
        return "\n\n".join(parts)

    # --- time ------------------------------------------------------------------------------------

    def picture(self) -> CanvasView:
        return self.unveil

    def moving(self) -> bool:
        return not self.settled

    def frame(self) -> None:
        if not self.settled and self.app.now - self.opened > SETTLE:
            self.settle()
        super().frame()

    def settle(self) -> None:
        self.settled = True
        self.add_class("settled")
        self.query_one("#reading").focus()
        self.show_keys()
        self.call_after_refresh(self.unveil.redraw)

    def on_key(self, event) -> None:
        if not self.settled and event.key not in ("escape", "q"):
            event.stop()
            event.prevent_default()
            self.settle()

    def keys(self) -> list[tuple[str, str]]:
        if not self.settled:
            return [("any key", "skip to the blueprint")]
        what = "blueprint" if self.showing_build else "build prompt"
        out = [("b", what), ("c", "copy this page"), ("r", "replay the debate")]
        if self.state.graveyard():
            out.append(("g", "graveyard"))
        return [*out, ("Esc", "arena"), ("q", "quit")]

    def check_action(self, action: str, parameters: tuple) -> bool:
        if action in ("build", "copy", "graveyard", "reel"):
            return self.settled
        return True

    # --- keys -------------------------------------------------------------------------------------

    async def action_build(self) -> None:
        self.showing_build = not self.showing_build
        await self.query_one(Markdown).update(self.page())
        self.query_one("#reading").scroll_home(animate=False)
        self.show_keys()

    def action_copy(self) -> None:
        self.app.copy_to_clipboard(self.page())
        self.app.notify("Build prompt copied" if self.showing_build else "Blueprint copied", markup=False)

    def action_graveyard(self) -> None:
        self.app.push_screen(GraveyardScreen(self.state))

    def action_reel(self) -> None:
        self.app.play_reel()
