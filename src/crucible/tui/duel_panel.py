"""A duel fills the stage: first three versions of one part grow side by side, then each of them has to survive the
attacks of all three, and the ones that are left race."""

from __future__ import annotations

from math import exp, sin

from crucible.contracts import AgentId, AgentVisualState

from .arena_canvas import BOLD, Canvas, legible, mix
from .build_state import Cell, Duel, Part
from .factory_canvas import CRIMSON, Floor, embers, noise, sparks
from .icons import WIDTH, draw_emblem
from .lettering import BIG, banner_width, draw_banner
from .state import ease
from .text import cells, fit, wrap
from .theme import NAMES, Theme
from .widgets import centre, right

RACE = 2.6  # seconds the slowest one needs
BRAILLE = "⣀⣤⣶⣿"


def draw_duel(c: Canvas, part: Part, f: Floor, t: Theme) -> None:
    c.clear(t.bg)
    duel, now, roomy = part.duel, f.now, c.w >= 130 and c.h >= 36
    m = 4 if roomy else 1
    y = 1 if roomy else 0
    name = "duel"
    if roomy:
        wide = banner_width(name, BIG) or 0
        heat = 0.5 + 0.5 * sin(now * 3)
        draw_banner(c, m, y * 2, name, lambda px, py: mix(t.accent, t.damage, min(1.0, py / 7 + 0.25 * heat * (px % 3 == 0))), BIG)
        c.text(m + wide + 3, y, part.title, t.text, attr=BOLD)
        c.text(m + wide + 3, y + 1, fit(part.blurb, c.w - wide - 2 * m - 6), t.text)
        c.text(m + wide + 3, y + 2, "Same part, same promises, separate copies. Only one version stays.", t.dim)
        right(c, c.w - m, y, f.clock, t.text)
        y += 5
    else:
        x = c.text(m, y, f"Duel: {part.title}", t.accent, attr=BOLD) + 2
        c.text(x, y, fit(part.blurb, c.w - x - 8), t.dim)
        right(c, c.w - m, y, f.clock, t.text)
        y += 2
    n = len(duel.contestants)
    label = 20 if roomy else 12
    each = (c.w - 2 * m - label) // n
    heads = {a: (m + label + i * each, each - 2) for i, a in enumerate(duel.contestants)}
    shown = {k: cell for k, cell in duel.cells.items() if cell.at <= now}
    won = duel.winner if duel.winner and now >= duel.won_at else None
    _contestants(c, y, heads, duel, f, t, roomy, won)
    y += 6 if roomy else 4
    foot = 7 if roomy else 5
    if not duel.cells:
        _growing(c, y, c.h - foot - y, heads, part, duel, f, t)
        c.text(m, y + 1, "Building", t.accent, attr=BOLD)
        for i, line in enumerate(wrap("They cannot see each other.", label - 2, 3)):
            c.text(m, y + 2 + i, line, t.dim)
        return
    _matrix(c, m, y, label, c.h - foot - y, heads, duel, shown, f, t, won)
    _race(c, m, c.h - foot + 1, label, heads, duel, f, t, won)


def _contestants(c: Canvas, y: int, heads: dict, duel: Duel, f: Floor, t: Theme, roomy: bool, won: AgentId | None) -> None:
    for agent, (x, w) in heads.items():
        out = won and won is not agent
        state = AgentVisualState.ERROR if out else AgentVisualState.DRAFTING if not duel.cells or won is agent else AgentVisualState.IDLE
        size = WIDTH[roomy]
        if won is agent:
            lit = 0.16 + 0.08 * sin(f.now * 4)
            c.fill(x - 1, y - (1 if roomy else 0), w + 1, 6 if roomy else 3, mix(t.bg, t.agents[agent][0], lit))
        draw_emblem(c, x, y, agent, state, t, f.now, roomy)
        tx = x + size + 2
        c.text(tx, y, NAMES[agent], t.dim if out else t.agents[agent][0], attr=BOLD)
        model = f.s.agents[agent].model if agent in f.s.agents else ""
        c.text(tx, y + 1, fit(model, w - size - 2), t.dim)
        if won is agent:
            c.text(tx, y + 2, " WINS ", t.bg, t.accent, BOLD)
        elif not duel.cells:
            c.text(tx, y + 2, fit(duel.last.get(agent, "starting"), w - size - 2), t.text)
        else:
            mine = [cell for (_, d), cell in duel.cells.items() if d is agent and cell.at <= f.now]
            if mine:
                c.text(tx, y + 2, f"held {sum(k.passed for k in mine)} of {len(mine)}", t.dim if out else t.text)


