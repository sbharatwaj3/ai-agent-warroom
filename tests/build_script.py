"""A whole build as a list of events, for tests and captures of the second act. Times are in seconds."""

from __future__ import annotations

from crucible.contracts import (
    AgentId,
    AgentVisualState,
    ArenaEvent,
    ArenaMode,
    BuildDebrief,
    ExecutionPlan,
    GauntletVerdict,
    NodeStatus,
    PipelineEntryKind,
    ProviderQuotaState,
    RepoProfile,
    WorktreeTask,
)

C, G, P = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
S = NodeStatus


def plan(kind: PipelineEntryKind = PipelineEntryKind.SHIP, mode: ArenaMode = ArenaMode.WARROOM, duel: str = "knock") -> ExecutionPlan:
    def part(i, title, blurb, wave, needs, builder, reviewer, checks=(), role="worker", risk=False):
        return WorktreeTask(
            node_id=i, title=title, blurb=blurb, wave=wave, role=role, depends_on=list(needs), instructions=blurb,
            owned_globs=[f"src/porchlight/{i.replace('-', '_')}.py", f"tests/test_{i.replace('-', '_')}.py"],
            acceptance_checks=list(checks), assigned_builder=builder, assigned_reviewer=reviewer, is_duel=i == duel, high_risk=risk,
        )  # fmt: skip

    tasks = [
        part("foundation", "Shared base", "The words every other part uses: a friend, a lamp, a knock.", 0, (), C, P, role="contracts"),
        part("presence", "Who is free", "Knows which friends are free to talk right now.", 1, ["foundation"], G, P,
             ["A friend who went quiet an hour ago counts as away", "Two devices of one friend count once"]),
        part("knock", "Knock", "A gentle tap on a friend's lamp, never more than three a day.", 1, ["foundation"], P, C,
             ["The fourth knock of a day is refused", "Midnight is the friend's midnight, not yours"], risk=True),
        part("quiet-hours", "Quiet hours", "Keeps the lamp dark while a friend sleeps.", 1, ["foundation"], C, G,
             ["22:00 to 07:00 crosses midnight", "Two time zones, two answers"]),
        part("lamp", "The lamp", "Turns all of it into one colour you can see from across the room.", 2, ["presence", "quiet-hours"], C, P,
             ["No colour ever means two things"]),
        part("assembly", "Everything together", "One command that shows your porch.", 3, ["presence", "knock", "quiet-hours", "lamp"], C, G,
             ["`python -m porchlight` shows a porch"], role="integration"),
    ]  # fmt: skip
    repo = RepoProfile(root_path="C:/builds/porch-light")
    if kind is PipelineEntryKind.FEAT:
        repo = RepoProfile(root_path="C:/code/bakery-orders", is_existing_repo=True, integration_branch="crucible/holiday-hours",
                           file_tree_summary="src/bakery/\n  orders.py\n  prices.py\n  calendar.py\ntests/\n  test_orders.py", uncommitted_files=2)
    return ExecutionPlan(
        run_id="r1", entry_kind=kind, project_name="porch-light" if kind is not PipelineEntryKind.FEAT else "bakery-orders",
        summary="A small program that shows which far-away friends are free to talk, as lamps on a porch. A knock lights yours up.",
        repo=repo, tasks=tasks, mode=mode,
    )  # fmt: skip


