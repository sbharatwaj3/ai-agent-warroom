"""Two pixel alphabets for the few words that deserve to be large.

BIG is 5x7 pixels (4 rows of cells), SMALL is 3x5 (3 rows). Text with a character we do not have reports
no width, and the caller sets it as ordinary bold text instead.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

from .arena_canvas import Canvas

_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
_BIG = """
.###. ####. .#### ####. ##### ##### .###. #...# ### ..### #...# #.... #...# #...# .###. ####. .###. ####. .#### ##### #...# #...# #...# #...# #...# ##### .###. ..#.. .###. ####. #..#. ##### .###. ##### .###. .###.
#...# #...# #.... #...# #.... #.... #...# #...# .#. ...#. #..#. #.... ##.## ##..# #...# #...# #...# #...# #.... ..#.. #...# #...# #...# #...# #...# ....# #...# .##.. #...# ....# #..#. #.... #.... ....# #...# #...#
#...# #...# #.... #...# #.... #.... #.... #...# .#. ...#. #.#.. #.... #.#.# #.#.# #...# #...# #...# #...# #.... ..#.. #...# #...# #...# .#.#. .#.#. ...#. #..## ..#.. ....# ....# #..#. ####. #.... ...#. #...# #...#
##### ####. #.... #...# ####. ####. #.### ##### .#. ...#. ##... #.... #.#.# #..## #...# ####. #...# ####. .###. ..#.. #...# #...# #.#.# ..#.. ..#.. ..#.. #.#.# ..#.. ..##. .###. ##### ....# ####. ..#.. .###. .####
#...# #...# #.... #...# #.... #.... #...# #...# .#. ...#. #.#.. #.... #...# #...# #...# #.... #.#.# #.#.. ....# ..#.. #...# #...# #.#.# .#.#. ..#.. .#... ##..# ..#.. .#... ....# ...#. ....# #...# .#... #...# ....#
#...# #...# #.... #...# #.... #.... #...# #...# .#. #..#. #..#. #.... #...# #...# #...# #.... #..#. #..#. ....# ..#.. #...# .#.#. ##.## #...# ..#.. #.... #...# ..#.. #.... ....# ...#. #...# #...# .#... #...# ....#
#...# ####. .#### ####. ##### #.... .###. #...# ### .##.. #...# ##### #...# #...# .###. #.... .##.# #...# ####. ..#.. .###. ..#.. #...# #...# ..#.. ##### .###. .###. ##### ####. ...#. .###. .###. .#... .###. .###.
"""
_SMALL = """
### ##. ### ##. ### ### ### #.# ### ### #.# #.. #...# #..# ### ### ### ##. ### ### #.# #.# #...# #.# #.# ### ### ##. ### ### #.# ### ### ### ### ###
#.# #.# #.. #.# #.. #.. #.. #.# .#. ..# #.# #.. ##.## ##.# #.# #.# #.# #.# #.. .#. #.# #.# #...# #.# #.# ..# #.# .#. ..# ..# #.# #.. #.. ..# #.# #.#
### ##. #.. #.# ##. ##. #.# ### .#. ..# ##. #.. #.#.# #.## #.# ### #.# ##. ### .#. #.# #.# #.#.# .#. ### .#. #.# .#. ### .## ### ### ### .#. ### ###
#.# #.# #.. #.# #.. #.. #.# #.# .#. #.# #.# #.. #...# #..# #.# #.. ### #.# ..# .#. #.# #.# ##.## #.# .#. #.. #.# .#. #.. ..# ..# ..# #.# #.. #.# ..#
#.# ##. ### ##. ### #.. ### #.# ### ### #.# ### #...# #..# ### #.. ..# #.# ### .#. ### .#. #...# #.# .#. ### ### ### ### ### ..# ### ### #.. ### ###
"""


@dataclass(frozen=True, eq=False)
class Font:
    height: int  # pixels
    space: int
    glyphs: dict[str, tuple[str, ...]]

    @property
    def rows(self) -> int:
        return (self.height + 1) // 2


def _font(art: str, height: int, space: int, extra: dict[str, str]) -> Font:
    columns = zip(*(line.split() for line in art.strip().splitlines()), strict=True)
    glyphs = dict(zip(_CHARS, columns, strict=True))
    glyphs |= {char: tuple(rows.split()) for char, rows in extra.items()}
    return Font(height, space, glyphs)


BIG = _font(
    _BIG, 7, 3,
    {".": ". . . . . # #", "!": "# # # # # . #", "?": ".###. #...# ....# ..##. ..#.. ..... ..#..",
     "-": "... ... ... ### ... ... ...", "'": "# # . . . . .", ",": ".. .. .. .. .# .# #.",
     "&": ".##.. #..#. #.#.. .#... #.#.# #..#. .##.#", ":": ". # # . # # .", "/": "..# ..# .#. .#. .#. #.. #.."},
)  # fmt: skip
SMALL = _font(
    _SMALL, 5, 2,
    {".": ". . . . #", "!": "# # # . #", "?": "### ..# .## ... .#.", "-": "... ... ### ... ...", "'": "# # . . .",
     ",": ".. .. .. .# #.", "&": ".#. #.# .#. #.# .##", ":": ". # . # .", "/": "..# ..# .#. #.. #.."},
)  # fmt: skip


def _normal(text: str) -> str:
    return text.upper().replace("’", "'").replace("–", "-").replace("—", "-")


@lru_cache(maxsize=512)
def banner_width(text: str, font: Font, scale: int = 1) -> int | None:
    """Cells the text needs, or None if the font lacks one of its characters."""
    text = _normal(text)
    if not text or any(c != " " and c not in font.glyphs for c in text):
        return None
    return scale * (sum(font.space if c == " " else len(font.glyphs[c][0]) for c in text) + len(text) - 1)


def draw_banner(
    c: Canvas, x: int, y: int, text: str, color: int | Callable[[int, int], int | None], font: Font, scale: int = 1
) -> None:
    """Draw at cell column x and PIXEL row y. `color` may be a function of (column, pixel row) in the banner."""
    pick = color if callable(color) else lambda _x, _y: color
    left = 0
    for char in _normal(text):
        if char == " ":
            left += (font.space + 1) * scale
            continue
        glyph = font.glyphs[char]
        for row, bits in enumerate(glyph):
            for col, bit in enumerate(bits):
                if bit == "#":
                    for k in range(scale * scale):
                        px, py = left + col * scale + k % scale, row * scale + k // scale
                        if (shade := pick(px, py)) is not None:
                            c.px(x + px, y + py, shade)
        left += (len(glyph[0]) + 1) * scale


def _halves(name: str) -> tuple[str, ...]:
    words = name.split()
    cuts = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    return min(cuts, key=lambda pair: max(map(len, pair)), default=())


def name_plate(
    name: str, w: int, room: int, sizes: tuple[tuple[Font, int], ...] = ((BIG, 1), (SMALL, 1))
) -> tuple[Font, int, tuple[str, ...]] | None:
    """The first (font, scale) in which the whole name fits `w` cells and `room` rows, on one or two lines."""
    for font, scale in sizes:
        for lines in ((name,), _halves(name)):
            widths = [banner_width(line, font, scale) for line in lines]
            high = len(lines) * (font.height * scale + 2) // 2
            if lines and all(n and n <= w for n in widths) and high <= room:
                return font, scale, lines
    return None
