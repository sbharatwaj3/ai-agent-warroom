"""SQLite memory: every run, its event stream, and the all-time leaderboard."""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from datetime import datetime
from itertools import count
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from crucible.contracts import AgentId, ArenaEvent, ArenaMode, IdeationBrief, PlainSummary

from .exports import RunResult, slugify, write_files
from .scoring import killing_attack, standing

RunStatus = Literal["running", "completed", "failed", "aborted"]

log = logging.getLogger(__name__)

_PENDING_LIMIT = 100
_OPEN_SECONDS = 5
_REST_SECONDS = 2
_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, topic TEXT NOT NULL, mode TEXT NOT NULL, mock INTEGER NOT NULL,
    status TEXT NOT NULL, started_at TEXT NOT NULL, duration_ms INTEGER,
    champion TEXT, winner TEXT, export_dir TEXT, result TEXT
);
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT NOT NULL, seq INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY (run_id, seq)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS agent_stats (
    run_id TEXT NOT NULL, agent TEXT NOT NULL, won INTEGER NOT NULL, concepts_killed INTEGER NOT NULL,
    fatal_attacks_landed INTEGER NOT NULL, champions_saved INTEGER NOT NULL, PRIMARY KEY (run_id, agent)
) WITHOUT ROWID;
"""


class RunSummary(BaseModel):
    run_id: str
    topic: str
    mode: ArenaMode
    mock: bool
    status: RunStatus
    started_at: str
    duration_ms: int | None
    champion: str | None
    winner: AgentId | None
    export_dir: str | None


class AgentStanding(BaseModel):
    agent: AgentId
    runs: int
    wins: int
    win_rate: float  # 0..1
    concepts_killed: int  # rivals' concepts that died with this agent's attack as the heaviest
    fatal_attacks_landed: int  # not counting overruled ones
    champions_saved: int


class Store:
    def __init__(self, path: Path | None = None) -> None:
        if path is None:
            path = Path(os.environ.get("CRUCIBLE_DB") or Path.home() / ".crucible" / "crucible.db")
        path.parent.mkdir(parents=True, exist_ok=True)
        self._pending: list[tuple[str, int, str]] = []
        self._retry_at = 0.0
        self._db = sqlite3.connect(path, timeout=_OPEN_SECONDS)
        self._db.row_factory = sqlite3.Row
        self._enable_wal()
        self._db.execute("PRAGMA synchronous = NORMAL")
        self._db.executescript(_SCHEMA)
        # From here on this runs on the UI's event loop, and events that cannot be saved are kept and retried.
        self._db.execute("PRAGMA busy_timeout = 250")

    def _enable_wal(self) -> None:
        """SQLite does not wait for other processes when switching a new database to WAL, so we do."""
        deadline = time.monotonic() + _OPEN_SECONDS
        while True:
            try:
                self._db.execute("PRAGMA journal_mode = WAL")
                return
            except sqlite3.OperationalError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.05)

    def close(self) -> None:
        try:
            self._flush()
        except sqlite3.Error as error:
            log.warning("some events were never saved: %s", error)
        self._db.close()

    def create_run(self, brief: IdeationBrief, *, mock: bool) -> str:
        now = datetime.now()
        base = f"{now:%Y%m%d-%H%M%S}_{slugify(brief.topic)}"
        for n in count(1):
            run_id = base if n == 1 else f"{base}-{n}"
            try:
                with self._db:
                    self._db.execute(
                        "INSERT INTO runs (run_id, topic, mode, mock, status, started_at) "
                        "VALUES (?, ?, ?, ?, 'running', ?)",
                        (run_id, brief.topic, brief.mode.value, mock, now.isoformat(timespec="seconds")),
                    )
                return run_id
            except sqlite3.IntegrityError:
                continue
        raise AssertionError("unreachable")

    def append_event(self, run_id: str, event: ArenaEvent) -> None:
        """Streamed text waits in memory for the next real event, so it does not cost a commit per chunk.
        Raises sqlite3.Error if saving failed; the events are kept, and tried again after a short rest."""
        self._pending.append((run_id, event.seq, event.model_dump_json()))
        due = event.event_type != "agent_stream_chunk" or len(self._pending) >= _PENDING_LIMIT
        if due and time.monotonic() >= self._retry_at:
            try:
                self._flush()
            except sqlite3.Error:
                self._retry_at = time.monotonic() + _REST_SECONDS
                raise

    def finish_run(
        self, run_id: str, status: RunStatus, duration_ms: int, result: RunResult | None = None
    ) -> None:
        self._flush()
        with self._db:
            self._db.execute(
                "UPDATE runs SET status = ?, duration_ms = ? WHERE run_id = ?", (status, duration_ms, run_id)
            )
            if result:
                self._save_result(run_id, result)

    def list_runs(self) -> list[RunSummary]:
        """Newest first."""
        columns = ", ".join(RunSummary.model_fields)
        rows = self._db.execute(f"SELECT {columns} FROM runs ORDER BY rowid DESC")
        return [RunSummary(**row) for row in rows]

    def load_events(self, run_id: str) -> list[ArenaEvent]:
        self._flush()
        rows = self._db.execute("SELECT data FROM events WHERE run_id = ? ORDER BY seq", (run_id,))
        return [ArenaEvent.model_validate_json(row["data"]) for row in rows]

    def load_result(self, run_id: str) -> RunResult | None:
        row = self._db.execute("SELECT result FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        return RunResult.model_validate_json(row["result"]) if row and row["result"] else None

    def add_plain(self, run_id: str, plain: PlainSummary) -> None:
        """Give an old run the plain version it was made without, in its result and in its recording."""
        result, events = self.load_result(run_id), self.load_events(run_id)
        result.blueprint.plain = plain
        with self._db:
            self._db.execute("UPDATE runs SET result = ? WHERE run_id = ?", (result.model_dump_json(), run_id))
            for event in events:
                if event.event_type == "champion_unmasked":
                    event.payload["blueprint"]["plain"] = plain.model_dump()
                    row = (event.model_dump_json(), run_id, event.seq)
                    self._db.execute("UPDATE events SET data = ? WHERE run_id = ? AND seq = ?", row)

    def resolve_run_id(self, ref: str) -> str:
        """Accepts "latest", an id or an unambiguous start of one. LookupError messages are for the user."""
        run_ids = [row["run_id"] for row in self._db.execute("SELECT run_id FROM runs ORDER BY rowid DESC")]
        if not run_ids:
            raise LookupError('No runs yet. Start one with: warroom run "your topic"')
        if ref == "latest":
            return run_ids[0]
        if ref in run_ids:
            return ref
        matches = [run_id for run_id in run_ids if run_id.startswith(ref)]
        if len(matches) > 1:
            raise LookupError(f"{ref!r} matches more than one run: {', '.join(matches[:5])}")
        if not matches:
            raise LookupError(f"No run matches {ref!r}. See them all with: warroom history")
        return matches[0]

    def leaderboard(self) -> list[AgentStanding]:
        """Best first. Only completed real runs are ever counted."""
        rows = self._db.execute(
            "SELECT agent, COUNT(*) AS runs, SUM(won) AS wins, AVG(won) AS win_rate, "
            "SUM(concepts_killed) AS concepts_killed, SUM(fatal_attacks_landed) AS fatal_attacks_landed, "
            "SUM(champions_saved) AS champions_saved "
            "FROM agent_stats GROUP BY agent ORDER BY win_rate DESC, wins DESC, champions_saved DESC, agent"
        )
        return [AgentStanding(**row) for row in rows]

    def _flush(self) -> None:
        if self._pending:
            with self._db:
                self._db.executemany("INSERT INTO events VALUES (?, ?, ?)", self._pending)
            self._pending.clear()

    def _save_result(self, run_id: str, result: RunResult) -> None:
        blueprint = result.blueprint
        self._db.execute(
            "UPDATE runs SET champion = ?, winner = ?, export_dir = ?, result = ? WHERE run_id = ?",
            (blueprint.codename, blueprint.origin_agent.value, result.export_dir, result.model_dump_json(), run_id),
        )
        if result.mock or any(agent.seat > 1 for agent in result.agents):  # beating yourself proves nothing
            return
        dead = [c.slot_id for c in result.concepts if not c.alive]
        killers = [blow.attacker for slot in dead if (blow := killing_attack(slot, result.attacks))]
        landed = [a for c in result.concepts for a in standing(c.slot_id, result.attacks)]
        fatal = [a.attacker for a in landed if a.severity == "FATAL"]
        for agent in result.agents:
            stats = (
                agent == blueprint.origin_agent,
                killers.count(agent),
                fatal.count(agent),
                agent == blueprint.saving_critic_agent,
            )
            self._db.execute("INSERT INTO agent_stats VALUES (?, ?, ?, ?, ?, ?)", (run_id, agent.value, *stats))


def default_runs_dir() -> Path:
    """One place, whatever folder the command was typed in."""
    return Path(os.environ.get("CRUCIBLE_RUNS") or Path.home() / "warroom")


def export_run(store: Store, run_id: str, folder: Path | None = None) -> Path:
    """Write the four files, by default where the run first put them."""
    result = store.load_result(run_id)
    if result is None:
        status = next((r.status for r in store.list_runs() if r.run_id == run_id), "unknown")
        raise LookupError(f"Run {run_id} is {status}, so it has no champion to export.")
    folder = folder or Path(result.export_dir or default_runs_dir() / run_id)
    write_files(result, store.load_events(run_id), folder)
    return folder
