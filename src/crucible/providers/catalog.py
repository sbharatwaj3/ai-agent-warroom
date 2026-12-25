"""Which models each CLI offers, and what to call them. Nothing here talks to a model."""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from crucible.contracts import AgentId

from .base import child_env, resolve_command

EFFORTS = ("low", "medium", "high", "xhigh")
_NOISE = {"claude", "gemini", "gpt", *EFFORTS, "*"}


@dataclass(frozen=True)
class ModelOption:
    id: str | None  # what the CLI is given; None leaves the choice to it, "*" stands for the effort
    label: str
    note: str = ""


def model_label(model: str | None) -> str:
    """"claude-opus-5-6" -> "Opus 5.6"."""
    if not model:
        return ""
    words: list[str] = []
    for part in re.split(r"[-\s]+", model):
        if part.lower() in _NOISE or re.fullmatch(r"\d{6,}", part):
            continue
        if part.isdigit() and words and words[-1][-1].isdigit():
            words[-1] += f".{part}"
        else:
            words.append(part if part[0].isdigit() else part[0].upper() + part[1:])
    return " ".join(words) or model


CLAUDE_MODELS = [
    ModelOption("opus", "Opus", "the default: strong and thorough"),
    ModelOption("sonnet", "Sonnet", "faster, uses less of your plan"),
    ModelOption("haiku", "Haiku", "fastest and lightest"),
    ModelOption("fable", "Fable", "the largest; not on every plan"),
]


def gpt_models() -> list[ModelOption]:
    """The list Codex keeps for its own picker, best first."""
    path = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "models_cache.json"
    try:
        found = [m for m in json.loads(path.read_text(encoding="utf-8"))["models"] if m.get("visibility") == "list"]
        found.sort(key=lambda m: m.get("priority", 99))
        return [ModelOption(m["slug"], model_label(m["slug"]), m.get("description") or "") for m in found]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def gemini_models() -> list[ModelOption]:
    """Asks `agy`, which takes a second or two. Its ids end in the effort, so each model is listed once."""
    command = resolve_command("agy")
    if not command:
        return []
    try:
        listed = subprocess.run(
            [*command, "models"], capture_output=True, stdin=subprocess.DEVNULL, env=child_env(), timeout=15,
            encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    options: dict[str, ModelOption] = {}
    for line in listed.splitlines():
        slug, _, title = line.partition("\t")
        if not title:
            continue
        base, _, effort = slug.strip().rpartition("-")
        model = f"{base}-*" if effort in EFFORTS else slug.strip()
        options.setdefault(model, ModelOption(model, model_label(re.sub(r"\s*\(.*\)", "", title.strip()))))
    return list(options.values())


def models(family: AgentId) -> list[ModelOption]:
    """Best guess first; never empty."""
    found = {
        AgentId.CLAUDE: lambda: CLAUDE_MODELS, AgentId.GEMINI: gemini_models, AgentId.GPT: gpt_models,
    }[family]()
    return found or [ModelOption(None, "CLI default", "whatever the CLI is set to")]
