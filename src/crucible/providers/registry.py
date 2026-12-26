"""Who sits at the table: from "claude=opus, gemini" to providers. Also checks that they work."""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import stat
import subprocess
import time
import uuid
from collections import Counter
from collections.abc import Awaitable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from crucible.contracts import (
    AGENT_NAMES,
    FAMILIES,
    AgentId,
    AgentProvider,
    ArenaEvent,
    ProviderHealth,
    files_marker,
    work_marker,
)

from .agy_cli import GeminiProvider
from .base import child_env, resolve_command
from .catalog import model_label, models
from .claude_cli import ClaudeProvider
from .codex_cli import GptProvider
from .mock_provider import MockProvider

PROVIDERS = {AgentId.CLAUDE: ClaudeProvider, AgentId.GEMINI: GeminiProvider, AgentId.GPT: GptProvider}
MOCK_MODELS = {AgentId.CLAUDE: "Opus", AgentId.GEMINI: "Helium", AgentId.GPT: "Astra"}


@dataclass(frozen=True)
class Pick:
    """One model somebody chose. Without `model` the best one its CLI lists is taken."""

    family: AgentId
    model: str | None = None
    label: str = ""


def installed() -> list[AgentId]:
    return [family for family in FAMILIES if resolve_command(PROVIDERS[family].binary)]


def parse_picks(text: str) -> list[Pick]:
    """From "claude=opus,gemini". ValueError messages are for the user."""
    picks = []
    for part in filter(None, (p.strip() for p in text.split(","))):
        name, _, model = (p.strip() for p in part.partition("="))
        if name.lower() not in {f.value for f in FAMILIES}:
            raise ValueError(f"{name!r} is not a model family. Use claude, gemini or gpt, such as claude=sonnet,gemini.")
        picks.append(Pick(AgentId(name.lower()), model or None, model_label(model)))
    if not 1 <= len(picks) <= 3:
        raise ValueError("Pick one, two or three models, such as claude=sonnet,gemini.")
    return picks


def seat(picks: Sequence[Pick]) -> dict[AgentId, Pick]:
    """One pick debates itself in three seats; the same family twice takes its second seat."""
    if len(picks) == 1:
        picks = list(picks) * 3
    taken: Counter[AgentId] = Counter()
    table = {}
    for pick in picks:
        taken[pick.family] += 1
        number = taken[pick.family]
        table[AgentId(pick.family.value + (f"-{number}" if number > 1 else ""))] = pick
    return {agent: table[agent] for agent in AgentId if agent in table}


def describe(picks: Sequence[Pick]) -> str:
    """What is about to happen at the table, in one sentence."""
    names = [f"{AGENT_NAMES[p.family]} {p.label}".strip() for p in picks]
    if len(names) == 1:
        return f"{names[0]} debates itself: three separate copies, each starting from a different angle."
    return f"{', '.join(names[:-1])} and {names[-1]} debate each other."


def resolve(picks: Sequence[Pick]) -> list[Pick]:
    """Fill in the model where none was chosen, so that the screen can name it. May ask a CLI."""
    out = []
    for pick in picks:
        if not pick.model:
            if own := PROVIDERS[pick.family]().model:
                pick = Pick(pick.family, own, model_label(own))
            else:
                best = models(pick.family)[0]
                pick = Pick(pick.family, best.id, best.label)
        out.append(pick)
    return out


def build_providers(
    *, mock: bool = False, speed: float = 1.0, picks: Sequence[Pick] | None = None, gate: asyncio.Event | None = None
) -> dict[AgentId, AgentProvider]:
    table = seat(picks or [Pick(family) for family in FAMILIES])
    if mock:
        return {
            agent: MockProvider(agent, speed=speed, gate=gate, model_label=pick.label or MOCK_MODELS[agent.family])
            for agent, pick in table.items()
        }
    return {
        agent: PROVIDERS[agent.family](agent, pick.model, pick.label or model_label(pick.model))
        for agent, pick in table.items()
    }


