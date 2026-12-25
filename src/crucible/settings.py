"""What somebody chose last time. Losing this file costs nothing but a few key presses."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from .contracts import AgentId, ArenaMode

log = logging.getLogger(__name__)


class Settings(BaseModel):
    off: list[AgentId] = []  # families left out of the debate
    models: dict[AgentId, str | None] = {}  # family -> model id
    mode: ArenaMode = ArenaMode.WARROOM
    effort: Literal["standard", "high", "max"] = "high"
    web: bool = True
    seen_home: bool = False


def _path() -> Path:
    database = os.environ.get("CRUCIBLE_DB")
    return (Path(database).parent if database else Path.home() / ".crucible") / "settings.json"


def load() -> Settings:
    try:
        return Settings.model_validate_json(_path().read_text(encoding="utf-8"))
    except (OSError, ValidationError, UnicodeDecodeError):
        return Settings()


def save(settings: Settings) -> None:
    try:
        _path().parent.mkdir(parents=True, exist_ok=True)
        _path().write_text(settings.model_dump_json(indent=2), encoding="utf-8")
    except OSError as error:  # a choice that is not remembered must not stop a debate
        log.warning("settings were not saved: %s", error)
