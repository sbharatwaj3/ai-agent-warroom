"""Turns the architect's draft into a plan that can be built, or says everything that is wrong with it."""

from __future__ import annotations

import re
import sys
from collections.abc import Awaitable, Callable, Sequence
from functools import lru_cache
from pathlib import Path

from crucible.contracts import (
    ASSEMBLY,
    FOUNDATION,
    AgentId,
    ArenaMode,
    ExecutionPlan,
    PartDraft,
    PipelineEntryKind,
    PlanDraft,
    RepoProfile,
    WorkshopError,
    WorktreeTask,
)
from crucible.engine.exports import slugify
from crucible.prompts import build as prompts

from .toolchain import LOCK_FILES, TOOLCHAIN_FILES, new_profile

_ID = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*")
_TAKEN = {
    FOUNDATION, ASSEMBLY, "integration", "main", "con", "prn", "aux", "nul",
    *(f"{port}{n}" for port in ("com", "lpt") for n in range(1, 10)),
}  # fmt: skip
_PATTERN = re.compile(r"[\w.@+*?/-]+")
_OFF_LIMITS = {".git", ".crucible_wt", ".crucible_duels", ".venv", "node_modules"}
_VERSION = r"(==|>=|<=|~=|!=|<|>)\d[\w.*]*"
_PACKAGE = {
    "python": re.compile(rf"[A-Za-z0-9]([\w.-]*[A-Za-z0-9])?(\[[\w,-]+\])?({_VERSION}(,{_VERSION})*)?"),
    "node": re.compile(r"(@[a-z0-9][\w.-]*/)?[a-z0-9][a-z0-9._-]*(@[~^]?\d[\w.-]*)?"),
}
AFFINITY = {
    "contracts": AgentId.CLAUDE,
    "interface": AgentId.CLAUDE,
    "logic": AgentId.GPT,
    "data": AgentId.GEMINI,
}


async def draw_up(
    ask: Callable[[str], Awaitable[PlanDraft]], prompt: str, profile: RepoProfile | None
) -> PlanDraft:
    """A sound draft, after at most one repair. `profile` is the existing repository, None for a new one."""
    draft = await ask(prompt)
    if not (reasons := problems(draft, profile)):
        return draft
    draft = await ask(prompts.repair(prompt, reasons))
    if reasons := problems(draft, profile):
        raise WorkshopError(f"The plan could not be used, even after a second try: {reasons[0]} Try again, or describe it more simply.")
    return draft


def problems(draft: PlanDraft, profile: RepoProfile | None) -> list[str]:
    """Every reason why this draft cannot be built, in words the architect can act on."""
    new = profile is None
    attack = (profile or new_profile(Path("."), draft.stack, [])).attack_glob
    parts = {p.node_id: p for p in draft.parts}
    out = []
    ids = [p.node_id for p in draft.parts]
    for node_id in dict.fromkeys(ids):
        if ids.count(node_id) > 1:
            out.append(f"The id {node_id!r} is used twice.")
        if not _ID.fullmatch(node_id) or len(node_id) > 30 or node_id in _TAKEN or node_id.startswith("duel-"):
            out.append(f"{node_id!r} cannot be an id. Use a short kebab-case name such as 'rate-limit'.")
    out += _dependency_problems(parts)

    owners = {p.node_id: tidy(p.owned_globs) for p in draft.parts}
    shared, assembly = tidy(draft.foundation_globs), tidy(draft.assembly_globs)
    for owner, globs in {FOUNDATION: shared, **owners, ASSEMBLY: assembly}.items():
        if not globs and (new or owner in parts):
            out.append(f"{owner} has no files.")
        for glob in globs:
            out += [f"{owner}: {problem}" for problem in _file_problems(glob, attack, draft.stack if new else "")]
        if owner != FOUNDATION and (hit := _shared_file(globs, shared)):
            out.append(f"{owner} covers {hit[0]}, which belongs to the foundation ({hit[1]}).")
        if new and owner in parts and globs and not any("test" in glob for glob in globs):
            out.append(f"{owner} owns no test file, so its builder could not test it.")
    before = {node_id: _all_before(node_id, parts) for node_id in parts}
    names = list(parts)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            if a not in before[b] and b not in before[a] and (hit := _shared_file(owners[a], owners[b])):
                out.append(f"{a} and {b} are built at the same time but both cover the same file ({hit[0]} and {hit[1]}).")
    for part in draft.parts:
        if not part.instructions.strip():
            out.append(f"{part.node_id} has no instructions.")
    if shared and not draft.foundation_instructions.strip():
        out.append("The foundation has no instructions.")
    if assembly and not draft.assembly_instructions.strip():
        out.append("The assembly has no instructions.")
    return out + _package_problems(draft, profile)


