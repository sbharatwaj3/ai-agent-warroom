"""Dev-only: a believable scripted run, shaped exactly like the table in contracts/events.py.

`script(mode)` returns the events of a whole run; `ScriptedSession` plays them as a RunSession.
"""

from __future__ import annotations

import asyncio

from crucible.contracts import (
    MODE_RULES,
    MUTATION_HEAL,
    OVERRULED_HEAL,
    ROUND_INDEX,
    ROUND_TITLES,
    SUSTAINED_DAMAGE,
    AgentId,
    AgentVisualState,
    ArenaEvent,
    ArenaMode,
    RoundKind,
    RuleCode,
)

C, G, P = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
V = AgentVisualState
TOPIC = "Something a small team would open every morning instead of the chat backlog"

CONCEPTS = {
    "α": (
        "Decision Seismograph",
        "Reads merged pull requests and flags the ones that quietly reverse a decision the team "
        "wrote down, with both texts side by side.",
        "On Monday the tech lead sees one red line: Friday's cache change undoes the March ADR.",
    ),
    "β": (
        "Standup Skipper",
        "Writes yesterday's standup from commits and calendar so nobody has to.",
        "Nine o'clock, the meeting is cancelled and nobody notices.",
    ),
    "γ": (
        "Tidewrack",
        "Every abandoned branch, half-finished doc and stale ticket washes up in one place each "
        "morning; you keep it, hand it over or let it go, and the pile has to reach zero by noon.",
        "Three branches appear, two are released, and one turns into today's work.",
    ),
    "δ": (
        "Interrupt Ledger",
        "Charges every interruption to the person who caused it, in minutes, and settles weekly.",
        "A Friday invoice for 94 minutes arrives from design.",
    ),
    "ε": (
        "Cold Open",
        "Replays the first ninety seconds of where you stopped: editor, terminal and the thought "
        "you were halfway through.",
        "The laptop opens and yesterday's failing test is already on screen, with your own note.",
    ),
    "ζ": (
        "The Quiet Cartographer of Unowned Things",
        "Maps the parts of a codebase nobody has touched or reviewed in a year.",
        "A dark patch on the map turns out to be the billing retry job.",
    ),
}
SEARCHES = {
    C: [
        ("search", "tool detects pull request contradicts architecture decision record"),
        ("fetch", "https://github.com/npryce/adr-tools"),
        ("search", "resume editor and terminal session state across days"),
        ("fetch", "https://github.com/tmux-plugins/tmux-resurrect"),
        ("search", "decision drift detection code review"),
        ("fetch", "https://adr.github.io/adr-tooling/"),
    ],
    G: [
        ("search", "automatic standup from git commits"),
        ("fetch", "https://github.com/kamranahmedse/git-standup"),
        ("search", "stale branch cleanup bot weekly digest"),
        ("fetch", "https://github.com/actions/stale"),
        ("search", "team morning ritual software retention study"),
    ],
    P: [
        ("search", "interruption cost tracking developers"),
        ("fetch", "https://github.com/erikbern/git-of-theseus"),
        ("search", "code ownership map bus factor open source"),
        ("fetch", "https://github.com/adamtornhill/code-maat"),
    ],
}
THOUGHTS = {
    C: "The obvious answer is a digest, and digests die in week two. What survives is a thing that is "
    "sometimes empty. An empty screen has to mean something good happened.",
    G: "Everyone builds the summary. Nobody builds the obligation. If the pile must reach zero, the "
    "tool earns its place by ending, not by growing.",
    P: "Ownership data already exists in git blame. The missing part is a reason to look before "
    "something breaks, so the map has to change overnight.",
}
A = AgentId
ATTACKS = [
    (G, "β", "FATAL", "CLONE_FOUND", "git-standup has printed yesterday's commits per author since 2016 "
     "and Geekbot posts them to chat. The calendar merge is an afternoon of work, not a product.",
     "Do something with the standup that a list of commits cannot.",
     ["https://github.com/kamranahmedse/git-standup", "https://geekbot.com"]),
    (P, "α", "MAJOR", "FEASIBILITY_BREAK", "Matching a diff to a prose decision needs a claim extracted "
     "from both. On a repo with forty ADRs and vague wording, half the alerts will be noise and the team "
     "will mute it by Thursday.", "Only compare against decisions written as testable claims.",
     ["https://adr.github.io/adr-tooling/"]),
    (C, "δ", "FATAL", "GIMMICK_TRAP", "The invoice is funny once. By week three it is a surveillance "
     "report with a joke on top, and the first person billed will ask for it to be switched off.",
     "Remove the names, or remove the money.", []),
    (G, "ε", "MAJOR", "SHALLOW_SPINE", "tmux-resurrect and any modern editor already restore the "
     "session. The remaining claim, the halfway thought, is a text field.",
     "Show how the thought is captured without typing it.",
     ["https://github.com/tmux-plugins/tmux-resurrect"]),
    (C, "ζ", "MINOR", "SCOPE_BLOAT", "Map, ownership, review age and alerts: that is four tools.",
     "Pick the map.", ["https://github.com/adamtornhill/code-maat"]),
    (P, "γ", "MAJOR", "CLONE_FOUND", "actions/stale closes abandoned work on a timer in a hundred "
     "thousand repositories. The daily pile is the same policy with a nicer name.",
     "Prove that a human choosing beats a timer.", ["https://github.com/actions/stale"]),
    (C, "β", "MINOR", "GIMMICK_TRAP", "Cancelling the meeting removes the only part people valued.",
     "Keep the talking, drop the reporting.", []),
    (P, "ε", "MINOR", "FEASIBILITY_BREAK", "Screen replay on a company laptop fails the first security "
     "review.", "Store text, never pixels.", []),
    (G, "δ", "MAJOR", "FEASIBILITY_BREAK", "There is no reliable signal for who caused an interruption.",
     "Name the signal.", []),
    (G, "ζ", "MAJOR", "SHALLOW_SPINE", "git-of-theseus draws this picture from one command already. "
     "Nothing here changes what someone does on a Tuesday.", "Tie one patch of the map to one person's "
     "morning.", ["https://github.com/erikbern/git-of-theseus"]),
]
KILLS = {
    "β": "git-standup already does it, and the honest version of this idea is a cron job.",
    "δ": "Nobody keeps a tool that bills their colleagues.",
    "ζ": "A beautiful map that nobody needs on a normal morning.",
}
MUTATIONS = {
    "α": ["A2: Only compares against decisions written as testable claims, and shows the claim it tested."],
    "γ": ["A6: Anything released comes back once, thirty days later, to prove the timer wrong."],
    "ε": ["A4: Rejected: the halfway thought is the product, and no editor restores it.",
          "A8: Stores the last failing command and its output as text, never the screen."],
}
REBUILT = {  # the pitch after mutation, where it changed
    "γ": "Abandoned branches, docs and tickets wash up each morning; you keep, hand over or release each one, and "
    "whatever you release returns once, thirty days later.",
}
VOTES = {
    C: (["γ", "α", "ε"], "Tidewrack is the only one that ends. The other two add a screen to the morning."),
    G: (["α", "γ", "ε"], "The reversal alert catches something no person on the team is looking for."),
    P: (["γ", "ε", "α"], "It changes what happens before noon, with no model in the critical path."),
}
CHAMPION = "γ"
BLUEPRINT_ARCH = """\
## How it works

One binary, one SQLite file, no server. A nightly pass collects candidates from three sources and
writes them as rows; the morning view is a queue over those rows.

1. **Collector** reads refs older than seven days, draft pull requests and tickets without movement.
2. **Ranker** orders them by how much context is about to be lost, not by age.
3. **Queue** shows one item at a time: keep, hand over, or let go.

## Data model

| Table | Purpose |
| --- | --- |
| `flotsam` | one row per abandoned thing, with its last three touches |
| `verdict` | what a person decided, and when it comes back |

## The hard part

Ranking without a model call. Context loss is estimated from the gap between the last touch and the
author's current area of the tree, which `git log --format=%H --name-only` gives in one pass.

```python
def loss(item, now):
    drift = 1 - overlap(item.paths, recent_paths(item.author, now))
    return drift * min(1.0, (now - item.touched).days / 30)
```

## First week

- Day 1: collector for git refs only
- Day 3: the queue, keyboard only
- Day 5: the thirty-day return
"""
BUILD_PROMPT = """\
# Build Tidewrack

Build a single-binary terminal tool in Python 3.12 with Textual and SQLite.

## Must have

- `tidewrack collect` scans the current repository for branches with no commit in seven days
- `tidewrack` opens the queue; `k` keeps, `h` hands over, `l` lets go
- A released item returns once after thirty days

## Must not have

- No model calls, no server, no dashboard
"""


