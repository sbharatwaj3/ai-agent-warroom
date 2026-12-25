"""Render every key moment of a mock tournament to SVG and PNG, for looking at the design.

    uv run python scripts/capture_views.py [--out captures] [--only warroom] [--sizes 160x44,100x30]

The events come from the real engine with the real prompts and the mock models, so what you see is what
`crucible run --mock` shows. PNGs need Edge or Chrome; without one you still get the SVGs.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

from crucible.contracts import ArenaEvent, ArenaMode, RoundKind
from crucible.desk import Desk
from crucible.engine.tournament import CrucibleEngine
from crucible.prompts import TemplateCompiler
from crucible.providers.registry import build_providers, parse_picks
from crucible.runtime import demo_brief
from crucible.tui import WarRoomApp

# Seconds each event gets, so that an instant mock run is staged at a pace the eye can follow.
PACE = {
    "round_started": 1.0, "web_search": 0.5, "agent_stream_chunk": 0.3, "pitch_submitted": 0.7,
    "attack_beam": 2.4, "concept_killed": 3.0, "concept_mutated": 1.0, "tribunal_ruling": 4.0,
    "vote_cast": 2.0, "champion_crowned": 5.0, "champion_unmasked": 1.0,
}  # fmt: skip
# name -> (event type, which one, seconds after it, keys to press first)
COMMON = {
    "0a_prompt_sent": ("round_started", 0, 1.0, []),
    "0b_prompt_read": ("brief_read", 0, 5.0, []),
    "1_research": ("web_search", 8, 0.3, []),
    "1b_card": ("round_started", 1, 2.0, []),
    "2_beam": ("attack_beam", 4, 0.35, []),
    "3_impact": ("attack_beam", 4, 0.9, []),
    "4_kill": ("concept_killed", 1, 0.9, []),
    "4a_rebuilt": ("concept_mutated", 0, 1.2, []),
    "5_champion": ("champion_crowned", 0, 2.5, []),
    "6_unmask_pour": ("champion_unmasked", 0, 1.2, []),
    "7_unmask_author": ("champion_unmasked", 0, 7.5, []),
    "7b_unmask_critic": ("champion_unmasked", 0, 14.0, []),
    "8_blueprint": ("champion_unmasked", 0, 6.0, ["space", "space"]),
}
MOMENTS = {mode: dict(COMMON) for mode in ArenaMode}
MOMENTS[ArenaMode.TRIBUNAL] |= {
    "4b_charge": ("tribunal_ruling", 1, 0.2, []),
    "4c_stamp": ("tribunal_ruling", 1, 2.0, []),
}
MOMENTS[ArenaMode.WARROOM] |= {
    "home": ("", 0, 2.0, []),
    "guide1": ("", 0, 4.0, ["w"]),
    "guide2": ("", 0, 2.0, ["w", "enter"]),
    "guide3": ("", 0, 2.0, ["w", *["enter"] * 2]),
    "guide4": ("", 0, 2.0, ["w", *["enter"] * 3]),
    "guide5": ("", 0, 2.0, ["w", *["enter"] * 4]),
    "ask1": ("", 0, 2.0, ["a"]),
    "ask2": ("", 0, 2.0, ["a", "x", "enter"]),
    "ask2_choice": ("", 0, 2.0, ["a", "x", "enter", "right", "right", "space", "left"]),
    "ask2_solo": ("", 0, 2.0, ["a", "x", "enter", "space", "right", "right", "space"]),
    "ask3": ("", 0, 2.0, ["a", "x", *["enter"] * 2]),
    "ask4": ("", 0, 2.0, ["a", "x", *["enter"] * 3]),
    "models": ("", 0, 2.0, ["m"]),
    "help": ("attack_beam", 4, 0.9, ["question_mark"]),
    "4d_graveyard": ("concept_killed", 2, 3.0, ["g"]),
    "4e_transcript": ("concept_killed", 2, 3.0, ["t"]),
    "4f_typing": ("attack_beam", 6, 1.0, ["slash", *"!no cloud"]),
}


class Clock:
    t = 0.0

    def __call__(self) -> float:
        return self.t


class Waiting:
    """A session that never sends anything; events are fed in by hand."""

    replay = None

    def __init__(self, mode: ArenaMode) -> None:
        self.mode = mode

    async def run(self, on_event) -> None:
        await asyncio.Event().wait()

    async def inject_directive(self, text: str, hard_steer: bool) -> None: ...


async def record(mode: ArenaMode, models: str) -> list[ArenaEvent]:
    picks = parse_picks(models)
    events: list[ArenaEvent] = []
    with tempfile.TemporaryDirectory() as runs:
        engine = CrucibleEngine(
            demo_brief(mode), build_providers(mock=True, speed=0, picks=picks), TemplateCompiler(),
            runs_dir=Path(runs), mock=True, seed=5, reveal_pause=0, read_brief=True,
        )

        async def sink(event: ArenaEvent) -> None:
            events.append(event)
            if event.event_type == "round_started" and event.round_kind is RoundKind.RED_TEAM:
                await engine.inject_directive("My friend hates video calls", False)

        await engine.run(sink)
    at = 0.0
    for event in events:
        event.timestamp_ms = int(at * 1000)
        at += PACE.get(event.event_type, 0.05)
    return events


async def capture(
    mode: ArenaMode, size: tuple[int, int], name: str, out: Path, events: list[ArenaEvent]
) -> Path:
    kind, nth, after, keys = MOMENTS[mode][name]
    clock = Clock()
    if kind:
        app = WarRoomApp(Waiting(mode), clock=clock)
        moment = [e for e in events if e.event_type == kind][: nth + 1][-1]  # a small table has fewer of them
        shown = events[: events.index(moment) + 1]
    else:
        app, shown = WarRoomApp(desk=Desk(), mode=mode, clock=clock), []
    app.explain = False  # the events come by hand here, so nothing may wait for a scene to end
    async with app.run_test(size=size) as pilot:
        await pilot.pause()
        for event in shown:
            clock.t = event.timestamp_ms / 1000
            await app.event_sink(event)
        await pilot.pause()
        app.explain = "card" in name or "prompt" in name  # elsewhere a card would cover the moment
        start = clock.t
        while clock.t < start + after:  # in frames, so that animations that build on themselves do
            clock.t = min(clock.t + 1 / 15, start + after)
            app.tick()
        await pilot.pause()
        for key in keys:
            await pilot.press("space" if key == " " else key)
            await pilot.pause()
        if not kind:
            await asyncio.sleep(4)  # one CLI takes a moment to list its models
            clock.t += after
            app.tick()
        clock.t += 1 / 15
        app.tick()
        await pilot.pause(0.1)
        path = out / f"{mode.value}_{size[0]}_{name}.svg"
        path.write_text(app.export_screenshot(), encoding="utf-8")
    return path


def _capture(job: tuple) -> Path:
    os.environ["CRUCIBLE_DB"] = str(Path(tempfile.mkdtemp()) / "views.db")  # nobody's real settings
    return asyncio.run(capture(*job))


def _record(mode: ArenaMode, models: str) -> list[ArenaEvent]:
    return asyncio.run(record(mode, models))


def browser() -> str | None:
    known = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    names = ("msedge", "google-chrome", "chromium", "chrome")
    return next((p for p in known if Path(p).exists()), None) or next(filter(None, map(shutil.which, names)), None)


def to_png(svg: Path) -> None:
    box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg.read_text(encoding="utf-8"))
    width, height = (int(float(n)) + 1 for n in box.groups())
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        subprocess.run(
            [browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={width},{height}",
             f"--user-data-dir={profile}", f"--screenshot={svg.with_suffix('.png').resolve()}", svg.resolve().as_uri()],
            timeout=40, capture_output=True, check=False,
        )  # fmt: skip


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--out", type=Path, default=Path("captures"))
    args.add_argument("--only", help="a mode, or part of a moment's name")
    args.add_argument("--sizes", default="160x44,100x30")
    args.add_argument("--models", default="claude,gemini,gpt", help="who sits at the table")
    opts = args.parse_args()
    opts.out.mkdir(parents=True, exist_ok=True)
    jobs = [
        (mode, tuple(map(int, size.split("x"))), name, opts.out)
        for mode, moments in MOMENTS.items() for size in opts.sizes.split(",") for name in moments
        if not opts.only or opts.only in f"{mode.value}_{name}"
    ]  # fmt: skip
    with ProcessPoolExecutor(8) as pool:
        modes = list({job[0] for job in jobs})
        events = dict(zip(modes, pool.map(_record, modes, [opts.models] * len(modes)), strict=True))
        paths = list(pool.map(_capture, [(*job, events[job[0]]) for job in jobs]))
    if browser():
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(to_png, paths))
    else:
        print("No Edge or Chrome found, so SVG only.", file=sys.stderr)
    missing = [p.name for p in paths if browser() and not p.with_suffix(".png").exists()]
    print(f"{len(paths)} views in {opts.out}" + (f"; no PNG for {missing}" if missing else ""))


if __name__ == "__main__":
    main()