def _growing(c: Canvas, y: int, h: int, heads: dict, part: Part, duel: Duel, f: Floor, t: Theme) -> None:
    """Three columns of the same stuff in three colours, rising with every file."""
    now = f.now
    for k, (agent, (x, w)) in enumerate(heads.items()):
        main, light = t.agents[agent]
        edits = duel.edits.get(agent, 0)
        level = min(0.92, 1 - exp(-(edits * 0.55 + max(0.0, now - duel.at) / 60)))
        top, high = y * 2, h * 2
        for i in range(w):
            crest = high * (1 - level) + 1.4 * sin(i * 0.35 + now * 2.4 + k) + 0.8 * sin(i * 0.13 - now * 1.7)
            for j in range(high):
                if j < crest:
                    if i in (0, w - 1):
                        c.px(x + i, top + j, t.line)
                    continue
                depth = (j - crest) / high
                vein = sin(i * 0.22 + j * 0.31 - now * 1.6 + k * 2) * sin(j * 0.17 + now * 0.7)
                c.px(x + i, top + j, light if j - crest < 1.2 else mix(mix(main, light, max(0.0, vein) * 0.7), t.bg, min(0.75, depth * 1.1)))
        embers(c, x + w / 2, top + high * (1 - level), w * 0.4, now, k + 40, light, 8, 12)