async def run_doctor(providers: dict[AgentId, AgentProvider]) -> list[ProviderHealth]:
    return await _reports(providers, (p.health_check() for p in providers.values()))


async def _reports(
    providers: dict[AgentId, AgentProvider], checks: Iterable[Awaitable[ProviderHealth]]
) -> list[ProviderHealth]:
    reports = await asyncio.gather(*checks, return_exceptions=True)
    return [
        ProviderHealth(agent=agent, ok=False, error=f"health check crashed: {type(r).__name__}: {r}")
        if isinstance(r, Exception) else r
        for agent, r in zip(providers, reports, strict=True)
    ]


async def run_write_check(providers: dict[AgentId, AgentProvider]) -> list[ProviderHealth]:
    """Can each of them really change files? One small turn per seat, in a repository that is thrown away."""
    return await _reports(providers, (_write_check(agent, p) for agent, p in providers.items()))


async def _write_check(agent: AgentId, provider: AgentProvider) -> ProviderHealth:
    if not shutil.which("git"):
        return ProviderHealth(agent=agent, ok=False, error="`git` was not found", fix="install git from https://git-scm.com")
    # Not in %TEMP%: Codex may write there anyway, so a success would prove nothing.
    database = os.environ.get("CRUCIBLE_DB")
    home = (Path(database).parent if database else Path.home() / ".crucible") / "tmp"
    home.mkdir(parents=True, exist_ok=True)

    async def ignore(_event: ArenaEvent) -> None:
        pass

    # Not made by `tempfile`: on Windows its folders are private to the user, and Codex's sandbox is then shut out.
    cwd = home / f"write-check-{uuid.uuid4().hex[:12]}"
    cwd.mkdir()
    try:
        (cwd / "colour.txt").write_text("red\n", encoding="utf-8")
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "start"]):
            await asyncio.to_thread(_git, cwd, *args)
        start = time.monotonic()
        result = await provider.invoke_workspace(
            cwd=str(cwd),
            prompt=f"{work_marker('build', 'write-check')}\n{files_marker(['hello.txt', 'colour.txt'])}\n\n"
                   "This is a check that you can change files. In the current folder, create hello.txt with the one "
                   "word hello in it, and change the word in colour.txt from red to blue. Do nothing else.",
            owned_globs=["hello.txt", "colour.txt"], max_turns=10, timeout_seconds=180, on_event=ignore, effort="low",
        )
        health = ProviderHealth(agent=agent, ok=False, raw_preview=result.summary[:80],
                                latency_ms=max(1, int((time.monotonic() - start) * 1000)))
        changed = (await asyncio.to_thread(_git, cwd, "status", "--porcelain")).splitlines()
    finally:
        shutil.rmtree(cwd, onexc=_unlock)
    missing = [name for line, name in (("?? hello.txt", "hello.txt"), (" M colour.txt", "colour.txt"))
               if line not in changed]
    if not result.ok:
        health.error = result.error_message or "the turn failed"
        health.fix = getattr(provider, "login", None) if result.auth_error else None
    elif missing:
        health.error = ("it said it was done, but it changed nothing" if not changed
                        else f"it said it was done, but {' and '.join(missing)} did not change")
    health.ok = not health.error
    return health


def _unlock(remove, name, _error) -> None:
    """git's own files are read-only, and Windows will not delete those. What still stays does no harm."""
    with contextlib.suppress(OSError):
        os.chmod(name, stat.S_IWRITE)
        remove(name)


def _git(cwd: Path, *args: str) -> str:
    who = ["-c", "user.name=CRUCIBLE", "-c", "user.email=crucible@localhost", "-c", "commit.gpgsign=false",
           "-c", "core.hooksPath=/dev/null"]
    done = subprocess.run(["git", *who, *args], cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL, env=child_env(),
                          encoding="utf-8", errors="replace", timeout=30,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
    if done.returncode:
        raise RuntimeError(f"git {args[0]} failed: {done.stderr.strip()[-300:]}")
    return done.stdout
