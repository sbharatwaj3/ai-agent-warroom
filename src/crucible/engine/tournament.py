"""The rules of the tournament, round by round."""

from __future__ import annotations

import asyncio
import logging
import random
from functools import partial
from itertools import count
from pathlib import Path
from typing import Any

from crucible.contracts import (
    AGENT_NAMES,
    GREEK_SLOTS,
    MODE_RULES,
    MUTATION_HEAL,
    OVERRULED_HEAL,
    SUSTAINED_DAMAGE,
    AgentId,
    AgentProvider,
    AgentVisualState,
    ArenaEvent,
    AttackRecord,
    BriefReading,
    ChampionBlueprint,
    ChampionSynthesisResponse,
    ConceptPitch,
    CrossExamResponse,
    DivergeResponse,
    EventType,
    FinalsVoteResponse,
    IdeationBrief,
    MutateKillResponse,
    PromptCompiler,
    RankedBallot,
    RedTeamResponse,
    RoundKind,
    RuleCode,
    UserDirective,
)

from . import answers, scoring
from .explain import explain
from .exports import RunResult, blueprint_from_pitch, write_files
from .session import Ask, LiveSession, Unplayable
from .steering import cancel_and_wait
from .store import Store, default_runs_dir

log = logging.getLogger(__name__)
ASSEMBLED = "so it is assembled from the champion's own pitch"


