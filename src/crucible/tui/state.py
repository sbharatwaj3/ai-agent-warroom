"""Everything the interface knows, built only from ArenaEvents. No Textual here.

Facts change the moment an event arrives. *Showing* them takes time, so each dramatic event also gets a
`Cue`: the moment its scene starts. A burst of attacks becomes a queue of cues, and every drawing is a
pure function of (state, now), which is what makes a frozen capture or a mode switch exact.
"""

from __future__ import annotations

import re
import unicodedata
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import TYPE_CHECKING

from crucible.contracts import (
    FAMILIES,
    GREEK_SLOTS,
    TAG_WORDS,
    AgentId,
    AgentVisualState,
    ArenaEvent,
    ArenaMode,
    RoundKind,
    RuleCode,
)

if TYPE_CHECKING:
    from .build_state import BuildState

TRAVEL = 0.55  # seconds a beam needs to reach its card
DRAIN = 0.8  # seconds an integrity bar takes to settle
KILL_TIME = 1.9  # seconds from the strike to the grave
LONGEST_LAG = 45.0  # the further staging falls behind, the faster it plays
SLOTS = "".join(GREEK_SLOTS)
SCENE = {"pitch": 0.6, "attack": 2.6, "kill": 3.0, "mutate": 3.4, "ruling": 3.4, "vote": 2.6, "crown": 4.0}
STRUCK = 1.3  # seconds an old pitch stays, crossed out, before its successor is typed
TYPING = 110  # characters per second
ON_STAGE = 4.0  # how long a scene keeps its actor in the light when nothing follows