def to_plan(
    draft: PlanDraft,
    *,
    run_id: str,
    kind: PipelineEntryKind,
    profile: RepoProfile,
    seats: Sequence[AgentId],
    mode: ArenaMode = ArenaMode.WARROOM,
) -> ExecutionPlan:
    """A sound draft as tasks, in the order they are drawn: foundation, parts, assembly."""
    parts = {p.node_id: p for p in draft.parts}
    waves: dict[str, int] = {}

    def wave(node_id: str) -> int:
        if node_id not in waves:
            waves[node_id] = 1 + max((wave(d) for d in parts[node_id].depends_on if d in parts), default=0)
        return waves[node_id]

    crew = _Crew(seats)
    tasks = [
        WorktreeTask(
            node_id=FOUNDATION, title="Shared base", wave=0, role="contracts", owned_globs=tidy(draft.foundation_globs),
            instructions=draft.foundation_instructions, blurb="The names and shapes every other part agrees on.",
            **crew.pick("contracts"),
        )
    ]  # fmt: skip
    risky = next((p.node_id for p in draft.parts if p.high_risk), None)
    for part in draft.parts:
        tasks.append(
            WorktreeTask(
                node_id=part.node_id, title=part.title, wave=wave(part.node_id), instructions=part.instructions,
                depends_on=[FOUNDATION, *dict.fromkeys(d for d in part.depends_on if d in parts)],
                owned_globs=tidy(part.owned_globs), acceptance_checks=part.acceptance_checks, blurb=part.blurb,
                high_risk=part.node_id == risky, **crew.pick(part.kind),
            )
        )  # fmt: skip
    tasks.append(
        WorktreeTask(
            node_id=ASSEMBLY, title="Assembly", wave=max(waves.values()) + 1, role="integration",
            depends_on=[FOUNDATION, *parts], owned_globs=tidy(draft.assembly_globs),
            instructions=draft.assembly_instructions, blurb="Puts the parts together into one thing you can run.",
            **crew.pick("contracts"),
        )
    )  # fmt: skip
    return ExecutionPlan(
        run_id=run_id, entry_kind=kind, project_name=slugify(draft.project_name), summary=draft.summary, repo=profile,
        tasks=tasks, mode=mode, packages=draft.packages,
    )  # fmt: skip


def set_duels(plan: ExecutionPlan, node_ids: Sequence[str]) -> list[str]:
    """Make exactly these parts duels. Returns the names that are no part of this plan."""
    parts = {t.node_id: t for t in plan.tasks if t.role == "worker"}
    for task in parts.values():
        task.is_duel = task.node_id in node_ids
    return [n for n in dict.fromkeys(node_ids) if n not in parts]


def tidy(globs: Sequence[str]) -> list[str]:
    """The same patterns in the one form everybody uses: POSIX, no './', a folder as 'folder/**'."""
    out = []
    for glob in globs:
        glob = re.sub(r"^(\./)+", "", glob.strip().replace("\\", "/"))
        out.append(glob + "**" if glob.endswith("/") and glob != "/" else glob)
    return list(dict.fromkeys(filter(None, out)))


def overlap(a: str, b: str) -> bool:
    """Whether some file could match both patterns. Case does not tell files apart on Windows."""
    return _meet(_segments(a), _segments(b), "**")


# ---------------------------------------------------------------- pieces


def _segments(glob: str) -> tuple[str, ...]:
    segments = tuple(glob.lower().split("/"))
    return (*segments, "*") if segments[-1] == "**" else segments


