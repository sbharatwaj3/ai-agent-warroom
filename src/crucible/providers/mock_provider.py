"""A stand-in for all three CLIs: drives the demo, the screenshots and every test above this layer.

It reads the slots and attacks in the prompt through `contracts.markers`, so it answers about what it
was actually asked.
"""

from __future__ import annotations

import asyncio
import random
import re
import textwrap
from collections.abc import AsyncIterator, Sequence
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from crucible.contracts import (
    FAMILIES,
    AgentId,
    AgentVisualState,
    ArenaEvent,
    AttackDraft,
    BriefReading,
    ChampionSynthesisResponse,
    ConceptDraft,
    CrossExamResponse,
    DivergeResponse,
    EventCallback,
    FinalsVoteResponse,
    MutateKillResponse,
    MutationStep,
    PlainSummary,
    ProviderHealth,
    RedTeamResponse,
    RulingDraft,
    SlotScores,
    WorkspaceTurnResult,
    find_attack_markers,
    find_concept_slots,
    find_doomed_slot,
    find_files,
    find_work,
)

from . import mock_project
from .base import short_command
from .mock_content import (
    ATTACKS,
    CONCEPTS,
    LANDSCAPE,
    PREFERENCES,
    RATIONALE,
    READING,
    REJECTED,
    SEARCHES,
    THOUGHTS,
    WEAK,
)

T = TypeVar("T", bound=BaseModel)

# Seconds at speed 1; a whole run (one of each, plus cross-exam) lands between 60 and 90.
_DURATION = {
    "BriefReading": 5,
    "DivergeResponse": 22,
    "RedTeamResponse": 19,
    "MutateKillResponse": 16,
    "CrossExamResponse": 9,
    "FinalsVoteResponse": 9,
    "ChampionSynthesisResponse": 13,
    "PlainSummary": 3,
    # The second act. The longest chain of a build is about 75, and real test runs come on top.
    "PlanDraft": 9,
    "contracts": 7,
    "build": 11,
    "fix": 7,
    "attack": 7,
    "duel_attack": 7,
    "triage": 7,
    "integrate": 9,
}
_PACE = {AgentId.CLAUDE: (1.0, 0.02), AgentId.GEMINI: (0.9, 0.08), AgentId.GPT: (0.95, 0.14)}  # length, lead-in
_WRITING = {
    "RedTeamResponse": AgentVisualState.ATTACKING,
    "CrossExamResponse": AgentVisualState.ATTACKING,
    "MutateKillResponse": AgentVisualState.DEFENDING,
    "FinalsVoteResponse": AgentVisualState.VOTING,
}
_SEVERITY = {"FATAL": 0, "MAJOR": 1, "MINOR": 2}


def _sections(prompt: str) -> dict[str, str]:
    """'### ...' heading line -> the text under it."""
    parts = re.split(r"(?m)^(?=### )", prompt)
    return {p.split("\n", 1)[0].strip(): p.split("\n", 1)[-1] for p in parts if p.startswith("### ")}


def _concepts_in(prompt: str) -> dict[str, str | None]:
    """slot -> codename of the canned concept described there (None if it is not one of ours)."""
    bodies = {heading.split()[-1]: body for heading, body in _sections(prompt).items()
              if heading.startswith("### CONCEPT ")}
    found = {}
    for slot in find_concept_slots(prompt):
        body = bodies.get(slot, "")
        hits = sorted((body.find(name), name) for name in CONCEPTS if name in body)
        found[slot] = hits[0][1] if hits else None
    return found


def _attacks_in(prompt: str) -> list[tuple[str, str, AgentId | None, str | None]]:
    """(attack id, target slot, canned attacker, canned target) for every attack in the prompt."""
    sections = _sections(prompt)
    found = []
    for attack_id, slot in find_attack_markers(prompt):
        body = sections.get(f"### ATTACK {attack_id} -> {slot}", "")
        key = next((k for k, v in ATTACKS.items() if v[2][:40] in body), (None, None))
        found.append((attack_id, slot, *key))
    return found


def _directives(prompt: str) -> list[str]:
    # The text is on the label's line or on the "> " quoted lines under it.
    found = dict(re.findall(r"(?m)^USER DIRECTIVE #(\d+):?[ \t]*(.*(?:\n>.*)*)", prompt))
    return [
        f'#{n} "{" ".join(re.sub(r"(?m)^> ?", "", text).split())[:120]}": applied, and it shaped the choices above.'
        for n, text in found.items()
    ]