def _matrix(c: Canvas, m: int, y: int, label: int, h: int, heads: dict, duel: Duel, shown: dict, f: Floor, t: Theme,
            won: AgentId | None) -> None:  # fmt: skip
    """Rows attack, columns defend."""
    rows = list(duel.contestants)
    each = max(2, h // len(rows))
    for i, attacker in enumerate(rows):
        top = y + i * each
        mid = top + (each - 1) // 2
        c.text(m, mid, fit(NAMES[attacker], label - 2), t.agents[attacker][0], attr=BOLD)
        if each >= 4:
            c.text(m, mid + 1, "attacks", t.dim)
        for defender, (x, w) in heads.items():
            cell = shown.get((attacker, defender))
            _cell(c, x, top, w, each - (1 if each > 2 else 0), cell, attacker, defender, f, t, won, i)


def _cell(c: Canvas, x: int, y: int, w: int, h: int, cell: Cell | None, attacker: AgentId, defender: AgentId, f: Floor, t: Theme,
          won: AgentId | None, row: int) -> None:  # fmt: skip
    now, main = f.now, t.agents[defender][0]
    if cell is None:
        for px in range(w):
            for py in range(h * 2):
                if (px + py + int(now * 6)) % 8 == 0:
                    c.px(x + px, y * 2 + py, t.line)
        return
    age = now - cell.at
    faded = 0.55 if won and won is not defender else 0.0
    good, bad = mix(t.bg, main, 0.34), mix(t.bg, CRIMSON, 0.55)
    ground = mix(good if cell.passed else bad, t.bg, faded)
    flash = max(0.0, 1 - age / 0.5)
    sweep = age / 0.35 * w
    for px in range(w):
        if px > sweep:
            break
        near = max(0.0, 1 - abs(px - sweep) / 6) if age < 0.5 else 0.0
        for py in range(h * 2):
            ink = mix(ground, 0xFFFFFF, near * 0.9)
            if not cell.passed:  # broken plates have a crack through them
                ragged = w * 0.72 + (noise(row, py, 3) - 0.5) * 4 + (py - h) * 1.2
                if abs(px - ragged) < 0.8:
                    ink = t.bg
                elif px > ragged:
                    ink = mix(ink, t.bg, 0.35)
            elif py == 0:
                ink = mix(ink, 0xFFFFFF, 0.18)
            c.px(x + px, y * 2 + py, ink)
    if age < 0.2:
        return
    word = "HELD" if cell.passed else "BROKEN"
    solid = [mix(ground, 0xFFFFFF, flash * 0.5)] * 3
    c.fill(x + 1, y + (h - 1) // 2, cells(word) + 2, 1, solid[0])
    c.text(x + 2, y + (h - 1) // 2, word, legible(0xFFFFFF if t.bg < 0x808080 else t.text, ground, 4.5), attr=BOLD)
    note = f"{cell.run} tests" if cell.passed else f"{cell.failed} of {cell.run} tests fail"
    space = w - cells(word) - 5
    if cells(note) <= space:
        left = x + 4 + cells(word)
        c.fill(left, y + (h - 1) // 2, cells(note) + 1, 1, ground)
        c.text(left, y + (h - 1) // 2, note, legible(t.dim, ground, 4.5))
    if not cell.passed and h >= 3 and cell.excerpt:
        line = fit(cell.excerpt, int(w * 0.94) - 3)
        c.fill(x + 1, y + (h - 1) // 2 + 1, cells(line) + 2, 1, ground)
        c.text(x + 2, y + (h - 1) // 2 + 1, line, legible(t.text, ground, 4.5))
    if not cell.passed:
        sparks(c, x + w * 0.72, y * 2 + h, age - 0.15, row * 7 + 1, 0xFFD9A0, 16, 8)


def _race(c: Canvas, m: int, y: int, label: int, heads: dict, duel: Duel, f: Floor, t: Theme, won: AgentId | None) -> None:
    """How fast each version answers: the shorter its run takes, the sooner it is through."""
    now = f.now
    if not duel.latency:
        c.text(m, y, "Next, a race: how fast does each version answer?", t.dim)
        return
    start = duel.won_at - RACE - 0.2
    slowest = max(duel.latency.values()) or 1
    lane0, lane1 = m + label, c.w - m - 14
    settled = ease((now - duel.won_at) / 0.9)  # at the end the lanes become a chart: as long as each run took
    c.text(m, y - 1, "How long one run takes: shorter is better" if settled else "Now a race", t.dim)
    for i, agent in enumerate(duel.contestants):
        took = duel.latency.get(agent)
        if took is None:
            continue
        need = max(0.35, RACE * took / slowest)
        k = min(1.0, max(0.0, (now - start) / need))
        span = (lane1 - lane0) * (1 - settled * (1 - took / slowest))
        head = lane0 + max(1, int(span * ease(k)))
        main, light = t.agents[agent]
        lost = won and won is not agent
        c.text(m, y + i, NAMES[agent], t.dim if lost else main, attr=BOLD)
        for x in range(lane0, lane1):
            if x < head:
                near = max(0.0, 1 - (head - x) / 14)
                glyph = BRAILLE[min(3, int(near * 3.2) + (0 if k < 1 else 1))]
                c.text(x, y + i, glyph, mix(mix(main, t.bg, 0.45 if not lost else 0.7), light, near))
            else:
                c.text(x, y + i, "⠄", t.line)
        if k >= 1:
            right(c, c.w - m, y + i, f"{took:.0f} ms" if took < 10_000 else f"{took / 1000:.0f} s", t.dim if lost else t.text, attr=0 if lost else BOLD)
    if won and duel.decided_by:
        centre(c, 0, c.w, y + len(duel.contestants) + (1 if c.h >= 36 else 0), fit(f"{NAMES[won]} wins. {duel.decided_by}.", c.w - 2 * m), t.text)


