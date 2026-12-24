"""The four stages behind one small interface: `draw(canvas, view)` and `moving(view)`."""

from __future__ import annotations

from types import ModuleType

from crucible.contracts import ArenaMode

from . import stage_colosseum, stage_studio, stage_tribunal, stage_warroom

STAGES: dict[ArenaMode, ModuleType] = {
    ArenaMode.WARROOM: stage_warroom,
    ArenaMode.TRIBUNAL: stage_tribunal,
    ArenaMode.COLOSSEUM: stage_colosseum,
    ArenaMode.STUDIO: stage_studio,
}
MODE_NAMES = {
    ArenaMode.WARROOM: "War room",
    ArenaMode.TRIBUNAL: "Tribunal",
    ArenaMode.COLOSSEUM: "Colosseum",
    ArenaMode.STUDIO: "Studio",
}