def _draft(name: str, **changes: str) -> ConceptDraft:
    data = {k: CONCEPTS[name][k] for k in ConceptDraft.model_fields if k != "codename"}
    return ConceptDraft(codename=name, **{**data, **changes})


def _chosen(script: dict[str, str], asked: list[str], node: str, root: Path) -> dict[str, str]:
    """What the script has for the files somebody asked for, and nothing else. Harmless filler for the rest."""
    name, home = node.replace("-", "_"), root.resolve()
    asked = [glob for glob in asked if (home / glob.replace("*", "x")).resolve().is_relative_to(home)]
    found = {path: text for path, text in script.items() if any(fnmatchcase(path, glob) for glob in asked)}
    if not found:
        paths = [re.sub(r"\*+", name, glob) for glob in asked]
        paths = [path if Path(path).suffix else f"{path.rstrip('/')}.py" for path in paths]
        paths = paths[:1] if "" in script else paths  # an attack is one file, under the name the prompt gives it
        for path in paths:
            old = (root / path).read_text(encoding="utf-8") if (root / path).is_file() else ""
            found[path] = script.get("") or old + mock_project.filler(path)
    return found


def _growing(text: str) -> list[str]:
    """A file as it comes into being, in at most four steps."""
    blocks = text.rstrip("\n").split("\n\n")
    cuts = sorted({round(len(blocks) * i / 4) for i in range(1, 5)} - {0})
    return [*("\n\n".join(blocks[:cut]) + "\n" for cut in cuts[:-1]), text]


def _to_read(prompt: str, asked: list[str], root: Path, writing: dict[str, str]) -> list[str]:
    """What a builder would look at first: the test that failed, or else the code it builds on."""
    named = dict.fromkeys(re.findall(r"tests/[\w./-]+\.py", prompt))
    failing = [path for path in named if path not in asked and (root / path).is_file()]
    code = sorted(p.relative_to(root).as_posix() for p in root.glob("*/*.py")) if not failing else []
    return [*failing, *(p for p in code if p.startswith(("porch_light/", "quiet_hours/")) and p not in writing)][:2]