def debrief(kind: PipelineEntryKind = PipelineEntryKind.SHIP, escalated: bool = False) -> BuildDebrief:
    stats = [
        ProviderQuotaState(agent=C, tasks_completed=4, gauntlet_kills_proven=0, duels_won=0),
        ProviderQuotaState(agent=G, tasks_completed=1, gauntlet_kills_proven=1, duels_won=0),
        ProviderQuotaState(agent=P, tasks_completed=1, gauntlet_kills_proven=1, duels_won=1),
    ]
    feat = kind is PipelineEntryKind.FEAT
    return BuildDebrief(
        run_id="r1", entry_kind=kind, project_name="bakery-orders" if feat else "porch-light",
        output_repo_path="C:/code/bakery-orders" if feat else "C:/builds/porch-light",
        final_branch="crucible/holiday-hours" if feat else "main", all_tests_passed=not escalated, total_tests_passed=47,
        merged_nodes=["foundation", "presence", "knock", "quiet-hours", *([] if escalated else ["lamp", "assembly"])],
        escalated_nodes=["lamp"] if escalated else [], blocked_nodes=["assembly"] if escalated else [], provider_stats=stats,
        gauntlet_verdicts=[GauntletVerdict(node_id="quiet-hours", builder=C, reviewer=G, attempt=1, passed=False,
                                           reviewer_summary="Quiet hours that cross midnight end too early"),
                           GauntletVerdict(node_id="quiet-hours", builder=C, reviewer=G, attempt=2, passed=True)],
        directives_honored=["No accounts, no server"], how_to_run="" if feat else "uv run python -m porchlight",
        commits=["a1b2c3d Shared base", "b2c3d4e Who is free", "c3d4e5f Knock", "d4e5f6a Quiet hours"],
        pr_summary_path="C:/runs/r1/PR_SUMMARY.md" if feat else None,
    )  # fmt: skip


