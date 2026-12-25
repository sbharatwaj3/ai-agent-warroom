"""A grid of cells with a half-block pixel layer, and the widget that shows it.

Drawing code repaints the whole grid from scratch every frame; `flush` then compares it with the last one
and reports only the cells that differ, so a still picture costs the terminal nothing.
Colours are plain ints (0xRRGGBB).
"""

from __future__ import annotations

from functools import lru_cache

from rich.cells import get_character_cell_size
from rich.segment import Segment
from rich.style import Style
from textual.geometry import Region
from textual.strip import Strip
from textual.widget import Widget

from .theme import THEMES, Theme

BOLD, ITALIC, UNDER, STRIKE = 1, 2, 4, 8


def mix(a: int, b: int, k: float) -> int:
    """`a` moved towards `b` by k (0..1)."""
    if k <= 0:
        return a
    if k >= 1:
        return b
    r, g, bl = a >> 16, a >> 8 & 255, a & 255
    return (
        int(r + ((b >> 16) - r) * k) << 16 | int(g + ((b >> 8 & 255) - g) * k) << 8 | int(bl + ((b & 255) - bl) * k)
    )


def _luminance(color: int) -> float:
    parts = [(color >> s & 255) / 255 for s in (16, 8, 0)]
    r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: int, b: int) -> float:
    """WCAG contrast ratio."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@lru_cache(maxsize=65536)
def legible(fg: int, bg: int, floor: float = 3.0) -> int:
    """`fg`, moved towards white or black only as far as it takes to be read on `bg`."""
    pole = 0xFFFFFF if _luminance(bg) < 0.18 else 0x000000
    k = 0.0
    while contrast(color := mix(fg, pole, k), bg) < floor and k < 1:
        k += 0.05
    return color


def faded(fg: int, bg: int, k: float) -> int:
    """Text sinking into its ground by k (0..1), but never below what can be read."""
    return legible(mix(fg, bg, k), bg, 3.1)


@lru_cache(maxsize=65536)
def _style(fg: int, bg: int, attr: int) -> Style:
    return Style(
        color=f"#{fg:06x}",
        bgcolor=f"#{bg:06x}",
        bold=bool(attr & BOLD),
        italic=bool(attr & ITALIC),
        underline=bool(attr & UNDER),
        strike=bool(attr & STRIKE),
    )


class Canvas:
    def __init__(self, width: int, height: int):
        self.w, self.h = width, height
        n = width * height
        self.ch: list[str] = [" "] * n
        self.fg, self.bg, self.at = [0] * n, [0] * n, [0] * n
        self._shown: list[tuple | None] = [None] * height
        self.strips = [Strip.blank(width) for _ in range(height)]
        self._wide = False  # a two-cell character was written since the last clear

    def clear(self, bg: int) -> None:
        n, self._wide = self.w * self.h, False
        self.ch, self.fg, self.bg, self.at = [" "] * n, [bg] * n, [bg] * n, [0] * n

    def fill(self, x: int, y: int, w: int, h: int, bg: int) -> None:
        """A blank rectangle of colour; whatever was there is gone."""
        x0, x1 = max(0, x), min(self.w, x + w)
        if x1 <= x0:
            return
        n = x1 - x0
        for row in range(max(0, y), min(self.h, y + h)):
            i = row * self.w + x0
            self.ch[i : i + n], self.fg[i : i + n] = [" "] * n, [bg] * n
            self.bg[i : i + n], self.at[i : i + n] = [bg] * n, [0] * n

    def text(self, x: int, y: int, s: str, fg: int, bg: int | None = None, attr: int = 0) -> int:
        """Write one line, clipped to the canvas, and return the column after it."""
        if not 0 <= y < self.h:
            return x
        if s.isascii():
            end = x + len(s)
            if x < 0:
                s, x = s[-x:], 0
            s = s[: max(0, self.w - x)]
            n, i = len(s), y * self.w + x
            if n:
                self.ch[i : i + n], self.fg[i : i + n], self.at[i : i + n] = s, [fg] * n, [attr] * n
                if bg is not None:
                    self.bg[i : i + n] = [bg] * n
            return end
        for char in s:
            size = get_character_cell_size(char)
            self._wide |= size == 2
            if not size and 0 < x <= self.w and self.ch[y * self.w + x - 1] != " ":  # a mark sits on its letter
                i = y * self.w + x - 1
                self.ch[i if self.ch[i] else i - 1] += char
            if size and x >= 0 and x + size <= self.w:
                i = y * self.w + x
                for j, part in enumerate((char, "")[:size]):  # "" marks the right half of a wide character
                    self.ch[i + j], self.fg[i + j], self.at[i + j] = part, fg, attr
                    if bg is not None:
                        self.bg[i + j] = bg
            x += size
        return x

    def px(self, x: int, y: int, color: int, alpha: float = 1.0) -> None:
        """One half-block pixel; y counts pixels, two per row. The other half keeps its colour."""
        if not (0 <= x < self.w and 0 <= y < self.h * 2):
            return
        i = (y >> 1) * self.w + x
        if self.ch[i] != "▀":
            self.ch[i], self.fg[i], self.at[i] = "▀", self.bg[i], 0
        half = self.bg if y & 1 else self.fg
        half[i] = color if alpha >= 1 else mix(half[i], color, alpha)

    def paste(self, other: Canvas, row: int, a: int, b: int, x: int, y: int) -> None:
        """Copy cells a..b of a row of another canvas to (x, y). Both ends must fit."""
        i, j, n = y * self.w + x, row * other.w + a, b - a
        self.ch[i : i + n], self.fg[i : i + n] = other.ch[j : j + n], other.fg[j : j + n]
        self.bg[i : i + n], self.at[i : i + n] = other.bg[j : j + n], other.at[j : j + n]
        self._wide |= other._wide

    def spark(self, x: int, y: int, color: int, alpha: float = 1.0) -> None:
        """A pixel that never lands on words."""
        if 0 <= x < self.w and 0 <= y < self.h * 2 and self.ch[(y >> 1) * self.w + x] in " ▀":
            self.px(x, y, color, alpha)

    def line(self, y: int) -> str:
        """What a row reads like, for tests; a pixel cell of one colour counts as a space."""
        cells = range(y * self.w, (y + 1) * self.w)
        return "".join(" " if self.ch[k] == "▀" and self.fg[k] == self.bg[k] else self.ch[k] for k in cells)

    def flush(self) -> list[tuple[int, int, int]]:
        """Rebuild the strips of changed rows; returns (row, first column, end column) for each."""
        dirty = []
        for y in range(self.h):
            a, b = y * self.w, (y + 1) * self.w
            row = (self.ch[a:b], self.fg[a:b], self.bg[a:b], self.at[a:b])
            old = self._shown[y]
            if row == old:
                continue
            x0, x1 = 0, self.w
            if old:
                pairs = [(new, was) for new, was in zip(row, old, strict=True) if new != was]
                while all(new[x0] == was[x0] for new, was in pairs):
                    x0 += 1
                while all(new[x1 - 1] == was[x1 - 1] for new, was in pairs):
                    x1 -= 1
            dirty.append((y, x0, x1))
            self._shown[y] = row
            self.strips[y] = self._strip(*row)
        return dirty

    def _strip(self, ch: list[str], fg: list[int], bg: list[int], at: list[int]) -> Strip:
        if self._wide:
            ch = self._mend(ch)
        segments, start = [], 0
        for x in range(1, self.w + 1):
            if x == self.w or fg[x] != fg[start] or bg[x] != bg[start] or at[x] != at[start]:
                segments.append(Segment("".join(ch[start:x]), _style(fg[start], bg[start], at[start])))
                start = x
        return Strip(segments, self.w)

    @staticmethod
    def _mend(ch: list[str]) -> list[str]:
        """Blank the surviving half of any wide character that was half overwritten."""
        ch = list(ch)
        for x, char in enumerate(ch):
            right = ch[x + 1] if x + 1 < len(ch) else " "
            if char == "" and (x == 0 or get_character_cell_size((ch[x - 1] or " ")[0]) != 2):
                ch[x] = " "
            elif char and not char.isascii() and right != "" and get_character_cell_size(char[0]) == 2:
                ch[x] = " "
        return ch


class CanvasView(Widget):
    """Shows a canvas. Subclasses implement `paint`; `redraw` repaints and refreshes what changed."""

    ALLOW_SELECT = False
    SMALLEST = (1, 1)  # below this there is no drawing it, only saying so
    DEFAULT_CSS = "CanvasView { width: 1fr; height: 1fr; }"

    def __init__(self, **kw):
        super().__init__(**kw)
        self.canvas = Canvas(1, 1)
        self.repainted = 0  # rows sent to the terminal by the last redraw

    def paint(self, canvas: Canvas) -> None:
        raise NotImplementedError

    def redraw(self) -> None:
        width, height = self.size
        if not width or not height:
            return
        if (width, height) != (self.canvas.w, self.canvas.h):
            self.canvas = Canvas(width, height)
        theme = THEMES[self.app.mode]
        try:
            if width < self.SMALLEST[0] or height < self.SMALLEST[1]:
                self._say(theme, "This needs a window of 100 by 30")
            else:
                self.paint(self.canvas)
        except Exception as error:  # a drawing bug must not end a ten-minute run
            self.log.error(f"cannot draw {self!r}: {error!r}")
            self._say(theme, "This moment could not be drawn. The run goes on; m shows it another way.")
        dirty = self.canvas.flush()
        self.repainted = len(dirty)
        if dirty:
            self.refresh(*(Region(x0, y, x1 - x0, 1) for y, x0, x1 in dirty))

    def _say(self, theme: Theme, words: str) -> None:
        self.canvas.clear(theme.bg)
        self.canvas.text(max(0, (self.canvas.w - len(words)) // 2), self.canvas.h // 2, words, theme.text)

    def on_resize(self) -> None:
        self.redraw()

    def render_line(self, y: int) -> Strip:
        return self.canvas.strips[y] if y < self.canvas.h else Strip.blank(self.size.width)
