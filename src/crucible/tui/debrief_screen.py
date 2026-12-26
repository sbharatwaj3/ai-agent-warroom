"""How it ended: what stands, where it is, how to start it, who did what, and honestly what still needs the user."""

from __future__ import annotations

from math import sin
from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Markdown

from crucible.contracts import AgentVisualState, PipelineEntryKind

from .arena_canvas import BOLD, Canvas, CanvasView, mix
from .build_state import plain, tests
from .factory_canvas import embers
from .icons import WIDTH, draw_emblem
from .lettering import BIG, SMALL, banner_width, draw_banner, name_plate
from .melt import HOT
from .screens import Animated
from .state import ease
from .text import cells, fit
from .theme import NAMES, THEMES
from .widgets import KeyLine, centre

POUR = 2.2  # seconds the name takes to fill
FEAT = PipelineEntryKind.FEAT


def _cell(words: str) -> str:
    return " ".join(words.replace("|", "\\|").split())


class Headline(CanvasView):
    def paint(self, c: Canvas) -> None:
        screen: DebriefScreen = self.screen
        s, d, t = screen.build, screen.debrief, THEMES[self.app.mode]
        now, age = self.app.now, self.app.now - screen.opened
        c.clear(t.bg)
        roomy = c.h >= 16
        good = d.all_tests_passed and not d.escalated_nodes and not d.blocked_nodes
        y = 1 if roomy else 0
        name = d.project_name.replace("-", " ")
        plate = name_plate(name, c.w - 12, 4 if roomy else 3, ((BIG, 1), (SMALL, 1)) if roomy else ((SMALL, 1),))
        if plate and len(plate[2]) == 1:
            font, scale, (word,) = plate
            wide = banner_width(word, font, scale) or 0
            fill, cool = ease(age / POUR), ease((age - POUR) / 1.6)

            def ink(px: int, py: int) -> int | None:
                line = font.height * (1 - fill) + 0.7 * sin(px * 0.5 + now * 6) * (fill < 1)
                if py < line:
                    return t.line
                hot = HOT if py - line < 1.2 and fill < 1 else mix(0xE0805C, HOT, 0.5 + 0.5 * sin(px * 0.3 - now * 3 + py))
                return mix(hot, t.accent if good else t.damage_text, cool)

            draw_banner(c, (c.w - wide) // 2, y * 2, word, ink, font, scale)
            y += font.rows + 1
        else:
            centre(c, 0, c.w, y, fit(name, c.w - 4), t.accent, attr=BOLD)
            y += 2
        count = f"{tests(d.total_tests_passed)} pass" + ("es" if d.total_tests_passed == 1 else "")
        count = count if d.all_tests_passed else f"{count}, but not all of them"
        stuck = len(d.escalated_nodes) + len(d.blocked_nodes)
        words = f"is built, and {count}" if good else f"{len(d.merged_nodes)} parts stand, {stuck} need you. {count}."
        centre(c, 0, c.w, y, words, t.text, attr=BOLD)
        broke = sum(not v.passed and bool(v.proven_failures or v.reviewer_summary) for v in d.gauntlet_verdicts)
        note = f"{broke} flaw{'s' if broke != 1 else ''} found and fixed before you ever saw {'them' if broke != 1 else 'it'}" if broke and good else ""
        centre(c, 0, c.w, y + 1, note, t.dim)
        y += 3 if roomy else 2
        self._crew(c, y, roomy, screen, t, now)
        if good and age < 9:
            for i, agent in enumerate(s.agents):
                embers(c, c.w * (0.2 + 0.3 * i), c.h * 2, c.w * 0.18, now, i + 60, t.agents[agent][1], 10, 30)

    def _crew(self, c: Canvas, y: int, roomy: bool, screen: DebriefScreen, t, now: float) -> None:
        stats = {q.agent: q for q in screen.debrief.provider_stats}
        agents = [a for a in screen.build.agents.values() if a.id in stats]
        if not agents:
            return
        each = min(44, (c.w - 4) // len(agents))
        x0, size = (c.w - each * len(agents)) // 2, WIDTH[roomy]
        best = max((q.tasks_completed for q in stats.values()), default=0)
        for i, agent in enumerate(agents):
            x, q = x0 + i * each, stats[agent.id]
            draw_emblem(c, x, y, agent.id, AgentVisualState.DRAFTING if q.tasks_completed == best else AgentVisualState.DONE, t, now, roomy)
            tx, main = x + size + 2, t.agents[agent.id][0]
            end = c.text(tx, y, NAMES[agent.id], main, attr=BOLD)
            if end + 1 + cells(agent.model) < x + each:
                c.text(end + 1, y, agent.model, t.dim)
            rows = [("built", q.tasks_completed, main), ("broke", q.gauntlet_kills_proven, t.damage_text)]
            if q.duels_won:
                rows.append(("duels won", q.duels_won, t.accent))
            for k, (what, n, ink) in enumerate(rows[: 4 if roomy else 2]):
                end = c.text(tx, y + 1 + k, "■" * min(n, 8) or "·", ink)
                c.text(end + 1, y + 1 + k, f"{what} {n}" if n else f"{what} nothing", t.text if n else t.dim)


class DebriefScreen(Animated):
    BINDINGS = [
        Binding("p", "summary", show=False),
        Binding("c", "copy", show=False),
        Binding("v", "floor", show=False),
        Binding("escape", "floor", show=False),
        Binding("r", "reel", show=False),
        Binding("m", "mode", show=False),
        Binding("h", "home", show=False),
        Binding("q", "app.quit", show=False),
    ]

    def __init__(self, build, opened: float):
        super().__init__()
        self.build, self.debrief, self.opened = build, build.debrief, opened
        self.showing_summary = False

    def compose(self) -> ComposeResult:
        self.head = Headline(id="headline")
        yield self.head
        with VerticalScroll(id="reading", classes="page"):
            yield Markdown(self.page(), open_links=False)
        yield KeyLine(id="keys")

    def on_mount(self) -> None:
        super().on_mount()
        self.query_one("#reading").focus()

    def on_resize(self) -> None:
        self.head.styles.height = 17 if self.app.size.height >= 40 and self.app.size.width >= 130 else 9

    def picture(self) -> CanvasView:
        return self.head

    def moving(self) -> bool:
        return self.app.now - self.opened < 9

    def restage(self) -> None:
        super().restage()
        self.tick()

    # --- the page ---------------------------------------------------------------------------------

    def _title(self, node: str) -> str:
        part = self.build.parts.get(node)
        return part.title if part else node

    def page(self) -> str:
        d, out = self.debrief, []
        if d.escalated_nodes or d.blocked_nodes:
            out.append("## What needs you")
            for node in d.escalated_nodes:
                part = self.build.parts.get(node)
                reason = part.fact.reason if part else ""
                out.append(f"- **{self._title(node)}** could not be finished. {reason}")
                if part and part.worktree:
                    out.append(f"  Its files, with the test that still fails, are in `{part.worktree}`")
            for node in d.blocked_nodes:
                out.append(f"- **{self._title(node)}** was not started, because something it needs is missing.")
            out.append(f"\nTo try those again: `warroom resume {d.run_id}`")
        if d.entry_kind is FEAT:
            out += ["## Where it is", f"On the branch `{d.final_branch}` in `{d.output_repo_path}`. Your own branch and files are untouched.",
                    "## Take it over", f"```\ngit merge {d.final_branch}\n```", "Or throw it away:", f"```\ngit branch -D {d.final_branch}\n```"]  # fmt: skip
        else:
            out += ["## Where it is", f"`{d.output_repo_path}`"]
            if d.how_to_run:
                out += ["## Try it", f"```\ncd \"{d.output_repo_path}\"\n{d.how_to_run}\n```"]
        broken = [v for v in d.gauntlet_verdicts if not v.passed]
        if broken:
            out += ["## What broke on the way", "| Part | Broken by | What was wrong |\n| --- | --- | --- |\n" + "\n".join(
                f"| {_cell(self._title(v.node_id))} | {NAMES[v.reviewer] if v.reviewer != v.builder else 'its own tests'} | "
                f"{_cell(plain(v.proven_failures[0].root_cause_summary) if v.proven_failures else v.reviewer_summary or 'It touched files that are not its own')} |"
                for v in broken)]  # fmt: skip
            out.append("The tests that found these stay in the project, so the same mistakes cannot come back unnoticed.")
        for duel in d.duel_outcomes:
            out.append(f"- Duel for **{self._title(duel.node_id)}**: {duel.decided_by or NAMES[duel.winner] + ' won'}. The other versions are in `{duel.archive_dir}`.")
        if d.unreviewed_nodes:
            out += ["## Not attacked by anybody", "No other model was free for: " + ", ".join(map(self._title, d.unreviewed_nodes))
                    + ". Their own tests pass, but look at these yourself."]  # fmt: skip
        if d.directives_honored:
            out += ["## Your rules", "\n".join(f"- {r}" for r in d.directives_honored)]
        if d.commits:
            out += ["## Commits", "\n".join(f"- `{line.partition(' ')[0]}` {line.partition(' ')[2]}" for line in d.commits)]
        return "\n\n".join(out)

    def _summary(self) -> str | None:
        path = self.debrief.pr_summary_path
        try:
            return Path(path).read_text(encoding="utf-8") if path else None
        except OSError as error:
            return f"The summary could not be read: {error}"

    # --- keys -------------------------------------------------------------------------------------

    def keys(self) -> list[tuple[str, str]]:
        out = [("p", "back to the result" if self.showing_summary else "pull request text")] if self.debrief.pr_summary_path else []
        out += [("c", "copy the folder"), ("v", "the finished floor"), ("r", "watch it all again")]
        return [*out, *([("h", "home")] if self.app.can_go_home else []), ("q", "quit")]

    def check_action(self, action: str, parameters: tuple) -> bool:
        if action == "summary":
            return bool(self.debrief.pr_summary_path)
        return self.app.can_go_home if action == "home" else True

    async def action_summary(self) -> None:
        self.showing_summary = not self.showing_summary
        await self.query_one(Markdown).update(self._summary() if self.showing_summary else self.page())
        self.query_one("#reading").scroll_home(animate=False)
        self.show_keys()

    def action_copy(self) -> None:
        self.app.copy_to_clipboard(self.debrief.output_repo_path)
        self.app.notify("The folder's path is copied", markup=False)

    def action_floor(self) -> None:
        self.app.pop_screen()

    def action_reel(self) -> None:
        self.app.play_reel()

    def action_mode(self) -> None:
        self.app.next_mode()

    async def action_home(self) -> None:
        self.app.run_worker(self.app.go_home(), exit_on_error=False)