@lru_cache(maxsize=4096)
def clean(text: str) -> str:
    """One line of printable text: whitespace collapsed, control and direction characters gone."""
    flat = " ".join(unicodedata.normalize("NFC", text).split())
    return "".join(c for c in flat if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co"))


def tag_words(code: str) -> str:
    return TAG_WORDS.get(code, code.replace("_", " ").lower())


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


@dataclass(slots=True)
class Cue:
    at: float


@dataclass(slots=True)
class Search:
    agent: AgentId
    text: str
    kind: str
    at: float


@dataclass(slots=True)
class Agent:
    id: AgentId
    state: AgentVisualState = AgentVisualState.IDLE
    since: float = 0.0
    was_working: bool = False
    line: str = ""
    kind: str = "status"  # what `line` is: status, search or stream
    look_up: Search | None = None  # the search behind `line` when kind is search
    model: str = ""  # its version, such as "Opus 5.6"
    raw: str = ""

    @property
    def working(self) -> bool:
        return self.state not in (AgentVisualState.IDLE, AgentVisualState.DONE, AgentVisualState.ERROR)

    def energy(self, now: float) -> float:
        """0 idle .. 1 working, eased over the change."""
        k = ease((now - self.since) / 1.2)
        return (1 - k) * self.was_working + k * self.working


@dataclass(slots=True)
class Hit:
    cue: Cue
    id: str
    agent: AgentId | None
    slot: str
    severity: str
    tag: str
    argument: str
    fix: str
    urls: list[str]
    before: int
    after: int

    @property
    def at(self) -> float:
        return self.cue.at

    @property
    def lands(self) -> float:
        return self.cue.at + TRAVEL


@dataclass(slots=True)
class RulingShown:
    cue: Cue
    slot: str
    ruling: str
    reason: str
    exhibit: str
    examiner: AgentId | None
    prosecutor: AgentId | None
    tag: str
    argument: str
    delta: int  # what it did to the integrity

    @property
    def at(self) -> float:
        return self.cue.at


@dataclass(slots=True)
class Change:
    """One line of a mutation log. A rejected one means the author disputed the attack instead."""

    attack_id: str | None
    text: str
    rejected: bool

    @classmethod
    def parse(cls, line: str) -> Change:
        attack_id, text = re.match(r"(?:(A\d+):\s*)?(.*)", clean(line)).groups()
        rejected = text.lower().startswith("rejected:")
        return cls(attack_id, text[9:].strip() if rejected else text, rejected)

    @property
    def words(self) -> str:
        return f"Disputed: {self.text}" if self.rejected else self.text


@dataclass(slots=True)
class Level:
    cue: Cue
    delay: float
    value: int


@dataclass(slots=True)
class Concept:
    slot: str
    codename: str
    one_liner: str
    demo: str
    born: Cue
    integrity: int
    levels: list[Level]
    alive: bool = True
    reason: str = ""
    killed: Cue | None = None
    mutated: Cue | None = None
    old_name: str = ""
    before: str = ""  # the pitch it had before it was rebuilt
    gained: int = 0
    changes: list[Change] = field(default_factory=list)

    def called(self, now: float) -> str:
        """Its name as shown at `now`: a new one arrives with the scene that explains it."""
        return self.old_name if self.mutated and now < self.mutated.at else self.codename

    @property
    def amendment(self) -> str:
        """The one change worth a line: what it did, rather than what it argued about."""
        done = [c for c in self.changes if not c.rejected] or self.changes
        return done[0].words if done else ""

    @property
    def killed_at(self) -> float | None:
        return self.killed.at if self.killed else None

    def pitch(self, now: float) -> tuple[str, bool, int]:
        """(one-liner on show, crossed out?, characters already typed)."""
        if not self.mutated or self.before == self.one_liner:
            return self.one_liner, False, len(self.one_liner)
        age = now - self.mutated.at
        if age < STRUCK:
            return self.before, age >= 0, len(self.before)
        return self.one_liner, False, int((age - STRUCK) * TYPING)

    def rebuilding(self, now: float) -> bool:
        """Its mutation is the scene on stage."""
        return self.mutated is not None and 0 <= now - self.mutated.at < SCENE["mutate"]

    def level(self, now: float) -> float:
        """Integrity as shown at `now`: each change eases in once its scene reaches the card."""
        shown = float(self.levels[0].value)
        for lv in self.levels[1:]:
            start = lv.cue.at + lv.delay
            if now <= start:
                break
            shown += (lv.value - shown) * ease((now - start) / DRAIN)
        return shown

    def dying(self, now: float) -> float:
        """0 alive .. 1 gone."""
        return 0.0 if not self.killed else min(1.0, max(0.0, (now - self.killed.at) / KILL_TIME))

    def fallen(self, now: float) -> bool:
        return self.dying(now) >= 1.0


@dataclass(slots=True)
class Ballot:
    cue: Cue
    voter: AgentId
    ranking: list[str]
    rationale: str


@dataclass(slots=True)
class Rule:
    label: str
    at: float
    round_kind: RoundKind | None


@dataclass(slots=True)
class Directive:
    text: str
    hard: bool
    at: float


def reading_time(kind: str, words: str) -> float:
    """How long a scene stays: long enough to read most of its words, within reason."""
    return min(7.0, max(SCENE[kind], len(words) / 45))


def _grow(old: str, new: str, limit: int) -> str:
    """Add a chunk to a text; some providers send the whole text so far, some send pieces of it."""
    if not old or new.startswith(old):
        return new
    gap = "" if old[-1].isspace() or new[0].isspace() else " "  # chunks end between words, stripped
    return (old + gap + new)[-limit:]


class ArenaState:
    def __init__(self) -> None:
        self.topic = ""
        self.mock = False
        self.brief: dict = {}  # everything the user filled in
        self.reading: dict | None = None  # how one model read it
        self.reader: AgentId | None = None
        self.read_at = 0.0
        self.began = 0.0
        self.restarted = False  # this round was started over by the viewer
        self.recorded_mode = ArenaMode.WARROOM  # whose rules the run was played by, whatever it is staged as
        self.agents = {a: Agent(a) for a in FAMILIES}
        self.round_kind: RoundKind | None = None
        self.round_index = 0
        self.round_title = ""
        self.round_at = 0.0
        self.rules: dict[RuleCode, Rule] = {}
        self.concepts: dict[str, Concept] = {}
        self.hits: list[Hit] = []
        self.rulings: list[RulingShown] = []
        self.votes: dict[AgentId, Ballot] = {}
        self.finalists: list[str] = []
        self.champion: str | None = None
        self.crowned: Cue | None = None
        self.tally: dict[str, int] = {}
        self.decided_by = ""
        self.unmasked: dict | None = None
        self.directives: dict[int, Directive] = {}
        self.searches: deque[Search] = deque(maxlen=60)
        self.draft = ""  # the blueprint as it is being written, by a writer nobody names
        self.draft_searches: list[Search] = []
        self._draft_hidden, self._draft_at = 0, 0.0
        self.round_ms = 0
        self.errors: list[str] = []
        self.fatal: str | None = None
        self.finished = False
        self.export_dir = ""
        self.run_id = ""
        self.last_ms = 0
        self.last_at = 0.0
        self.busy_until = 0.0
        self.build: BuildState | None = None  # the second act, once it has begun
        self._free_at = 0.0
        self._cues: list[Cue] = []
        self._cues_before_round = 0
        self._moments: list[tuple[Cue, float, str, object]] = []

    # --- reading ---------------------------------------------------------------------------------

    def graveyard(self) -> list[Concept]:
        return sorted((c for c in self.concepts.values() if not c.alive), key=lambda c: SLOTS.find(c.slot))

    def flying(self, now: float, tail: float = 1.2) -> list[Hit]:
        """Hits in the air or still throwing sparks."""
        return [h for h in self.hits if h.at <= now < h.lands + tail]

    def moment(self, now: float) -> tuple[str, object, float] | None:
        """The newest thing worth explaining: (kind, object, when it showed)."""
        return next(self.moments(now), None)

    def acting(self, now: float) -> tuple[AgentId, str, str] | None:
        """(agent, verb, slot) while that agent's scene is on stage."""
        kind, thing, at = self.moment(now) or ("", None, 0.0)
        if now - at > ON_STAGE:
            return None
        if kind == "hit" and thing.agent:
            return thing.agent, "attacking", thing.slot
        if kind == "ruling" and thing.examiner:
            return thing.examiner, "ruling on", thing.slot
        return (thing.voter, "voting", thing.ranking[0]) if kind == "vote" else None

    @property
    def writing(self) -> bool:
        """The champion is known and its blueprint is on its way."""
        return self.round_kind is RoundKind.SYNTHESIS and self.unmasked is None and not self.finished

    def draft_shown(self, now: float) -> str:
        """The draft with its newest chunk still arriving: chunks land in lumps, reading does not."""
        rate = max(45.0, self._draft_hidden / 2)
        hidden = max(0, self._draft_hidden - int((now - self._draft_at) * rate))
        return self.draft[: len(self.draft) - hidden]

    def reason(self) -> Ballot | None:
        """The ballot that best says why the champion won."""
        for_it = [b for b in self.votes.values() if self.champion in b.ranking]
        return min(for_it, key=lambda b: b.ranking.index(self.champion), default=None)

    def fix(self) -> tuple[Hit, Change | None] | None:
        """After the unmask: the attack that forced the champion to change, and its answer to it."""
        attack_id = (self.unmasked or {}).get("saving_attack_id")
        hit = next((h for h in self.hits if attack_id and h.id == attack_id), None)
        if not hit or hit.slot not in self.concepts:
            return None
        return hit, next((c for c in self.concepts[hit.slot].changes if c.attack_id == attack_id), None)

    def moments(self, now: float) -> Iterator[tuple[str, object, float]]:
        """Everything that has been staged, newest first."""
        for cue, delay, kind, thing in reversed(self._moments):
            if cue.at + delay <= now:
                yield kind, thing, cue.at + delay

    def next_slot(self, now: float) -> str | None:
        """Whose scene is waiting in the wings, if any."""
        return next((t.slot for cue, _, _, t in self._moments if cue.at > now and hasattr(t, "slot")), None)

    def last_ruling(self, now: float) -> RulingShown | None:
        return next((r for r in reversed(self.rulings) if r.at <= now), None)

    def hits_on(self, slot: str, now: float) -> list[Hit]:
        return [h for h in self.hits if h.slot == slot and h.lands <= now]

    def visible(self, now: float) -> list[Concept]:
        return sorted((c for c in self.concepts.values() if c.born.at <= now), key=lambda c: SLOTS.find(c.slot))

    def crowned_by(self, now: float) -> bool:
        return self.crowned is not None and self.crowned.at <= now

    def elapsed_ms(self, now: float, live: bool) -> int:
        running = live and not self.finished
        return self.last_ms + (int(max(0.0, now - self.last_at) * 1000) if running else 0)

    # --- writing ---------------------------------------------------------------------------------

    def apply(self, event: ArenaEvent, now: float | None = None) -> None:
        now = event.timestamp_ms / 1000 if now is None else now
        self.last_ms, self.last_at = event.timestamp_ms, now
        if event.event_type == "build_started":
            from .build_state import BuildState  # it draws on this module

            self.build = BuildState()
        if self.build:
            self.build.apply(event, now)
            if event.event_type not in ("run_error", "run_completed", "champion_unmasked"):
                return  # the second act keeps its own books
        if event.event_type != "hard_steer":  # its text already arrived as a user_directive
            getattr(self, f"_on_{event.event_type}")(event, event.payload, now)

    def _remember(self, kind: str, thing: object, cue: Cue, delay: float = 0.0) -> None:
        self._moments.append((cue, delay, kind, thing))

    def _cue(self, kind: str, now: float, words: str = "") -> Cue:
        at = max(now, self._free_at)
        length = reading_time(kind, words)
        self._free_at = at + length * max(0.1, 1 - (at - now) / LONGEST_LAG)
        self.busy_until = max(self.busy_until, at + length + 1.5)
        cue = Cue(at)
        self._cues.append(cue)
        return cue

    def _on_run_started(self, e: ArenaEvent, p: dict, now: float) -> None:
        ms = self.last_ms
        self.__init__()  # a replay that jumps back starts here: nothing of the old run may survive
        self.last_ms, self.last_at = ms, now
        self.run_id = p.get("run_id", "")
        self.topic, self.mock, self.recorded_mode = clean(p["topic"]), p["mock"], ArenaMode(p["mode"])
        versions = p.get("models", {})
        self.agents = {AgentId(a): Agent(AgentId(a), since=now, model=versions.get(a, "")) for a in p["agents"]}
        self.brief, self.began = p["brief"], now

    def _on_model_reported(self, e: ArenaEvent, p: dict, now: float) -> None:
        if agent := self._agent(e):
            agent.model = clean(p["model"])

    def _on_brief_read(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.reading, self.reader, self.read_at = p, e.agent, now

    def _on_round_started(self, e: ArenaEvent, p: dict, now: float) -> None:
        # Scenes from before the previous round are history by now (a replay jump lands here).
        for cue in self._cues[: self._cues_before_round]:
            if cue.at > now - 10:
                cue.at = now - 10
        if self._cues_before_round:
            self._free_at = max([now, *(c.at + 1 for c in self._cues[self._cues_before_round :])])
        self._cues_before_round = len(self._cues)
        self.round_kind, self.round_index, self.restarted = e.round_kind, p["index"], p["restart"]
        self.round_title, self.round_at = clean(p["title"]) + (", restarted" if p["restart"] else ""), now
        self.round_ms = e.timestamp_ms
        self.draft, self.draft_searches, self._draft_hidden = "", [], 0
        for agent in self.agents.values():
            agent.line, agent.kind = "", "status"

    def _on_rule_triggered(self, e: ArenaEvent, p: dict, now: float) -> None:
        label = clean(e.summary) or e.rule.value.replace("_", " ").capitalize()
        self.rules.pop(e.rule, None)  # re-insert so the newest is last
        self.rules[e.rule] = Rule(label, now, self.round_kind)

    def _set_state(self, agent: Agent, state: AgentVisualState, now: float) -> None:
        if state is not agent.state:
            agent.was_working, agent.state, agent.since = agent.working, state, now

    def _agent(self, e: ArenaEvent) -> Agent | None:
        return self.agents.get(e.agent)

    def _on_agent_state(self, e: ArenaEvent, p: dict, now: float) -> None:
        if (agent := self._agent(e)) and e.visual_state:
            self._set_state(agent, e.visual_state, now)
            if e.summary:
                agent.line, agent.kind = clean(e.summary), "status"

    def _on_agent_stream_chunk(self, e: ArenaEvent, p: dict, now: float) -> None:
        if not e.detail.strip():
            return
        if e.agent is None:
            seen = len(self.draft_shown(now))
            self.draft = _grow(self.draft, e.detail, 60_000)
            self._draft_hidden, self._draft_at = max(0, len(self.draft) - seen), now
        elif agent := self._agent(e):
            agent.raw = _grow(agent.raw if agent.kind == "stream" else "", e.detail, 1500)
            agent.line, agent.kind = clean(agent.raw), "stream"

    def _on_web_search(self, e: ArenaEvent, p: dict, now: float) -> None:
        search = Search(e.agent, clean(e.url_or_query or ""), p.get("kind", "search"), now)
        (self.searches if e.agent else self.draft_searches).append(search)
        if agent := self._agent(e):
            self._set_state(agent, AgentVisualState.SEARCHING_WEB, now)
            agent.line, agent.kind, agent.look_up = search.text, "search", search

    def _on_pitch_submitted(self, e: ArenaEvent, p: dict, now: float) -> None:
        cue = self._cue("pitch", now)
        self.concepts[e.target_slot] = Concept(
            e.target_slot, clean(p["codename"]), clean(p["one_liner"]), clean(p["demo_moment"]),
            cue, p["integrity"], [Level(cue, 0, p["integrity"])],
        )  # fmt: skip

    def _change_level(self, concept: Concept, cue: Cue, delay: float, value: int) -> None:
        concept.integrity = value
        concept.levels.append(Level(cue, delay, value))

    def _on_attack_beam(self, e: ArenaEvent, p: dict, now: float) -> None:
        if not (concept := self.concepts.get(e.target_slot)):
            return
        cue = self._cue("attack", now, p["killing_argument"])
        self.hits.append(
            Hit(cue, p["attack_id"], e.agent, e.target_slot, p["severity"], tag_words(p["verdict_tag"]),
                clean(p["killing_argument"]), clean(p["demanded_fix"]), [clean(u) for u in p["evidence_urls"]],
                p["integrity_before"], p["integrity_after"])
        )  # fmt: skip
        self._change_level(concept, cue, TRAVEL, p["integrity_after"])
        self._remember("hit", self.hits[-1], cue)

    def _on_concept_killed(self, e: ArenaEvent, p: dict, now: float) -> None:
        if concept := self.concepts.get(e.target_slot):
            concept.alive, concept.reason, concept.killed = False, clean(p["reason"]), self._cue("kill", now, p["reason"])
            self._change_level(concept, concept.killed, 0.3, 0)
            self._remember("kill", concept, concept.killed)

    def _on_concept_mutated(self, e: ArenaEvent, p: dict, now: float) -> None:
        if concept := self.concepts.get(e.target_slot):
            concept.mutated = self._cue("mutate", now)
            concept.old_name = concept.codename
            concept.before, concept.gained = concept.one_liner, p["integrity"] - concept.integrity
            concept.codename, concept.one_liner = clean(p["codename"]), clean(p["one_liner"])
            concept.changes = [Change.parse(line) for line in p["mutation_log"]]
            self._change_level(concept, concept.mutated, 0.2, p["integrity"])
            self._remember("mutation", concept, concept.mutated)

    def _on_tribunal_ruling(self, e: ArenaEvent, p: dict, now: float) -> None:
        if not (concept := self.concepts.get(e.target_slot)):
            return
        cue = self._cue("ruling", now, p["reasoning"])
        self.rulings.append(
            RulingShown(cue, e.target_slot, p["ruling"], clean(p["reasoning"]), clean(p["exhibit_url"]), e.agent,
                        AgentId(p["prosecutor"]) if p["prosecutor"] else None, tag_words(p["verdict_tag"]),
                        clean(p["killing_argument"]), p["integrity_after"] - concept.integrity)
        )  # fmt: skip
        self._change_level(concept, cue, 0.3, p["integrity_after"])
        self._remember("ruling", self.rulings[-1], cue)

    def _on_finalists_masked(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.finalists = list(p["labels"])

    def _on_vote_cast(self, e: ArenaEvent, p: dict, now: float) -> None:
        ranking = [slot for slot in p["ranking"] if slot in self.concepts]
        if not ranking:
            return
        ballot = Ballot(self._cue("vote", now, p["rationale"]), e.agent, ranking, clean(p["rationale"]))
        self.votes[e.agent] = ballot
        self._remember("vote", ballot, ballot.cue)

    def _on_champion_crowned(self, e: ArenaEvent, p: dict, now: float) -> None:
        if e.target_slot in self.concepts:
            self.champion, self.crowned = e.target_slot, self._cue("crown", now)
            self.tally, self.decided_by = p["tally"], clean(p["decided_by"])
            self._remember("crown", self.concepts[self.champion], self.crowned)

    def _on_champion_unmasked(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.unmasked, self.export_dir = p, p["export_dir"]

    def _on_user_directive(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.directives[p["id"]] = Directive(clean(p["text"]), p["hard_steer"], now)

    def _on_run_error(self, e: ArenaEvent, p: dict, now: float) -> None:
        message = clean(e.summary)
        self.errors.append(message)
        if p["fatal"]:
            self.fatal, self.finished = message, True
        elif agent := self._agent(e):
            self._set_state(agent, AgentVisualState.ERROR, now)
            agent.line, agent.kind = message, "status"

    def _on_run_completed(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.finished, self.export_dir = True, p["export_dir"] or self.export_dir
        for agent in self.agents.values():
            self._set_state(agent, AgentVisualState.DONE, now)