class _Script:
    def __init__(self, mode: ArenaMode):
        self.mode, self.rules = mode, MODE_RULES[mode]
        self.ms, self.round = 0, None
        self.events: list[ArenaEvent] = []
        self.hp = dict.fromkeys(CONCEPTS, 100)

    def add(self, event_type, gap=400, **kw):
        self.ms += gap
        self.events.append(
            ArenaEvent(seq=len(self.events) + 1, timestamp_ms=self.ms, event_type=event_type, round_kind=self.round, **kw)
        )

    def begin(self, kind: RoundKind, rules: list[tuple[RuleCode, str]], restart=False):
        self.round = kind
        self.add("round_started", payload={"index": ROUND_INDEX[kind], "title": ROUND_TITLES[kind], "restart": restart})
        for code, label in rules:
            self.add("rule_triggered", 60, rule=code, summary=label)

    def state(self, agent, state, line="", gap=300):
        self.add("agent_state", gap, agent=agent, visual_state=state, summary=line)

    def hurt(self, slot, delta):
        before = self.hp[slot]
        self.hp[slot] = max(0, min(100, before + delta))
        return before, self.hp[slot]

    def diverge(self):
        self.begin(RoundKind.DIVERGE, [(RuleCode.BLIND_ORIGIN, "Authors hidden"), (RuleCode.LIVE_WEB_SCOUT, "Live web scout")])
        for a in (C, G, P):
            self.state(a, V.THINKING, "Reading the brief", 100)
        for i in range(6):
            for a in (G, C, P):
                if i < len(SEARCHES[a]):
                    kind, q = SEARCHES[a][i]
                    self.state(a, V.SEARCHING_WEB, "", 150)
                    self.add("web_search", 500, agent=a, url_or_query=q, payload={"kind": kind})
        for a in (P, C, G):
            self.state(a, V.DRAFTING, "Writing two concepts")
            words = THOUGHTS[a].split(" ")
            for i in range(0, len(words), 6):
                self.add("agent_stream_chunk", 220, agent=a, detail=" ".join(words[i : i + 6]) + " ")
        for a in (G, P, C):
            self.state(a, V.DONE, "Two concepts in")
        for slot in "δαζγβε":
            name, line, demo = CONCEPTS[slot]
            self.add("pitch_submitted", 120, target_slot=slot,
                     payload={"codename": name, "one_liner": line, "demo_moment": demo, "integrity": 100})

    def red_team(self):
        self.begin(RoundKind.RED_TEAM, [(RuleCode.BLIND_MASK, "Blind mask"), (RuleCode.CLONE_HUNT, "Clone hunt"),
                                        (RuleCode.CITATION_REQUIRED, "Cite or drop it")])
        for a, q in ((G, "git commits to standup generator"), (P, "stale bot alternatives"), (C, "interruption billing app")):
            self.state(a, V.SEARCHING_WEB, "")
            self.add("web_search", 700, agent=a, url_or_query=q, payload={"kind": "search"})
        for n, (agent, slot, sev, tag, arg, fix, urls) in enumerate(ATTACKS, 1):
            before, after = self.hurt(slot, -self.rules.damage(sev))
            self.state(agent, V.ATTACKING, f"Attacking {slot}")
            self.add("attack_beam", 1500, agent=agent, target_slot=slot, payload={
                "attack_id": f"A{n}", "severity": sev, "verdict_tag": tag, "killing_argument": arg, "demanded_fix": fix,
                "evidence_urls": urls, "integrity_before": before, "integrity_after": after})
            if n == 5:
                self.add("user_directive", 200, payload={"id": 1, "text": "It must work offline", "hard_steer": False})
                self.add("rule_triggered", 50, rule=RuleCode.USER_DIRECTIVE, summary="User directive 1")
        for a in (C, G, P):
            self.state(a, V.DONE, "Attacks filed")

    def mutate(self):
        self.begin(RoundKind.MUTATE_OR_KILL, [(RuleCode.FORCED_KILL, "One must die"), (RuleCode.NO_FEATURE_BOLT_ON, "No bolt-ons")])
        for a in (C, G, P):
            self.state(a, V.DEFENDING, "Choosing which idea to give up")
        self.add("agent_stream_chunk", 900, agent=G, detail="The attack about the timer is right. Keep the choice, prove it matters. ")
        for a in (P, C, G):
            self.state(a, V.DONE, "One killed, one changed", 900)
        for slot, reason in KILLS.items():
            name, line, _ = CONCEPTS[slot]
            self.add("concept_killed", 1300, target_slot=slot,
                     payload={"codename": name, "one_liner": line, "reason": reason, "integrity": self.hp[slot]})
        for slot, changes in MUTATIONS.items():
            name, line, _ = CONCEPTS[slot]
            line = REBUILT.get(slot, line)
            self.hurt(slot, MUTATION_HEAL)
            self.add("concept_mutated", 700, target_slot=slot, payload={
                "codename": name, "one_liner": line, "mutation_log": changes, "integrity": self.hp[slot]})

    def cross_exam(self):
        self.begin(RoundKind.CROSS_EXAM, [(RuleCode.CROSS_EXAMINATION, "Cross-examination")])
        for examiner, aid, ruling, why, url in (
            (C, "A6", "OVERRULED", "The cited action closes work without asking anyone. The concept asks a person, and "
             "that is the whole claim.", "https://github.com/actions/stale"),
            (G, "A2", "SUSTAINED", "None of the listed tools extract claims from prose, and the pitch does not say how it "
             "would either.", "https://adr.github.io/adr-tooling/"),
            (C, "A4", "SUSTAINED", "Session restore is solved. What is left has to stand alone.", ""),
        ):
            attacker, slot, _, tag, arg, _, _ = ATTACKS[int(aid[1:]) - 1]
            self.state(examiner, V.THINKING, f"Weighing {aid}")
            _, after = self.hurt(slot, -SUSTAINED_DAMAGE if ruling == "SUSTAINED" else OVERRULED_HEAL)
            self.add("tribunal_ruling", 3200, agent=examiner, target_slot=slot, payload={
                "attack_id": aid, "ruling": ruling, "reasoning": why, "exhibit_url": url, "verdict_tag": tag,
                "killing_argument": arg, "prosecutor": attacker.value, "integrity_after": after})

    def finals(self):
        self.begin(RoundKind.BLIND_FINALS, [(RuleCode.NO_TIE_RANKING, "No ties"), (RuleCode.ANTI_INFLATION, "No inflated scores")])
        self.add("finalists_masked", 100, payload={"labels": {"ε": "FINALIST-1", "γ": "FINALIST-2", "α": "FINALIST-3"}})
        for a in (C, G, P):
            self.state(a, V.VOTING, "Ranking the finalists")
        for a in (G, C, P):
            ranking, why = VOTES[a]
            scores = {s: {"originality": 8 - i, "utility": 7 - i, "spine": 7 - i, "focus": 8 - i} for i, s in enumerate(ranking)}
            self.add("vote_cast", 1600, agent=a, payload={"ranking": ranking, "scores": scores, "rationale": why})
            self.state(a, V.DONE, "Ballot in")
        self.add("champion_crowned", 1500, target_slot=CHAMPION, payload={
            "codename": CONCEPTS[CHAMPION][0], "tally": {"γ": 3, "α": 2, "ε": 1}, "decided_by": "points from rivals"})

    def synthesis(self):
        self.begin(RoundKind.SYNTHESIS, [(RuleCode.FINAL_SYNTHESIS, "Final synthesis")])
        for a in (C, G, P):
            self.state(a, V.DRAFTING, "The champion's blueprint is being written")
        self.add("web_search", 200, url_or_query="git for-each-ref committerdate stale", payload={"kind": "search"})
        words = "One binary, one SQLite file, no server. A nightly pass collects candidates and the morning view is a queue.".split(" ")
        for i in range(0, len(words), 5):
            self.add("agent_stream_chunk", 500, detail=" ".join(words[i : i + 5]) + " ")

    def unmask(self):
        self.add("rule_triggered", 100, rule=RuleCode.IDENTITY_UNMASK, summary="Identities revealed")
        name, line, _ = CONCEPTS[CHAMPION]
        authors = {"α": "claude", "ε": "claude", "β": "gemini", "γ": "gemini", "δ": "gpt", "ζ": "gpt"}
        self.add("champion_unmasked", 600, agent=G, target_slot=CHAMPION, payload={
            "blueprint": {
                "champion_slot": CHAMPION, "origin_agent": "gemini", "saving_critic_agent": "gpt", "codename": name,
                "tagline": "The morning pile that has to reach zero",
                "executive_pitch": line + " It replaces the chat backlog as the first thing a team opens, because it is the "
                "only list that is designed to end.",
                "why_it_won": "Two rivals ranked it first. The attack that it was a timer with a nicer name forced the "
                "thirty-day return, which is now the part people remember.",
                "architecture_markdown": BLUEPRINT_ARCH, "build_prompt_markdown": BUILD_PROMPT,
                "sources": ["https://github.com/actions/stale", "https://github.com/erikbern/git-of-theseus"],
                "directives_honored": ["Works offline: no server and no model calls"]},
            "authors": authors, "tally": {"γ": 3, "α": 2, "ε": 1},
            "graveyard": [{"slot": s, "codename": CONCEPTS[s][0], "author": authors[s], "reason": r} for s, r in KILLS.items()],
            "export_dir": "crucible_runs/20260105-091500_something-a-small-team", "saving_attack_id": "A6"})
        self.add("run_completed", 300, payload={"export_dir": "crucible_runs/20260105-091500_something-a-small-team",
                                                "duration_ms": self.ms})


