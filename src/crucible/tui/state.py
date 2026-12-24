"""Everything the interface knows, built only from ArenaEvents. No Textual here.

Facts change the moment an event arrives. *Showing* them takes time, so each dramatic event also gets a
`Cue`: the moment its scene starts. A burst of attacks becomes a queue of cues, and every drawing is a
pure function of (state, now), which is what makes a frozen capture or a mode switch exact.
"""

from __future__ import annotations

import unicodedata
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache

from crucible.contracts import GREEK_SLOTS, AgentId, AgentVisualState, ArenaEvent, RoundKind, RuleCode

TRAVEL = 0.55  # seconds a beam needs to reach its card
DRAIN = 0.8  # seconds an integrity bar takes to settle
KILL_TIME = 1.7  # seconds from the strike to the grave
LONGEST_LAG = 9.0  # the further staging falls behind, the faster it plays
SLOTS = "".join(GREEK_SLOTS)
SCENE = {"pitch": 0.35, "attack": 1.5, "kill": 2.2, "mutate": 0.9, "ruling": 2.8, "vote": 1.2, "crown": 2.0}


@lru_cache(maxsize=4096)
def clean(text: str) -> str:
    """One line of printable text: whitespace collapsed, control and direction characters gone."""
    flat = " ".join(unicodedata.normalize("NFC", text).split())
    return "".join(c for c in flat if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co"))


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

    @property
    def at(self) -> float:
        return self.cue.at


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
    mutations: list[str] = field(default_factory=list)

    @property
    def killed_at(self) -> float | None:
        return self.killed.at if self.killed else None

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


class ArenaState:
    def __init__(self) -> None:
        self.topic = ""
        self.mock = False
        self.agents = {a: Agent(a) for a in AgentId}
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
        self.errors: list[str] = []
        self.fatal: str | None = None
        self.finished = False
        self.export_dir = ""
        self.last_ms = 0
        self.last_at = 0.0
        self.busy_until = 0.0
        self._free_at = 0.0
        self._cues: list[Cue] = []
        self._cues_before_round = 0
        self._moments: list[tuple[Cue, float, str, object]] = []

    # --- reading ---------------------------------------------------------------------------------

    def graveyard(self) -> list[Concept]:
        return sorted((c for c in self.concepts.values() if not c.alive), key=lambda c: SLOTS.find(c.slot))

    def last_hit(self, now: float) -> Hit | None:
        return next((h for h in reversed(self.hits) if h.lands <= now), None)

    def flying(self, now: float, tail: float = 1.2) -> list[Hit]:
        """Hits in the air or still throwing sparks."""
        return [h for h in self.hits if h.at <= now < h.lands + tail]

    def moment(self, now: float) -> tuple[str, object, float] | None:
        """The newest thing worth explaining: (kind, object, when it showed)."""
        return next(self.moments(now), None)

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
        if event.event_type != "hard_steer":  # its text already arrived as a user_directive
            getattr(self, f"_on_{event.event_type}")(event, event.payload, now)

    def _remember(self, kind: str, thing: object, cue: Cue, delay: float = 0.0) -> None:
        self._moments.append((cue, delay, kind, thing))

    def _cue(self, kind: str, now: float) -> Cue:
        at = max(now, self._free_at)
        length = SCENE[kind]
        self._free_at = at + length * max(0.1, 1 - (at - now) / LONGEST_LAG)
        self.busy_until = max(self.busy_until, at + length + 1.5)
        cue = Cue(at)
        self._cues.append(cue)
        return cue

    def _on_run_started(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.topic, self.mock = clean(p["topic"]), p["mock"]
        self.agents = {AgentId(a): Agent(AgentId(a), since=now) for a in p["agents"]}

    def _on_round_started(self, e: ArenaEvent, p: dict, now: float) -> None:
        # Scenes from before the previous round are history by now (a replay jump lands here).
        for cue in self._cues[: self._cues_before_round]:
            if cue.at > now - 10:
                cue.at = now - 10
        if self._cues_before_round:
            self._free_at = max([now, *(c.at + 1 for c in self._cues[self._cues_before_round :])])
        self._cues_before_round = len(self._cues)
        self.round_kind, self.round_index = e.round_kind, p["index"]
        self.round_title, self.round_at = clean(p["title"]) + (", restarted" if p["restart"] else ""), now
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
        if not (agent := self._agent(e)) or not e.detail.strip():
            return
        old = agent.raw if agent.kind == "stream" else ""
        if e.detail.startswith(old):  # some providers send the whole text so far, some send deltas
            agent.raw = e.detail
        else:
            gap = " " if old[-1] in ".!?:" and e.detail[0].isalnum() else ""
            agent.raw = (old + gap + e.detail)[-1500:]
        agent.line, agent.kind = clean(agent.raw), "stream"

    def _on_web_search(self, e: ArenaEvent, p: dict, now: float) -> None:
        search = Search(e.agent, clean(e.url_or_query or ""), p.get("kind", "search"), now)
        self.searches.append(search)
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
        cue = self._cue("attack", now)
        self.hits.append(
            Hit(cue, p["attack_id"], e.agent, e.target_slot, p["severity"], p["verdict_tag"].replace("_", " "),
                clean(p["killing_argument"]), clean(p["demanded_fix"]), [clean(u) for u in p["evidence_urls"]],
                p["integrity_before"], p["integrity_after"])
        )  # fmt: skip
        self._change_level(concept, cue, TRAVEL, p["integrity_after"])
        self._remember("hit", self.hits[-1], cue, TRAVEL)

    def _on_concept_killed(self, e: ArenaEvent, p: dict, now: float) -> None:
        if concept := self.concepts.get(e.target_slot):
            concept.alive, concept.reason, concept.killed = False, clean(p["reason"]), self._cue("kill", now)
            self._remember("kill", concept, concept.killed)

    def _on_concept_mutated(self, e: ArenaEvent, p: dict, now: float) -> None:
        if concept := self.concepts.get(e.target_slot):
            concept.mutated = self._cue("mutate", now)
            concept.codename, concept.one_liner = clean(p["codename"]), clean(p["one_liner"])
            concept.mutations = [clean(m) for m in p["mutation_log"]]
            self._change_level(concept, concept.mutated, 0.2, p["integrity"])
            self._remember("mutation", concept, concept.mutated)

    def _on_tribunal_ruling(self, e: ArenaEvent, p: dict, now: float) -> None:
        if not (concept := self.concepts.get(e.target_slot)):
            return
        cue = self._cue("ruling", now)
        self.rulings.append(
            RulingShown(cue, e.target_slot, p["ruling"], clean(p["reasoning"]), clean(p["exhibit_url"]), e.agent,
                        AgentId(p["prosecutor"]) if p["prosecutor"] else None, p["verdict_tag"].replace("_", " "),
                        clean(p["killing_argument"]))
        )  # fmt: skip
        self._change_level(concept, cue, 0.3, p["integrity_after"])
        self._remember("ruling", self.rulings[-1], cue)

    def _on_finalists_masked(self, e: ArenaEvent, p: dict, now: float) -> None:
        self.finalists = list(p["labels"])

    def _on_vote_cast(self, e: ArenaEvent, p: dict, now: float) -> None:
        ranking = [slot for slot in p["ranking"] if slot in self.concepts]
        if not ranking:
            return
        ballot = Ballot(self._cue("vote", now), e.agent, ranking, clean(p["rationale"]))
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
