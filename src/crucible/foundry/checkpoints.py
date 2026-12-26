"""What `resume` needs, in the same database as the runs and their events."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from crucible.contracts import (
    ArenaMode,
    DuelOutcome,
    ExecutionPlan,
    GauntletVerdict,
    PipelineEntryKind,
    ProviderQuotaState,
    RepoProfile,
    UserDirective,
    WorktreeTask,
)
from crucible.engine.store import Store

log = logging.getLogger(__name__)
Phase = Literal["planning", "gate", "building", "done"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS foundry_runs (
    run_id TEXT PRIMARY KEY, phase TEXT NOT NULL, data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS foundry_tasks (
    run_id TEXT NOT NULL, position INTEGER NOT NULL, node_id TEXT NOT NULL, status TEXT NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY (run_id, position)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS foundry_verdicts (
    run_id TEXT NOT NULL, position INTEGER NOT NULL, node_id TEXT NOT NULL, passed INTEGER NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY (run_id, position)
) WITHOUT ROWID;
"""


@dataclass(frozen=True)
class BuildRequest:
    """What the user asked for."""

    entry_kind: PipelineEntryKind
    title: str
    spec: str  # the blueprint, the text of the spec file, or the feature in the user's words
    repo: Path  # where the new repository goes, or any folder of an existing one
    new: bool = True
    mode: ArenaMode = ArenaMode.WARROOM
    branch: str | None = None  # for `feat`; None picks crucible/<title>
    duels: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    effort: str = "high"
    timeout_seconds: int = 1200  # per turn of a model
    auto_ship: bool = False
    mock: bool = False


class Build(BaseModel):
    """One build as it stands. Everything here survives a closed window."""

    run_id: str
    request: BuildRequest
    phase: Phase = "planning"
    profile: RepoProfile | None = None  # of an existing repository; a new one gets its own with the plan
    base: str = ""  # the commit the build started from
    plan: ExecutionPlan | None = None
    how_to_run: str = ""
    constraints: list[str] = Field(default_factory=list)  # added at the gate
    directives: list[UserDirective] = Field(default_factory=list)
    targets: dict[int, str] = Field(default_factory=dict)  # directive id -> the only part it is about
    delivered: list[int] = Field(default_factory=list)  # directives that reached a prompt
    joining: str = ""  # the part whose merge had begun and was not yet confirmed by a test run
    verdicts: list[GauntletVerdict] = Field(default_factory=list)
    duels: list[DuelOutcome] = Field(default_factory=list)
    stats: list[ProviderQuotaState] = Field(default_factory=list)


class Checkpoints:
    """Shares the store's connection, so there is one database, opened one way."""

    def __init__(self, store: Store) -> None:
        self._db = store._db
        self._db.executescript(_SCHEMA)

    def save(self, build: Build) -> None:
        """All of it, every time: a save that failed is made good by the next one. Never raises."""
        head = build.model_copy(update={"verdicts": [], "plan": build.plan and build.plan.model_copy(update={"tasks": []})})
        tasks = build.plan.tasks if build.plan else []
        try:
            with self._db:
                self._db.execute(
                    "INSERT INTO foundry_runs VALUES (?, ?, ?) "
                    "ON CONFLICT (run_id) DO UPDATE SET phase = excluded.phase, data = excluded.data",
                    (build.run_id, build.phase, head.model_dump_json()),
                )
                self._db.execute("DELETE FROM foundry_tasks WHERE run_id = ?", (build.run_id,))
                self._db.executemany(
                    "INSERT INTO foundry_tasks VALUES (?, ?, ?, ?, ?)",
                    [(build.run_id, n, t.node_id, t.status.value, t.model_dump_json()) for n, t in enumerate(tasks)],
                )
                self._db.executemany(
                    "INSERT OR REPLACE INTO foundry_verdicts VALUES (?, ?, ?, ?, ?)",
                    [(build.run_id, n, v.node_id, v.passed, v.model_dump_json()) for n, v in enumerate(build.verdicts)],
                )
        except sqlite3.Error as error:
            log.warning("could not save the build yet: %s", error)

    def load_build(self, run_id: str) -> Build | None:
        row = self._db.execute("SELECT data FROM foundry_runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        build = Build.model_validate_json(row["data"])
        if build.plan:
            build.plan.tasks = [WorktreeTask.model_validate_json(d) for d in self._rows("foundry_tasks", run_id)]
        build.verdicts = [GauntletVerdict.model_validate_json(d) for d in self._rows("foundry_verdicts", run_id)]
        return build

    def unfinished(self) -> list[str]:
        """Runs that `resume` could go on with, newest first."""
        rows = self._db.execute(
            "SELECT run_id FROM foundry_runs f WHERE phase != 'done' OR EXISTS ("
            "SELECT 1 FROM foundry_tasks t WHERE t.run_id = f.run_id AND t.status != 'MERGED') ORDER BY rowid DESC"
        )
        return [row["run_id"] for row in rows]

    def _rows(self, table: str, run_id: str) -> list[str]:
        rows = self._db.execute(f"SELECT data FROM {table} WHERE run_id = ? ORDER BY position", (run_id,))
        return [row["data"] for row in rows]
