"""The four palettes, and what every stage is handed to draw from."""

from __future__ import annotations

from dataclasses import dataclass

from crucible.contracts import AgentId, AgentVisualState, ArenaMode

from .state import ArenaState

C, G, P = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
NAMES = {C: "Claude", G: "Gemini", P: "GPT"}
GLYPHS = {C: "◉", G: "◆", P: "▣"}
STATE_WORDS = {
    AgentVisualState.IDLE: "waiting",
    AgentVisualState.THINKING: "thinking",
    AgentVisualState.SEARCHING_WEB: "searching",
    AgentVisualState.DRAFTING: "writing",
    AgentVisualState.ATTACKING: "attacking",
    AgentVisualState.DEFENDING: "defending",
    AgentVisualState.VOTING: "voting",
    AgentVisualState.DONE: "done",
    AgentVisualState.ERROR: "out",
}


@dataclass(frozen=True)
class Theme:
    bg: int
    raised: int
    text: int
    dim: int
    line: int  # rules, empty tracks and other marks that carry no words
    accent: int
    damage: int  # large marks
    damage_text: int  # the same red, legible as small text
    stamp: int  # ground of a verdict stamp; white text sits on it
    agents: dict[AgentId, tuple[int, int]]  # main, light


_NEON = {C: (0xF59E0B, 0xFB923C), G: (0x06B6D4, 0x38BDF8), P: (0x10B981, 0x34D399)}
THEMES = {
    ArenaMode.WARROOM: Theme(
        0x0D1017, 0x161B26, 0xE6E9F0, 0x8A93A6, 0x2A3244, 0xFFD9A0, 0xF0435A, 0xF0435A, 0xB8203A, _NEON
    ),
    ArenaMode.TRIBUNAL: Theme(
        0x000000, 0x14110C, 0xEDE6D6, 0x948C7C, 0x3A3323, 0xC9A227, 0xB3123A, 0xE8486A, 0xB3123A, _NEON
    ),
    ArenaMode.COLOSSEUM: Theme(
        0x140A2E, 0x24124F, 0xF7F2E8, 0xA292CC, 0x3F2A78, 0xFFD400, 0xF0435A, 0xFF5C74, 0xC2184B, _NEON
    ),
    ArenaMode.STUDIO: Theme(
        0xECEAE4, 0xF6F5F1, 0x1E1C1A, 0x6B665F, 0xBDB8AE, 0x1E1C1A, 0xB8321F, 0xB8321F, 0xB8321F,
        {C: (0x8A5200, 0xA86400), G: (0x0A6074, 0x0B7C95), P: (0x0A664A, 0x0B8560)},
    ),
}  # fmt: skip


@dataclass
class View:
    s: ArenaState
    now: float
    elapsed_ms: int = 0
    replay: str = ""  # "4x" or "paused" when watching a recording

    @property
    def clock(self) -> str:
        seconds = self.elapsed_ms // 1000
        return f"{seconds // 60:02}:{seconds % 60:02}"
