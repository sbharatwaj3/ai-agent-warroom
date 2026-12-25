"""Fitting words into columns. Everything here counts terminal cells, not characters."""

from __future__ import annotations

from functools import lru_cache

from rich.cells import cell_len as cells
from rich.cells import set_cell_size

__all__ = ["cells", "fit", "flow", "short_url", "tail", "wrap"]


@lru_cache(maxsize=8192)
def fit(text: str, width: int) -> str:
    """`text` cut at a word boundary with `…`; a single longer word is cut where it must be."""
    if width <= 0:
        return ""
    if cells(text) <= width:
        return text
    room = width - 1
    kept = ""
    for word in text.split(" "):
        longer = f"{kept} {word}" if kept else word
        if cells(longer) > room:
            break
        kept = longer
    return (kept.rstrip(" ,;:.") or set_cell_size(text, room).rstrip()) + "…"


@lru_cache(maxsize=8192)
def wrap(text: str, width: int, lines: int) -> tuple[str, ...]:
    """At most `lines` lines, greedy; the last one carries `…` if anything was dropped."""
    out: list[str] = []
    words = text.split()
    while words and width > 0 and lines > 0:
        if len(out) == lines - 1:
            out.append(fit(" ".join(words), width))
            break
        line = words.pop(0)
        if cells(line) > width:  # a URL or a hostile word: break it, keep the rest
            head = set_cell_size(line, width).rstrip()
            words.insert(0, line[len(head) :])
            line = head
        else:
            while words and cells(line) + 1 + cells(words[0]) <= width:
                line += " " + words.pop(0)
        out.append(line)
    return tuple(out)


@lru_cache(maxsize=2048)
def tail(text: str, width: int, lines: int) -> tuple[str, ...]:
    """The newest words of a growing text, wrapped into at most `lines` lines."""
    words = text.split()
    if len(wrap(text, width, lines + 1)) <= lines:
        return wrap(text, width, lines)
    kept = "…"
    while words:
        longer = "…" + " ".join([words.pop(), kept[1:]]).rstrip()
        if len(wrap(longer, width, lines + 1)) > lines:
            break
        kept = longer
    return wrap(kept, width, lines) if kept != "…" else ("…" + set_cell_size(text[-width + 1 :], width - 1),)


@lru_cache(maxsize=64)
def flow(markdown: str, width: int) -> list[tuple[str, bool]]:
    """Growing Markdown as plain rows, (text, is a heading), with its marks taken off."""
    rows: list[tuple[str, bool]] = []
    for line in markdown.split("\n"):
        bare = line.strip().replace("**", "").replace("`", "")
        heading = bare.startswith("#")
        if bare.startswith(("- ", "* ")):
            bare = "· " + bare[2:]
        found = wrap(bare.lstrip("# "), width, 10_000)
        if found:
            rows += [(row, heading) for row in found]
        elif rows and rows[-1][0]:
            rows.append(("", False))
    return rows


@lru_cache(maxsize=2048)
def short_url(url: str, width: int) -> str:
    """No scheme, no www, no trailing slash. The middle goes first: the last segment names the thing."""
    bare = url.split("://", 1)[-1].removeprefix("www.").rstrip("/")
    if cells(bare) <= width:
        return bare
    host, *path = bare.split("/")
    for short in (f"{host}/…/{path[-1]}", f"…/{path[-1]}") if path else ():
        if cells(short) <= width:
            return short
    return fit(bare, width)