def script(mode: ArenaMode = ArenaMode.WARROOM, topic: str = TOPIC) -> list[ArenaEvent]:
    s = _Script(mode)
    s.add("run_started", 0, payload={
        "run_id": "demo", "topic": topic, "mode": mode.value, "mock": True, "agents": ["claude", "gemini", "gpt"],
        "brief": {"topic": topic}})
    s.diverge()
    s.red_team()
    s.mutate()
    if s.rules.cross_exam:
        s.cross_exam()
    s.finals()
    s.synthesis()
    s.unmask()
    return s.events


class FrozenClock:
    """Time that only moves when told to: `clock.t = 12.5`."""

    def __init__(self, t: float = 0.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class ScriptedSession:
    """A live RunSession that plays `events` (as fast as possible when speed is 0), then waits if told to."""

    replay = None

    def __init__(self, events, mode=ArenaMode.WARROOM, speed: float = 0, hold: bool = False):
        self.mode, self.events, self.speed, self.hold = mode, events, speed, hold
        self.directives: list[tuple[str, bool]] = []
        self.cleaned_up = False

    async def run(self, on_event):
        last = 0
        try:
            for event in self.events:
                if self.speed:
                    await asyncio.sleep((event.timestamp_ms - last) / 1000 / self.speed)
                last = event.timestamp_ms
                await on_event(event)
            if self.hold:
                await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0.02)  # stands in for killing the child processes
            self.cleaned_up = True

    async def inject_directive(self, text, hard_steer):
        self.directives.append((text, hard_steer))


async def show(app, events, at: float) -> None:
    """Freeze a running app (built with `clock=FrozenClock()`) at `at` seconds into `events`."""
    for event in events:
        if event.timestamp_ms > at * 1000:
            break
        app.clock.t = event.timestamp_ms / 1000
        await app.event_sink(event)
    app.clock.t = at
    app.tick()