def script(kind: PipelineEntryKind = PipelineEntryKind.SHIP, mode: ArenaMode = ArenaMode.WARROOM) -> list[ArenaEvent]:
    out: list[ArenaEvent] = []

    def add(t: float, event_type: str, node: str | None = None, agent: AgentId | None = None, **payload) -> None:
        extra = {k: payload.pop(k) for k in ("visual_state", "detail") if k in payload}
        out.append(ArenaEvent(seq=len(out) + 1, timestamp_ms=int(t * 1000), event_type=event_type, node_id=node, agent=agent,
                              payload=payload, **extra))  # fmt: skip

    def status(t, node, st, agent=None, bounce=0, files=0, reason="", builder=None, reviewer=None):
        add(t, "node_status", node, agent, status=st.value, bounce=bounce, max_bounces=2, builder=builder, reviewer=reviewer,
            files=files, reason=reason)  # fmt: skip

    def edits(t, node, agent, *files):
        for i, f in enumerate(files):
            add(t + i * 1.7, "node_tool_activity", node, agent, kind="edit", target=f, ok=True)
        add(t + len(files) * 1.7, "node_tool_activity", node, agent, kind="run", target="pytest", ok=True)

    def attack(t, node, agent, passed, title="", excerpt="", tests=6, attempt=1):
        add(t, "gauntlet_attack", node, agent, phase="writing", file=f"tests/test_gauntlet_{node}_{attempt}.py", title="")
        add(t + 3, "gauntlet_attack", node, agent, phase="running", file=f"tests/test_gauntlet_{node}_{attempt}.py", title=title)
        proven = [] if passed else [{"title": title, "file": f"tests/test_gauntlet_{node}_{attempt}.py", "excerpt": excerpt}]
        add(t + 5, "gauntlet_verdict", node, agent, passed=passed, attempt=attempt, tests_run=tests, tests_failed=0 if passed else 1,
            reviewed=True, summary="" if passed else title, proven=proven, unproven=["The names could be clearer"] if passed else [])  # fmt: skip

    def merged(t, node, agent, files=2, tests=9):
        add(t, "node_merged", node, agent, commit="a1b2c3d4e5", files=files, insertions=140, deletions=3, tests_passed=tests)
        status(t, node, S.MERGED)

    p = plan(kind, mode)
    add(0, "build_started", run_id="r1", entry_kind=kind.value, project_name=p.project_name, request="Build Porch Light", mode=mode.value,
        mock=True, agents=[a.value for a in (C, G, P)], models={"claude": "Opus", "gemini": "Helium", "gpt": "Astra"},
        repo_path=p.repo.root_path, resumed=False)  # fmt: skip
    add(3, "plan_created", None, C, plan=p.model_dump(mode="json"))
    add(3.2, "launch_gate_ready", packages=[], calls=[13, 27], uncommitted_files=p.repo.uncommitted_files)
    add(8, "gate_decided", approved=True, duels=["knock"], constraints=[])
    status(8.5, "foundation", S.CONTRACT, C, builder="claude")
    add(9, "agent_state", "foundation", C, visual_state=AgentVisualState.DRAFTING)
    edits(9, "foundation", C, "src/porchlight/model.py", "tests/test_model.py")
    merged(14, "foundation", C, tests=3)
    status(15, "presence", S.BUILDING, G, builder="gemini")
    status(15, "quiet-hours", S.BUILDING, C, builder="claude")
    edits(16, "presence", G, "src/porchlight/presence.py", "tests/test_presence.py")
    edits(16.5, "quiet-hours", C, "src/porchlight/quiet_hours.py", "tests/test_quiet_hours.py")
    status(21, "presence", S.GAUNTLET, P, files=2, reviewer="gpt")
    attack(21, "presence", P, True, "a friend with two phones")
    status(22, "quiet-hours", S.GAUNTLET, G, files=2, reviewer="gemini")
    attack(22, "quiet-hours", G, False, "Quiet hours that cross midnight end too early",
           "assert is_quiet(time(6, 30), start=time(22), end=time(7))\nE  assert False")
    merged(27, "presence", G)
    status(28, "quiet-hours", S.BOUNCED, C, bounce=1, files=2, reason="Quiet hours that cross midnight end too early")
    add(28, "duel_started", "knock", None, contestants=["claude", "gemini", "gpt"])
    status(28.1, "knock", S.DUELING)
    for i, a in enumerate((C, G, P)):
        edits(29 + i * 0.6, "knock", a, "src/porchlight/knock.py", "tests/test_knock.py")
    edits(30, "quiet-hours", C, "src/porchlight/quiet_hours.py")
    status(33, "quiet-hours", S.GAUNTLET, G, bounce=1, files=2)
    attack(33, "quiet-hours", G, True, "midnight again", attempt=2)
    merged(39, "quiet-hours", C)
    for i, (a, d) in enumerate((a, d) for a in (C, G, P) for d in (C, G, P)):
        lost = (a, d) in ((C, G), (P, G))
        add(40 + i * 0.7, "duel_cell_result", "knock", a, attacker=a.value, defender=d.value, passed=not lost, tests_run=7,
            tests_failed=2 if lost else 0, excerpt="The fourth knock went through after midnight" if lost else "")  # fmt: skip
    add(47, "duel_winner", "knock", P, winner="gpt", pass_rates={"claude": 1.0, "gemini": 0.33, "gpt": 1.0},
        latency_ms={"claude": 412.0, "gemini": 187.0, "gpt": 96.0}, archive_dir=".crucible_duels/knock",
        decided_by="GPT and Claude both held against every attack, and GPT is four times faster")  # fmt: skip
    status(54, "knock", S.GAUNTLET, G, files=2, builder="gpt", reviewer="gemini")
    attack(54, "knock", G, True, "knocks from two rooms at once")
    add(55, "provider_cooldown", None, G, status="COOLDOWN", until_ms=1_798_300_000_000, reason="usage limit reached", moved_to="gpt")
    merged(61, "knock", P)
    status(62, "lamp", S.BUILDING, C, builder="claude")
    edits(63, "lamp", C, "src/porchlight/lamp.py", "tests/test_lamp.py")
    status(69, "lamp", S.GAUNTLET, P, files=2, reviewer="gpt")
    attack(69, "lamp", P, True, "a colour for every mix of moods")
    merged(75, "lamp", C)
    status(76, "assembly", S.BUILDING, C, builder="claude")
    edits(77, "assembly", C, "src/porchlight/__main__.py", "README.md", "tests/test_porch.py")
    status(84, "assembly", S.GAUNTLET, P, files=3, reviewer="gpt")
    attack(84, "assembly", P, True, "an empty porch")
    merged(90, "assembly", C, files=3, tests=47)
    add(91, "build_completed", debrief=debrief(kind).model_dump(mode="json"))
    add(91.2, "run_completed", export_dir="C:/runs/r1", duration_ms=91200)
    return out


def state_at(t: float, kind: PipelineEntryKind = PipelineEntryKind.SHIP, mode: ArenaMode = ArenaMode.WARROOM, extra=()):
    """The state as it is `t` seconds into the script."""
    from crucible.tui.build_state import BuildState

    state = BuildState()
    for event in sorted([*script(kind, mode), *extra], key=lambda e: e.timestamp_ms):
        if event.timestamp_ms <= t * 1000:
            state.apply(event, event.timestamp_ms / 1000)
    return state