class MockProvider:
    def __init__(
        self, agent_id: AgentId, *, speed: float = 1.0, seed: int = 7, model_label: str = "",
        gate: asyncio.Event | None = None,
    ):
        """While `gate` is clear the performance holds its breath: a demo waits for whoever is reading."""
        self.agent_id, self.speed, self.seed, self.model_label, self.gate = agent_id, speed, seed, model_label, gate
        # The script has three parts. When one family fills the table, each seat still gets a part of its own.
        self.part = FAMILIES[(FAMILIES.index(agent_id.family) + agent_id.seat - 1) % 3]
        self._calls = 0
        self._sleep = asyncio.sleep

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(agent=self.agent_id, ok=True, binary_found="mock", latency_ms=1,
                              raw_preview="ready")

    async def invoke_structured(
        self,
        *,
        prompt: str,
        response_model: type[T],
        web_research: bool,
        effort: str,
        timeout_seconds: int,
        on_event: EventCallback,
    ) -> T:
        kind = response_model.__name__
        self._calls += 1
        rng = random.Random(f"{self.seed}:{self.agent_id.value}:{kind}:{self._calls}")
        answer, readable = getattr(self, f"_{kind}")(prompt, rng)
        await self._perform(kind, readable, web_research, rng, on_event)
        return answer

    async def _perform(self, kind, readable, web_research, rng, on_event) -> None:
        """Stream a believable turn: think, search, think, write."""
        thoughts = list(THOUGHTS[self.part].get(kind, [""]))
        searches = list(SEARCHES[self.part].get(kind, [])) if web_research else []
        steps: list[tuple[str, dict]] = []

        def state(visual: AgentVisualState, summary: str) -> None:
            steps.append(("agent_state", {"visual_state": visual, "summary": summary}))

        def say(text: str) -> None:
            steps.extend(("agent_stream_chunk", {"detail": piece}) for piece in textwrap.wrap(text, 200))

        state(AgentVisualState.THINKING, "thinking")
        say(thoughts.pop(0))
        for search_kind, query in searches:
            state(AgentVisualState.SEARCHING_WEB, f"{search_kind}: {query}")
            steps.append(("web_search", {"url_or_query": query, "payload": {"kind": search_kind},
                                         "summary": f"{search_kind}: {query}"}))
            if thoughts:
                state(AgentVisualState.THINKING, "thinking")
                say(thoughts.pop(0))
        for thought in thoughts:
            say(thought)
        writing = _WRITING.get(kind, AgentVisualState.DRAFTING)
        state(writing, writing.value.lower())
        for text in readable:
            say(text)
        state(AgentVisualState.DONE, "done")

        async for event_type, fields in self._paced(kind, steps, rng):
            await on_event(ArenaEvent(timestamp_ms=0, event_type=event_type, agent=self.agent_id, **fields))

    async def _paced(self, kind: str, steps: list, rng: random.Random) -> AsyncIterator:
        """The steps of a turn, each when its moment has come."""
        length, lead = _PACE[self.part]
        total = _DURATION[kind] * length * rng.uniform(0.96, 1.0)
        weights = [rng.uniform(0.5, 1.5) for _ in steps]
        scale = total * (1 - lead) / sum(weights)
        for i, (step, weight) in enumerate(zip(steps, weights, strict=True)):
            delay = weight * scale + (total * lead if i == 0 else 0)
            await self._sleep(delay / self.speed if self.speed > 0 else 0)
            if self.gate:
                await self.gate.wait()
            yield step

    async def invoke_workspace(
        self,
        *,
        cwd: str,
        prompt: str,
        owned_globs: list[str],
        max_turns: int,
        timeout_seconds: int,
        on_event: EventCallback,
        effort: str = "high",
        commands: Sequence[list[str]] = (),
    ) -> WorkspaceTurnResult:
        """Writes the files the prompt asks for, for real. The test runs it reports are only shown, not made:
        whoever wants to know runs the tests, as with the real CLIs."""
        root = Path(cwd)
        kind, node, attempt = find_work(prompt) or ("build", "part", 1)
        asked = find_files(prompt) or owned_globs
        feat = any("quiet" in glob for glob in asked) or (root / "quiet_hours").is_dir()
        script, thought, summary = mock_project.work(kind, node, attempt, self.part, feat)
        files = _chosen(script, asked, node, root)
        rng = random.Random(f"{self.seed}:{self.agent_id.value}:{kind}:{node}:{attempt}")
        test_run = short_command(" ".join(commands[0]).replace("\\", "/") if commands else "python -m pytest -q", root)
        result = WorkspaceTurnResult(agent=self.agent_id, ok=True, summary=summary)
        steps: list[tuple[str, dict, tuple[Path, str] | None]] = []

        def state(visual: AgentVisualState) -> None:
            steps.append(("agent_state", {"visual_state": visual, "summary": visual.value.lower()}, None))

        def did(activity: str, target: str, ok: bool | None, write: tuple[Path, str] | None = None) -> None:
            words = {"edit": "changed", "run": "ran", "read": "read"}[activity]
            steps.append(("node_tool_activity", {"summary": f"{words} {target}", "payload": {
                "kind": activity, "target": target, "ok": ok}}, write))

        def run(ok: bool) -> None:
            did("run", test_run, None)
            did("run", test_run, ok)
            result.commands_run.append(test_run)

        state(AgentVisualState.THINKING)
        steps.extend(("agent_stream_chunk", {"detail": piece}, None) for piece in textwrap.wrap(thought, 200))
        attacking = kind in ("attack", "duel_attack")
        for path in _to_read(prompt, asked, root, files if attacking else {}):
            did("read", path, True)
        state(AgentVisualState.ATTACKING if attacking else AgentVisualState.DRAFTING)
        for i, (path, text) in enumerate(files.items()):
            for piece in [text] if (root / path).exists() else _growing(text):
                did("edit", path, True, (root / path, piece))
            if kind == "build" and i == 0 and len(files) > 1:
                run(False)  # the tests come first, and there is nothing yet that could pass them
        if not attacking:
            run(True)
        steps.extend(("agent_stream_chunk", {"detail": piece}, None) for piece in textwrap.wrap(summary, 200))
        state(AgentVisualState.DONE)

        started = asyncio.get_running_loop().time()
        async for event_type, fields, write in self._paced(kind, steps, rng):
            if write:
                path, text = write
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8", newline="\n")
            await on_event(ArenaEvent(timestamp_ms=0, event_type=event_type, agent=self.agent_id, **fields))
        result.files_touched = list(files)
        result.duration_ms = max(1, round((asyncio.get_running_loop().time() - started) * 1000))
        return result

    def _PlanDraft(self, prompt, rng):
        work = find_work(prompt)
        feat = (work and work[1] == "feat") or re.search(r"\bexisting (?:\w+ )?repositor", prompt, re.I)
        plan = mock_project.FEAT_PLAN if feat else mock_project.PLAN
        return plan.model_copy(deep=True), [plan.summary, *(f"{p.title}: {p.blurb}" for p in plan.parts)]

    # One method per response model, named after it. Each returns (answer, text to stream while writing).

    def _BriefReading(self, prompt, rng):
        return BriefReading(**READING), []

    def _DivergeResponse(self, prompt, rng):
        mine = [name for name, c in CONCEPTS.items() if c["author"] == self.part]
        answer = DivergeResponse(
            landscape_notes=LANDSCAPE[self.part], rejected_ideas=REJECTED[self.part],
            concepts=[_draft(name) for name in mine], directive_compliance=_directives(prompt),
        )
        readable = [LANDSCAPE[self.part], "Rejected: " + REJECTED[self.part][0]]
        readable += [c.demo_moment for c in answer.concepts]
        return answer, readable

    def _RedTeamResponse(self, prompt, rng):
        attacks = []
        for slot, name in _concepts_in(prompt).items():
            if canned := ATTACKS.get((self.part, name)):
                severity, tag, argument, fix, evidence, _, _ = canned
            else:
                severity, tag, evidence = "MAJOR", "SHALLOW_SPINE", []
                argument = f"Concept {slot} names a benefit but no mechanism that would be hard to copy."
                fix = "State the one component that is difficult to build and how it will be tested."
            attacks.append(AttackDraft(target_slot=slot, severity=severity, verdict_tag=tag,
                                       evidence_urls=evidence, killing_argument=argument, demanded_fix=fix))
        answer = RedTeamResponse(attacks=attacks, directive_compliance=_directives(prompt))
        return answer, [f"{a.target_slot} [{a.severity}] {a.killing_argument}" for a in attacks]

    def _MutateKillResponse(self, prompt, rng):
        own = _concepts_in(prompt)
        slots = list(own)
        killed = find_doomed_slot(prompt) or next((s for s in slots if own[s] in WEAK), slots[-1])
        survivor = next((s for s in slots if s != killed), killed)
        name = own[survivor] if own[survivor] in CONCEPTS else "Porch Light"
        concept = CONCEPTS[name]
        hits = [a for a in _attacks_in(prompt) if a[1] == survivor]
        mutations = [
            MutationStep(attack_id=attack_id, change=concept["mutations"].get(
                attacker, "Narrowed the claim to what can be demonstrated and added a test for it."))
            for attack_id, _, attacker, _ in hits
        ]
        worst = min(hits, key=lambda a: _SEVERITY[ATTACKS[a[2], a[3]][0]] if a[2] else 3, default=None)
        draft = _draft(
            name,
            one_liner=concept["mutated_one_liner"],
            hard_technical_spine=" ".join([concept["hard_technical_spine"], *(m.change for m in mutations)]),
        )
        reason = CONCEPTS[own[killed]]["kill_reason"] if own[killed] in CONCEPTS else (
            "It could not answer its strongest attack without becoming a different product.")
        answer = MutateKillResponse(
            killed_slot=killed, killed_reason=reason, survivor_slot=survivor, survivor=draft,
            mutations=mutations, most_useful_attack_id=worst[0] if worst else "",
            directive_compliance=_directives(prompt),
        )
        return answer, ["Cutting one: " + reason, *(m.change for m in mutations)]

    def _CrossExamResponse(self, prompt, rng):
        rulings = []
        for attack_id, _, attacker, target in _attacks_in(prompt):
            canned = ATTACKS.get((attacker, target))
            ruling, reasoning = canned[5:7] if canned else (
                "OVERRULED", "The attack asserts a gap but offers no exhibit that shows it.")
            exhibit = canned[4][0] if canned and canned[4] else ""
            rulings.append(RulingDraft(attack_id=attack_id, ruling=ruling, reasoning=reasoning,
                                       exhibit_url=exhibit))
        answer = CrossExamResponse(rulings=rulings, directive_compliance=_directives(prompt))
        return answer, [f"{r.attack_id} {r.ruling}: {r.reasoning}" for r in rulings]

    def _FinalsVoteResponse(self, prompt, rng):
        field = _concepts_in(prompt)
        order = PREFERENCES[self.part]
        ranked = sorted(field, key=lambda s: order.index(field[s]) if field[s] in order else len(order))
        scores = []
        for slot, name in field.items():
            base = CONCEPTS[name]["scores"] if name in CONCEPTS else (5, 5, 5, 5)
            originality, utility, spine, focus = (min(10, max(1, v + rng.choice((-1, 0, 0)))) for v in base)
            scores.append(SlotScores(slot=slot, originality=originality, utility=utility, spine=spine,
                                     focus=focus))
        best = CONCEPTS.get(field[ranked[0]]) or CONCEPTS["Porch Light"]
        first, second, third = (ranked + [""])[:3]
        rationale = RATIONALE[self.part].format(name=field[first] or first, strength=best["strength"])
        answer = FinalsVoteResponse(
            first_place_slot=first, second_place_slot=second, third_place_slot=third, scores=scores,
            decisive_rationale=rationale, must_fix_before_build=best["flaw"],
            directive_compliance=_directives(prompt),
        )
        return answer, [rationale, "Must fix: " + best["flaw"]]

    def _ChampionSynthesisResponse(self, prompt, rng):
        # The champion's section comes first in a synthesis prompt.
        name = next((n for n in _concepts_in(prompt).values() if n), None)
        if not name:
            name = min((n for n in CONCEPTS if n in prompt), key=prompt.find, default="Porch Light")
        answer = _blueprint(name, _directives(prompt))
        return answer, [answer.executive_pitch, answer.why_it_won]

    def _PlainSummary(self, prompt, rng):
        name = min((n for n in CONCEPTS if n in prompt), key=prompt.find, default="Porch Light")
        c = CONCEPTS[name]
        plain = c.get("plain") or {
            "what_it_is": c["mutated_one_liner"], "example": c["demo_moment"],
            "steps": [f"{line[0].upper()}{line[1:]}." for line in c["flow"].split(" -> ")],
            "covers": [c["novelty_bet"]], "leaves_out": [], "first_version": c["milestones"][0], "doubt": c["flaw"],
        }  # fmt: skip
        return PlainSummary(**plain), [plain["what_it_is"]]