class CrucibleEngine(LiveSession):
    def __init__(
        self,
        brief: IdeationBrief,
        providers: dict[AgentId, AgentProvider],
        compiler: PromptCompiler,
        *,
        store: Store | None = None,
        runs_dir: Path | None = None,
        mock: bool = False,
        seed: int | None = None,
        reveal_pause: float = 0.35,
        read_brief: bool = False,
        plain_words: bool = False,
    ) -> None:
        """Without a store the run is kept in memory only; the exported files are written either way."""
        super().__init__(brief, providers, store or Store(Path(":memory:")), mock=mock)
        self.rules = MODE_RULES[brief.mode]
        self.compiler = compiler
        self.runs_dir = runs_dir or default_runs_dir()
        self.reveal_pause = reveal_pause
        self.read_brief = read_brief
        self.plain_words = plain_words
        self.attacks: list[AttackRecord] = []
        self._rng = random.Random(seed)
        self._answered: dict[str, tuple[str, list[str]]] = {}  # survivor -> most useful attack, all answered

    # ------------------------------------------------------------ the tournament

    async def _play(self) -> None:
        reading = asyncio.create_task(self._read_brief()) if self.read_brief else None
        try:
            await self._rounds()
        finally:
            if reading:
                await cancel_and_wait(reading)

    async def _read_brief(self) -> None:
        """One quick call, beside round 1 and never in its way: how a model read the prompt, for the viewer."""
        reader = self.agents[0]

        async def ignore(_event: ArenaEvent) -> None: ...

        try:
            reading = await self.providers[reader].invoke_structured(
                prompt=self.compiler.read_brief(self.brief), response_model=BriefReading, web_research=False,
                effort="low", timeout_seconds=90, on_event=ignore,
            )
        except Exception as error:  # nice to have: without it the screen shows the user's own words only
            log.warning("the prompt could not be read back: %s", error)
            return
        if self._kind is RoundKind.DIVERGE:  # later it would interrupt the debate
            self._emit("brief_read", agent=reader, summary=reading.ask, payload=reading.model_dump())

    async def _rounds(self) -> None:
        await self._diverge()
        await self._red_team()
        await self._mutate_or_kill()
        if self.rules.cross_exam:
            await self._cross_exam()
        ballots = await self._finals()
        tally = await self._crown(ballots)
        await self._synthesis(ballots, tally)

    async def _diverge(self) -> None:
        def asks(directives: list[UserDirective]) -> dict[AgentId, Ask]:
            clones = {a.family for a in self.agents if a.seat > 1}
            return {
                agent: Ask(
                    self.compiler.diverge(self.brief, directives, agent.seat if agent.family in clones else 0),
                    DivergeResponse,
                    read=lambda answer: answer,
                )
                for agent in self.agents
            }

        pitched = await self._round(RoundKind.DIVERGE, asks)
        if len(pitched) < 2:
            who = AGENT_NAMES[next(iter(pitched))] if pitched else "nobody"
            reasons = " ".join(f"{AGENT_NAMES[agent]}: {why}." for agent, why in self._failures.items())
            raise Unplayable(
                f"A debate needs at least two models with ideas, and {who} answered round 1. {reasons} "
                "Run `warroom doctor` to find the fix, then try again."
            )
        drafts = [(agent, draft) for agent, answer in pitched.items() for draft in answer.concepts]
        self._rng.shuffle(drafts)
        for slot, (agent, draft) in zip(GREEK_SLOTS, drafts, strict=False):
            self.concepts.append(ConceptPitch(**draft.model_dump(), slot_id=slot, author=agent))
        for concept in self.concepts:
            await self._reveal(
                "pitch_submitted", concept, concept.one_liner, demo_moment=concept.demo_moment
            )

    async def _red_team(self) -> None:
        def asks(directives: list[UserDirective]) -> dict[AgentId, Ask]:
            turns = {}
            for agent in self.agents:
                targets = [c for c in self.concepts if c.author != agent]
                prompt = self.compiler.red_team(self.brief, directives, _masked(targets))
                read = partial(answers.read_attacks, targets={c.slot_id for c in targets})
                turns[agent] = Ask(prompt, RedTeamResponse, read)
            return turns

        landed = await self._round(RoundKind.RED_TEAM, asks)
        self.attacks = [
            AttackRecord(**draft.model_dump(), attacker=agent) for agent, hits in landed.items() for draft in hits
        ]
        self._rng.shuffle(self.attacks)  # so that neither an id nor its place hints at the attacker
        for number, attack in enumerate(self.attacks, start=1):
            attack.attack_id = f"A{number}"
            target = self._concept(attack.target_slot)
            before = target.integrity
            self._change_integrity(target, -self.rules.damage(attack.severity))
            shown = {"attack_id", "severity", "verdict_tag", "killing_argument", "demanded_fix", "evidence_urls"}
            self._emit(
                "attack_beam",
                agent=attack.attacker,
                target_slot=attack.target_slot,
                summary=attack.killing_argument,
                payload=attack.model_dump(include=shown)
                | {"integrity_before": before, "integrity_after": target.integrity},
            )
            await self._pause()

    async def _mutate_or_kill(self) -> None:
        pairs = {agent: [c for c in self.concepts if c.author == agent] for agent in self.agents}
        pairs = {agent: pair for agent, pair in pairs.items() if pair}
        doomed = {agent: self._sudden_death(pair) for agent, pair in pairs.items()}

        def asks(directives: list[UserDirective]) -> dict[AgentId, Ask]:
            turns = {}
            for agent, pair in pairs.items():
                slots = {c.slot_id for c in pair}
                hits = [a for a in self.attacks if a.target_slot in slots]
                self._rng.shuffle(hits)
                prompt = self.compiler.mutate_or_kill(
                    self.brief, directives, _masked(pair), _masked_attacks(hits), doomed[agent]
                )
                read = partial(answers.read_verdict, own=slots, must_kill=doomed[agent])
                turns[agent] = Ask(prompt, MutateKillResponse, read)
            return turns

        verdicts = await self._round(RoundKind.MUTATE_OR_KILL, asks)
        for agent, pair in pairs.items():
            if agent in verdicts:
                self._apply_verdict(verdicts[agent])
            else:
                dead = next((c for c in pair if c.slot_id == doomed[agent]), None) or answers.weakest(pair)
                blow = scoring.killing_attack(dead.slot_id, self.attacks)
                # Worded like any other kill: "its author failed" next to a named failure would unmask it.
                dead.killed_reason = f"No answer to this: {blow.killing_argument}" if blow else "Too weak to go on."
                dead.alive = False
                self._keep_as_pitched(next(c for c in pair if c is not dead))
        # All kills, then all survivors: taking them pair by pair would show which two share an author.
        for concept in self.concepts:
            if not concept.alive:
                await self._reveal("concept_killed", concept, concept.killed_reason, reason=concept.killed_reason)
        for concept in self._finalists():
            await self._reveal(
                "concept_mutated", concept, concept.one_liner, mutation_log=list(concept.mutation_log)
            )

    def _sudden_death(self, pair: list[ConceptPitch]) -> str | None:
        weakest = answers.weakest(pair)
        return weakest.slot_id if self.rules.sudden_death and weakest.integrity == 0 else None

    def _apply_verdict(self, verdict: MutateKillResponse) -> None:
        dead, survivor = self._concept(verdict.killed_slot), self._concept(verdict.survivor_slot)
        dead.alive, dead.killed_reason = False, verdict.killed_reason
        for field, value in verdict.survivor.model_dump().items():
            setattr(survivor, field, value)
        survivor.mutation_log = [f"{step.attack_id}: {step.change}" for step in verdict.mutations]
        self._change_integrity(survivor, MUTATION_HEAL)
        self._answered[survivor.slot_id] = (
            verdict.most_useful_attack_id.strip().upper(),
            [step.attack_id.strip().upper() for step in verdict.mutations],
        )

    def _keep_as_pitched(self, survivor: ConceptPitch) -> None:
        """Same shape as a real mutation, so the survivor does not stand out next to its author's failure."""
        blow = scoring.killing_attack(survivor.slot_id, self.attacks)
        note = f"{blow.attack_id}: kept as pitched, with this objection open." if blow else "Kept as pitched."
        survivor.mutation_log = [note]
        self._change_integrity(survivor, MUTATION_HEAL)

    async def _cross_exam(self) -> None:
        authors = {c.slot_id: c.author for c in self._finalists()}
        dockets = {
            judge: [
                a for a in self.attacks if a.target_slot in authors and judge not in (a.attacker, authors[a.target_slot])
            ]
            for judge in self.agents
        }
        dockets = {judge: docket for judge, docket in dockets.items() if docket}
        if not dockets:  # with two debaters nobody is neutral
            return

        def asks(directives: list[UserDirective]) -> dict[AgentId, Ask]:
            turns = {}
            for judge, docket in dockets.items():
                slots = {a.target_slot for a in docket}
                accused = _masked([c for c in self._finalists() if c.slot_id in slots])
                prompt = self.compiler.cross_exam(self.brief, directives, accused, _masked_attacks(docket))
                read = partial(answers.read_rulings, attack_ids={a.attack_id for a in docket})
                turns[judge] = Ask(prompt, CrossExamResponse, read)
            return turns

        judged = await self._round(RoundKind.CROSS_EXAM, asks)
        rulings = {r.attack_id: (judge, r) for judge, drafts in judged.items() for r in drafts}
        for attack in sorted(self.attacks, key=lambda a: a.target_slot):
            if attack.attack_id not in rulings:
                continue
            judge, ruling = rulings[attack.attack_id]
            attack.tribunal_ruling, attack.ruling_reason = ruling.ruling, ruling.reasoning
            target = self._concept(attack.target_slot)
            self._change_integrity(target, -SUSTAINED_DAMAGE if ruling.ruling == "SUSTAINED" else OVERRULED_HEAL)
            self._emit(
                "tribunal_ruling",
                agent=judge,
                target_slot=attack.target_slot,
                summary=f"{ruling.ruling}: {ruling.reasoning}",
                payload=ruling.model_dump()
                | {
                    "verdict_tag": attack.verdict_tag,
                    "killing_argument": attack.killing_argument,
                    "prosecutor": attack.attacker.value,
                    "integrity_after": target.integrity,
                },
            )
            await self._pause()

    async def _finals(self) -> list[RankedBallot]:
        finalists = self._finalists()
        self._rng.shuffle(finalists)
        for number, concept in enumerate(finalists, start=1):
            concept.finalist_label = f"FINALIST-{number}"
        labels = {c.slot_id: c.finalist_label for c in finalists}
        # Copies go by their label everywhere, so an earlier round's slot cannot be recognised.
        masked = [c.model_copy(update={"slot_id": c.finalist_label}) for c in _masked(finalists)]
        attacks = [
            a.model_copy(update={"target_slot": labels[a.target_slot]})
            for a in _masked_attacks(self.attacks)
            if a.target_slot in labels
        ]

        def asks(directives: list[UserDirective]) -> dict[AgentId, Ask]:
            self._emit("finalists_masked", summary="Finalists reshuffled", payload={"labels": labels})
            prompt = self.compiler.blind_finals(self.brief, directives, masked, attacks)
            names = list(labels.values())
            read = partial(answers.read_ballot, labels=names)
            salvage = partial(answers.salvage_ballot, labels=names, weights=self.rules.weights)
            return {agent: Ask(prompt, FinalsVoteResponse, read, salvage) for agent in self.agents}

        cast = await self._round(RoundKind.BLIND_FINALS, asks)
        slots = {label: slot for slot, label in labels.items()}
        codenames = {c.finalist_label: c.codename for c in finalists}
        ballots = []
        for voter, ballot in cast.items():
            ballots.append(answers.unmask_ballot(ballot, voter, slots, codenames))
            ranking = scoring.ranking(ballots[-1])
            self._emit(
                "vote_cast",
                agent=voter,
                summary=" > ".join(self._concept(slot).codename for slot in ranking),
                payload={
                    "ranking": ranking,
                    "scores": ballots[-1].axis_scores,
                    "rationale": ballots[-1].decisive_rationale,
                },
            )
            await self._pause()
        return ballots

    async def _crown(self, ballots: list[RankedBallot]) -> scoring.Tally:
        authors = {c.slot_id: c.author for c in self._finalists()}
        tally = scoring.tally(ballots, authors, self.attacks, self.rules.weights)
        champion = self._concept(tally.order[0])
        payload = {"codename": champion.codename, "tally": tally.points, "decided_by": tally.decided_by}
        summary = f"{champion.codename} wins on {tally.decided_by}"
        self._emit("champion_crowned", target_slot=champion.slot_id, summary=summary, payload=payload)
        await self._pause()
        return tally

    async def _synthesis(self, ballots: list[RankedBallot], tally: scoring.Tally) -> None:
        champion, *runners_up = [self._concept(slot) for slot in tally.order]
        writers = list(dict.fromkeys([champion.author, *(c.author for c in runners_up), *self.agents]))

        async def work(directives: list[UserDirective], attempt: asyncio.Event) -> tuple[AgentId | None, Any]:
            self._failures.clear()
            hits = [a for a in self.attacks if a.target_slot == champion.slot_id]
            anonymous = [b.model_copy(update={"voter": None}) for b in ballots]
            # Finalist labels are over: from here on everything is named by its Greek slot again.
            shown = [c.model_copy(update={"finalist_label": None}) for c in _masked([champion, *runners_up])]
            try:
                prompt = self.compiler.synthesis(
                    self.brief, directives, shown[0], _masked_attacks(hits), anonymous, shown[1:]
                )
            except Exception as error:
                log.exception("the synthesis prompt could not be built")
                self._warn(f"The blueprint prompt could not be built ({type(error).__name__}), {ASSEMBLED}.")
                return None, None
            ask = Ask(prompt, ChampionSynthesisResponse, read=lambda answer: answer)
            for writer in writers:
                if answer := await self._turn(writer, RoundKind.SYNTHESIS, ask, attempt):
                    return writer, await self._explained(champion, directives, writer, answer)
                if attempt.is_set():
                    break
                last = writer == writers[-1]
                then = ASSEMBLED if last else "so the next one takes over"
                self._warn(f"{'The last model' if last else 'A model'} could not write the blueprint, {then}.")
            return None, None

        announce = partial(self._announce_round, RoundKind.SYNTHESIS)
        writer, answer = await self._steering.play(announce, work, last_round=True)
        if answer:
            written = answer
        else:
            written = blueprint_from_pitch(champion, self.brief, self._steering.directives, self.attacks)
        self._finish(champion, ballots, tally, writer, written | {"codename": champion.codename})

    async def _explained(
        self, champion: ConceptPitch, directives: list[UserDirective], writer: AgentId, answer: ChampionSynthesisResponse
    ) -> dict[str, Any]:
        """The written part of the blueprint, with its plain version if somebody manages one."""
        written = answer.model_dump()
        if self.plain_words:
            plan = ChampionBlueprint(
                champion_slot=champion.slot_id, origin_agent=champion.author, **written | {"codename": champion.codename}
            )
            plain = await explain(self.providers, self.compiler, self.brief, directives, plan, writer)
            written["plain"] = plain and plain.model_dump()
        return written

    def _finish(
        self,
        champion: ConceptPitch,
        ballots: list[RankedBallot],
        tally: scoring.Tally,
        writer: AgentId | None,
        written: dict[str, Any],
    ) -> None:
        """Unmask, save and export. No awaits: nothing can come between the record and its files."""
        useful, answered = self._answered.get(champion.slot_id, ("", []))
        saving = scoring.saving_attack(champion.slot_id, useful, answered, self.attacks)
        blueprint = ChampionBlueprint(
            champion_slot=champion.slot_id,
            origin_agent=champion.author,
            saving_critic_agent=scoring.saving_critic(champion.slot_id, useful, answered, self.attacks),
            **written,
        )
        problem: OSError | None = None
        folder = ""
        try:
            folder = str(self._new_folder())
        except OSError as error:
            problem = error
        self.result = RunResult(
            run_id=self._run_id,
            brief=self.brief,
            mock=self.mock,
            agents=self.agents,
            models=dict(self.models),
            started_at=self._started_at,
            duration_ms=self._stream.now_ms(),
            concepts=self.concepts,
            attacks=self.attacks,
            ballots=ballots,
            tally=tally,
            directives=list(self._steering.directives),
            saving_attack_id=saving.attack_id if saving else None,
            written_by=writer,
            blueprint=blueprint,
            export_dir=folder,
        )
        self._emit("rule_triggered", rule=RuleCode.IDENTITY_UNMASK, summary="Masks off")
        graveyard = [
            {"slot": c.slot_id, "codename": c.codename, "author": c.author.value, "reason": c.killed_reason}
            for c in self.concepts
            if not c.alive
        ]
        self._emit(
            "champion_unmasked",
            agent=champion.author,
            target_slot=champion.slot_id,
            summary=f"{champion.codename} is by {AGENT_NAMES[champion.author]}",
            payload={
                "blueprint": blueprint.model_dump(mode="json"),
                "authors": {c.slot_id: c.author.value for c in self.concepts},
                "tally": tally.points,
                "graveyard": graveyard,
                "export_dir": folder,
                "saving_attack_id": self.result.saving_attack_id,
            },
        )
        for agent in self.agents:
            self._emit("agent_state", agent=agent, visual_state=AgentVisualState.DONE)
        for agent, reason in self._failures.items():
            self._warn(f"{AGENT_NAMES[agent]} could not write the blueprint: {reason}", agent=agent)
        unsaved = self._end("completed")
        if folder:
            try:  # from memory, so the files exist even when the history is broken
                write_files(self.result, self._stream.events, Path(folder))
            except OSError as error:
                problem = error
        if problem:
            self._warn(f"Could not write the files ({problem}). Try: warroom export {self._run_id} --out <folder>")
        if unsaved:
            self._warn(f"This run could not be saved to the history ({unsaved}), so it cannot be replayed.")
        done = {"export_dir": folder, "duration_ms": self.result.duration_ms}
        self._emit("run_completed", summary=f"Saved to {folder}" if folder else "Finished", payload=done)

    def _warn(self, summary: str, agent: AgentId | None = None) -> None:
        self._emit("run_error", agent=agent, summary=summary, payload={"fatal": False})

    async def _reveal(self, event_type: EventType, concept: ConceptPitch, summary: str, **extra: Any) -> None:
        shown = {"codename": concept.codename, "one_liner": concept.one_liner, "integrity": concept.integrity}
        self._emit(event_type, target_slot=concept.slot_id, summary=summary, payload=shown | extra)
        await self._pause()

    async def _pause(self) -> None:
        await asyncio.sleep(self.reveal_pause)

    def _concept(self, slot: str) -> ConceptPitch:
        return next(c for c in self.concepts if c.slot_id == slot)

    def _finalists(self) -> list[ConceptPitch]:
        return [c for c in self.concepts if c.alive]

    def _change_integrity(self, concept: ConceptPitch, by: int) -> None:
        concept.integrity = min(100, max(0, concept.integrity + by))

    def _new_folder(self) -> Path:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        for number in count(1):
            folder = self.runs_dir / (self._run_id if number == 1 else f"{self._run_id}-{number}")
            try:
                folder.mkdir()
                return folder
            except FileExistsError:
                continue
        raise AssertionError("unreachable")


def _masked(concepts: list[ConceptPitch]) -> list[ConceptPitch]:
    return [c.model_copy(update={"author": None}) for c in concepts]


def _masked_attacks(attacks: list[AttackRecord]) -> list[AttackRecord]:
    return [a.model_copy(update={"attacker": None}) for a in attacks]