@lru_cache(maxsize=10_000)
def _meet(a: tuple[str, ...], b: tuple[str, ...], star: str) -> bool:
    """`star` stands for any run of items. Works on the folders of a path and on the letters of a name."""
    if a and a[0] == star:
        return _meet(a[1:], b, star) or (bool(b) and _meet(a, b[1:], star))
    if b and b[0] == star:
        return _meet(b, a, star)
    if not a or not b:
        return not a and not b
    if star == "**":
        same = _meet(tuple(a[0]), tuple(b[0]), "*")
    else:
        same = a[0] == b[0] or "?" in (a[0], b[0])
    return same and _meet(a[1:], b[1:], star)


def _shared_file(mine: Sequence[str], theirs: Sequence[str]) -> tuple[str, str] | None:
    return next(((a, b) for a in mine for b in theirs if overlap(a, b)), None)


def _dependency_problems(parts: dict[str, PartDraft]) -> list[str]:
    out = []
    for part in parts.values():
        for needed in part.depends_on:
            if needed not in parts and needed != FOUNDATION:
                out.append(f"{part.node_id} depends on {needed!r}, which is not one of the parts.")
    circle = [node_id for node_id in parts if node_id in _all_before(node_id, parts)]
    if circle:
        out.append(f"These parts wait for each other, so none could ever start: {', '.join(circle)}.")
    return out


def _all_before(node_id: str, parts: dict[str, PartDraft]) -> set[str]:
    """Everything that is finished before this part starts."""
    seen: set[str] = set()
    todo = list(parts[node_id].depends_on)
    while todo:
        if (needed := todo.pop()) in parts and needed not in seen:
            seen.add(needed)
            todo += parts[needed].depends_on
    return seen


def _file_problems(glob: str, attack: str, new_stack: str) -> list[str]:
    segments = glob.split("/")
    if ".." in segments or glob.startswith(("/", "~")) or ":" in glob:
        return [f"{glob} leaves the repository. Use paths relative to its main folder."]
    if not _PATTERN.fullmatch(glob):
        return [f"{glob} has a space, a bracket or another character that cannot be used. Write the names out, or use *."]
    if _OFF_LIMITS & {s.lower() for s in segments}:
        return [f"{glob} is off limits."]
    tools = [name for name in (*TOOLCHAIN_FILES, *LOCK_FILES) if overlap(glob, name) or segments[-1].lower() == name]
    if tools:
        return [f"{glob} covers {tools[0]}. Project, package and lock files are not written by the parts."]
    if overlap(glob, attack):
        return [f"{glob} covers {attack}, which is kept free for the rivals' tests. Name your test files one by one."]
    if new_stack == "python" and segments[0] == "src" and any("-" in s for s in segments[1:-1]):
        return [f"{glob} has a folder with a hyphen, which Python cannot import. Use an underscore."]
    return []


def _package_problems(draft: PlanDraft, profile: RepoProfile | None) -> list[str]:
    if profile:
        return ["This build cannot install packages into an existing repository. `packages` must be empty."] if draft.packages else []
    out = []
    for name in draft.packages:
        if not _PACKAGE[draft.stack].fullmatch(name):
            out.append(f"{name!r} is not a package name. Only plain names are allowed, with a version if needed.")
        elif draft.stack == "python" and name.lower() in sys.stdlib_module_names:
            out.append(f"{name!r} is part of Python itself and must not be installed.")
    return out


class _Crew:
    """Who builds and who attacks, as announced before the start. Who is resting can still change it."""

    def __init__(self, seats: Sequence[AgentId]) -> None:
        self._building = dict.fromkeys(seats, 0)
        self._attacking = dict.fromkeys(seats, 0)

    def pick(self, kind: str) -> dict[str, AgentId]:
        wanted = AFFINITY[kind]
        builder = min(self._building, key=lambda a: (a.family != wanted, self._building[a]))
        if self._building[builder] > min(self._building.values()) + 1 and kind != "contracts":
            builder = min(self._building, key=self._building.get)
        self._building[builder] += 1
        rivals = [a for a in self._attacking if a.family != builder.family] or [a for a in self._attacking if a != builder]
        reviewer = min(rivals, key=self._attacking.get) if rivals else builder
        self._attacking[reviewer] += 1
        return {"assigned_builder": builder, "assigned_reviewer": reviewer}