def _blueprint(name: str, directives: list[str]) -> ChampionSynthesisResponse:
    c = CONCEPTS[name]
    fixes = [(a, v) for (a, target), v in ATTACKS.items() if target == name]
    bullets = "\n".join
    modules = bullets(f"### `{module}`\n{job}\n" for module, job in c["modules"])
    architecture = f"""# {name}: architecture

## Who it is for
{c["audience"]}

## The one claim to protect
{c["mutated_one_liner"]}

## Stack
{c["stack"]}. Keep it this small: no accounts and no server you have to look after.

## Data flow
```
{c["flow"]}
```

## Components
{modules}
## The hard part
{c["hard_technical_spine"]}

This is the piece to build first. If it cannot be made to work, nothing else is worth building.

## Objections from the debate, turned into requirements
{bullets(f"- **{v[0]} / {v[1]}**: {v[2]}{chr(10)}  - Requirement: {v[3]} {c['mutations'].get(a, '')}" for a, v in fixes)}

## Failure behaviour
- When something goes wrong it says what happened and what to do next, in plain words.
- If one person does nothing, nothing bad happens and nobody is told.
- When it does not know, it says so. It never guesses about people.

## Deliberately not in version one
- Accounts, statistics or anything that counts how often people talk.
- Settings beyond what the steps below need.
- Any feature whose only job is to look impressive in a screenshot.
"""
    build = f"""You are building **{name}**: {c["mutated_one_liner"]}

## Context
Users: {c["audience"]}
The problem: {c["why_existing_tools_fail"]}
The moment that has to work: {c["demo_moment"]}

## Stack
{c["stack"]}. Add no dependency you can replace with twenty lines of your own.

## Build these components
{bullets(f"{i}. `{module}`: {job}" for i, (module, job) in enumerate(c["modules"], 1))}

## Data flow
```
{c["flow"]}
```

## Milestones, in order
{bullets(f"- [ ] **M{i}.** {m}" for i, m in enumerate(c["milestones"], 1))}

Do not start a milestone until the previous one is demonstrably working on a real example.

## Acceptance tests
Write each of these as an automated test before the code that satisfies it.
{bullets(f"- [ ] {t}" for t in c["tests"])}

## Working rules
- Test first. Watch every test fail for the right reason before making it pass.
- Keep each component usable from a plain function call, with no UI needed to exercise it.
- When a case is not supported, say so clearly instead of failing silently.
- Try every milestone with two real people before starting the next one.

## Known risk to resolve early
{c["flaw"]}

## Definition of done
Two people who have never seen it reach the moment described above on their first evening, without
help and without reading instructions. Every acceptance test passes on a fresh phone.
"""
    return ChampionSynthesisResponse(
        codename=name,
        tagline=c["mutated_one_liner"],
        executive_pitch=f"{c['demo_moment']} {c['novelty_bet']}",
        why_it_won=f"It won because {c['strength']}. It was attacked {len(fixes)} times and changed its "
                   f"design in answer, keeping the claim that matters. {c['day_30_retention_hook']}",
        architecture_markdown=architecture,
        build_prompt_markdown=build,
        sources=c["cited_existing_tools"],
        directives_honored=directives,
    )
