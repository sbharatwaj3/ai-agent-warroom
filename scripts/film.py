# ruff: noqa: ASYNC240  (a script of its own: nothing else runs beside it)
"""Film the app for the README: the hero animation, the build, and crisp stills. The events come from the real engine and
real git with the mock models, as in `warroom demo`; nothing is drawn by hand.

    uv run --with pillow python scripts/film.py [--out docs/images] [--only hero,stills]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import tempfile
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import capture_views as views
from PIL import Image, ImageDraw, ImageFont

from crucible.contracts import ArenaEvent, ArenaMode
from crucible.tui import WarRoomApp

FPS = 10
SIZE = (134, 42)  # about the smallest window with the big layout, so that the words stay readable in a README
W, T, C, S = ArenaMode.WARROOM, ArenaMode.TRIBUNAL, ArenaMode.COLOSSEUM, ArenaMode.STUDIO
# film -> scenes: (room, story, event type, which one, seconds after it, how long, how fast, keys first)
FILMS = {
    "hero": [
        (W, "debate", "round_started", 0, 1.6, 3.8, 1.5, []),
        (W, "debate", "web_search", 7, 0.0, 2.6, 1.0, []),
        (W, "debate", "attack_beam", 2, 0.0, 5.0, 1.15, []),
        (W, "debate", "concept_killed", 1, 0.0, 2.6, 1.0, []),
        (W, "debate", "round_started", 4, 0.0, 2.8, 1.0, []),
        (W, "debate", "champion_unmasked", 0, 4.6, 3.0, 1.0, []),
        (W, "debate", "champion_unmasked", 0, 6.0, 2.6, 1.0, ["space", "space"]),
        (W, "build", "node_tool_activity", 12, 0.0, 4.0, 1.2, []),
        (W, "build", "node_merged", 3, 0.0, 3.0, 1.2, []),
    ],
    "siege": [(C, "build", "strike", 1, -0.6, 6.0, 1.0, [])],
}
STILLS = {
    "warroom": (W, "attack_beam", 4, 0.9), "tribunal": (T, "tribunal_ruling", 1, 3.2),
    "colosseum": (C, "attack_beam", 4, 0.9), "studio": (S, "attack_beam", 4, 0.9),
    "foundry": (W, "node_tool_activity", 14, 0.3), "cathedral": (T, "node_merged", 3, 1.4),
    "drawing-board": (S, "broken", 0, 2.4),
    "gate": (W, "launch_gate_ready", 0, 4.0), "duel": (W, "duel_cell_result", 6, 0.5),
    "prompt": (W, "brief_read", 0, 6.0), "result": (W, "champion_unmasked", 0, 6.0),
}  # fmt: skip
FILM, STILL = 8, 10  # pixels across one cell, which is twice as high
FONTS = (
    Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Windows/Fonts/UbuntuSansMono[wght].ttf",
    Path("C:/Windows/Fonts/consola.ttf"), Path("/System/Library/Fonts/Menlo.ttc"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
)  # fmt: skip
SYMBOLS = (Path("C:/Windows/Fonts/seguisym.ttf"), *FONTS[2:])
QUADRANTS = " ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"


# --- a terminal window as a picture -------------------------------------------------------------------


@lru_cache
def font(bold: bool, size: int, symbols: bool = False) -> ImageFont.FreeTypeFont:
    path = next(p for p in (SYMBOLS if symbols else FONTS) if p.exists())
    face = ImageFont.truetype(str(path), round(size * (0.84 if symbols else 0.89)))
    if "[wght]" in path.name:
        face.set_variation_by_axes([700 if bold else 400])
    return face


@lru_cache(maxsize=4096)
def glyph(char: str, bold: bool, CW: int) -> Image.Image:  # noqa: N803
    """One character as a mask of exactly one cell."""
    CH = CW * 2  # noqa: N806
    cell = Image.new("L", (CW, CH))
    draw = ImageDraw.Draw(cell)
    if char in QUADRANTS:
        bits, mx, my = QUADRANTS.index(char), CW // 2, CH // 2
        for bit, box in enumerate(((0, 0, mx, my), (mx, 0, CW, my), (0, my, mx, CH), (mx, my, CW, CH))):
            if bits >> bit & 1:
                draw.rectangle((box[0], box[1], box[2] - 1, box[3] - 1), fill=255)
    elif char in "━─":
        thick = 2 if char == "━" else 1
        draw.rectangle((0, CH // 2 - 1, CW, CH // 2 - 2 + thick), fill=255)
    elif char in "┃│▎▏▍":
        draw.rectangle((CW // 2 - 1, 0, CW // 2 + (char == "┃") - 1, CH), fill=255)
    elif 0x2800 <= ord(char) <= 0x28FF:  # braille, the studio's ink
        for bit, (dx, dy) in enumerate(((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3))):
            if ord(char) >> bit & 1:
                x, y = 1 + dx * CW // 2, 1 + dy * CH // 4
                draw.rectangle((x, y, x + 1, y + 1), fill=255)
    else:
        face = font(bold, CH)
        if face.getmask(char).getbbox() == face.getmask("\U0010fffd").getbbox() and char not in "□▯":
            face = font(bold, CH, symbols=True)
        draw.text((CW / 2, CH * 0.76), char, fill=255, font=face, anchor="ms")
    return cell


def picture(app: WarRoomApp, CW: int) -> Image.Image:  # noqa: N803
    CH, (w, h) = CW * 2, app.size  # noqa: N806
    ground = _rgb(app.screen.styles.background.rgb)
    img = Image.new("RGB", (w * CW, h * CH), ground)
    draw = ImageDraw.Draw(img)
    for row, strip in enumerate(app.screen._compositor.render_strips()[:h]):
        x = 0
        for text, style, _ in strip:
            fg, bg = _rgb(style.color, (230, 232, 238)), _rgb(style.bgcolor, ground)
            if style.reverse:
                fg, bg = bg, fg
            if style.dim:
                fg = tuple((a + b) // 2 for a, b in zip(fg, bg, strict=True))
            draw.rectangle((x * CW, row * CH, (x + len(text)) * CW - 1, (row + 1) * CH - 1), fill=bg)
            for char in text:
                if char != " ":
                    img.paste(fg, (x * CW, row * CH), glyph(char, bool(style.bold), CW))
                if style.strike:
                    draw.line((x * CW, row * CH + CH // 2, (x + 1) * CW, row * CH + CH // 2), fill=fg)
                if style.underline:
                    draw.line((x * CW, (row + 1) * CH - 2, (x + 1) * CW, (row + 1) * CH - 2), fill=fg)
                x += 1
    return _window(img, ground)


def _rgb(color, otherwise=(0, 0, 0)):
    if color is None:
        return otherwise
    return tuple(color.get_truecolor()) if hasattr(color, "get_truecolor") else tuple(color)


def _window(img: Image.Image, ground) -> Image.Image:
    """A thin window around it, with room to breathe."""
    pad, bar = 14, 34
    w, h = img.width + 2 * pad, img.height + pad + bar
    big = Image.new("RGBA", (w, h))
    mask = Image.new("L", (w * 2, h * 2))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), 22, fill=255)
    body = Image.new("RGB", (w, h), ground)
    draw = ImageDraw.Draw(body)
    line = tuple(min(255, c + 34) if sum(ground) < 384 else c - 40 for c in ground)
    for i in range(3):
        draw.ellipse((pad + 2 + i * 18, 12, pad + 12 + i * 18, 22), fill=line)
    body.paste(img, (pad, bar))
    draw.rounded_rectangle((0, 0, w - 1, h - 1), 11, outline=line)
    big.paste(body, (0, 0), mask.resize((w, h), Image.LANCZOS))
    return big


# --- filming -----------------------------------------------------------------------------------------


def _find(events, kind: str, nth: int):
    if kind == "strike":
        after = max((e.seq for e in events if e.event_type == "duel_winner"), default=0)
        fitting = [e for e in events if e.event_type == "gauntlet_attack" and e.seq > after]
    elif kind == "broken":
        fitting = [e for e in events if e.event_type == "gauntlet_verdict" and not e.payload["passed"]]
    else:
        fitting = [e for e in events if e.event_type == kind]
    return fitting[: nth + 1][-1].timestamp_ms / 1000


async def film(events, mode, kind, nth, after, seconds, speed, keys, size, explain) -> list[Image.Image]:
    """The room from `after` seconds past an event on. With seconds=0 one still."""
    clock = views.Clock()
    app = WarRoomApp(views.Waiting(mode), clock=clock)
    app.explain = False
    moment = _find(events, kind, nth)
    start = moment + after
    frames, waiting = [], [e for e in events if seconds or e.timestamp_ms <= moment * 1000]  # a still shows one moment
    async with app.run_test(size=size) as pilot:
        await pilot.pause()

        async def go_to(moment: float) -> None:
            while waiting and waiting[0].timestamp_ms / 1000 <= moment:
                event = waiting.pop(0)
                clock.t = event.timestamp_ms / 1000
                await app.event_sink(event)
            clock.t = moment
            app.tick()
            await pilot.pause()

        await go_to(max(0.0, start - 3))
        for i in range(1, 31):  # what builds on itself needs a run-up
            await go_to(max(0.0, start - 3) + (start - max(0.0, start - 3)) * i / 30)
        app.explain = explain
        for key in keys:
            await pilot.press(key)
            await pilot.pause()
        await go_to(start)
        await pilot.pause(0.05)
        app.tick()
        await pilot.pause()
        frames.append(picture(app, FILM if seconds else STILL))
        for i in range(1, int(seconds * FPS)):
            await go_to(start + i / FPS * speed)
            frames.append(picture(app, FILM if seconds else STILL))
    return frames


def _record(what: tuple[ArenaMode, str], keep: Path | None):
    tape = keep / f"{what[0].value}-{what[1]}.jsonl" if keep else None
    if tape and tape.exists():
        return [ArenaEvent.model_validate_json(line) for line in tape.read_text("utf-8").splitlines()]
    events = views._record(what, "claude,gemini,gpt")
    if tape:
        keep.mkdir(parents=True, exist_ok=True)
        tape.write_text("\n".join(e.model_dump_json() for e in events), "utf-8")
    return events


def _shoot(job) -> tuple[str, int, list[Image.Image]]:
    os.environ["CRUCIBLE_DB"] = str(Path(tempfile.mkdtemp()) / "film.db")
    name, n, args = job
    return name, n, asyncio.run(film(*args))


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--out", type=Path, default=Path("docs/images"))
    args.add_argument("--keep", type=Path, help="a folder for the recordings, so that the next time is quick")
    args.add_argument("--only", help="names with commas; `stills` for all of them")
    opts = args.parse_args()
    opts.out.mkdir(parents=True, exist_ok=True)
    chosen = set(opts.only.split(",")) if opts.only else {*FILMS, *STILLS}
    chosen |= set(STILLS) if "stills" in chosen else set()
    jobs, needed = [], set()
    for name in chosen & set(FILMS):
        for n, (mode, story, *how) in enumerate(FILMS[name]):
            jobs.append((name, n, mode, story, (*how, SIZE, n == 0 and name == "hero")))
    for name in chosen & set(STILLS):
        mode, kind, nth, after = STILLS[name]
        story = "debate" if kind in views.PACE and list(views.PACE).index(kind) < 11 or kind == "brief_read" else "build"
        keys = {"result": ["space", "space"], "foundry": ["v"], "drawing-board": ["v"]}.get(name, [])
        jobs.append((name, 0, mode, story, (kind, nth, after, 0, 1.0, keys, (150, 42), name == "prompt")))
    needed = sorted({(mode if story == "debate" else W, story) for _, _, mode, story, _ in jobs})
    with ProcessPoolExecutor(8) as pool:
        events = dict(zip(needed, pool.map(_record, needed, [opts.keep] * len(needed)), strict=True))
        todo = [(name, n, (events[mode if story == "debate" else W, story], mode, *rest)) for name, n, mode, story, rest in jobs]
        shot = list(pool.map(_shoot, todo))
    for name in sorted(chosen & set(STILLS)):
        frame = next(frames[0] for who, _, frames in shot if who == name)
        frame.quantize(256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(opts.out / f"{name}.png", optimize=True)
    for name in chosen & set(FILMS):
        frames = [f for who, _, scene in sorted(shot, key=lambda s: s[:2]) if who == name for f in scene]
        save(frames, opts.out / name)
    for path in sorted(opts.out.iterdir()):
        print(f"{path.name:<22}{path.stat().st_size / 1e6:6.2f} MB")


def save(frames: list[Image.Image], path: Path) -> None:
    flat = [Image.alpha_composite(Image.new("RGBA", f.size, (13, 17, 23, 255)), f).convert("RGB") for f in frames]
    # One palette for the whole film, made from a sample of it, so that colours do not flicker.
    sample = Image.new("RGB", (flat[0].width, flat[0].height // 2 * 12))
    for i in range(12):
        half = flat[i * (len(flat) - 1) // 11]
        sample.paste(half.resize((half.width, half.height // 2), Image.NEAREST), (0, i * (half.height // 2)))
    palette = sample.quantize(255, method=Image.Quantize.MEDIANCUT)
    small = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in flat]
    small[0].save(path.with_suffix(".gif"), save_all=True, append_images=small[1:], duration=1000 // FPS, loop=0, optimize=False)


if __name__ == "__main__":
    main()
