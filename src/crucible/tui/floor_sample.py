"""A tiny scripted build for the guide: three parts, one of which breaks and is fixed."""

from __future__ import annotations

from functools import lru_cache

from crucible.contracts import (
    AgentId,
    ArenaEvent,
    ExecutionPlan,
    NodeStatus,
    PipelineEntryKind,
    RepoProfile,
    WorktreeTask,
)

from .build_state import BuildState

C, G, P = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
S = NodeStatus
LOOP = 27.0  # seconds one round takes


@lru_cache(maxsize=1)
def _events() -> list[ArenaEvent]:
    out: list[ArenaEvent] = []

    def add(at: float, event: str, node: str | None = None, agent: AgentId | None = None, **payload) -> None:
        out.append(ArenaEvent(timestamp_ms=int(at * 1000), event_type=event, node_id=node, agent=agent, payload=payload))

    def status(at: float, node: str, to: NodeStatus, agent: AgentId | None = None, bounce: int = 0) -> None:
        add(at, "node_status", node, agent, status=to.value, bounce=bounce, max_bounces=2, builder=None, reviewer=None, files=0, reason="")

    def work(at: float, node: str, agent: AgentId, to: NodeStatus = S.BUILDING) -> None:
        status(at, node, to, agent)
        for i in range(4):
            add(at + 0.5 + i * 0.6, "node_tool_activity", node, agent, kind="edit", target=f"{node}.py", ok=True)

    def attack(at: float, node: str, agent: AgentId, held: bool, attempt: int = 1) -> None:
        status(at, node, S.GAUNTLET, agent, attempt - 1)
        add(at, "gauntlet_attack", node, agent, phase="running", file="", title="a hard case")
        proven = [] if held else [{"title": "It forgets the last item", "file": "", "excerpt": ""}]
        add(at + 3, "gauntlet_verdict", node, agent, passed=held, attempt=attempt, tests_run=5, tests_failed=0 if held else 1,
            reviewed=True, summary="", proven=proven, unproven=[])  # fmt: skip

    def part(node: str, title: str, needs: list[str], builder: AgentId, rival: AgentId) -> WorktreeTask:
        return WorktreeTask(node_id=node, title=title, depends_on=needs, instructions="", assigned_builder=builder, assigned_reviewer=rival)

    tasks = [part("foundation", "Base", [], C, P), part("rules", "Rules", ["foundation"], P, G), part("storage", "Storage", ["foundation"], G, C),
             part("assembly", "Together", ["rules", "storage"], C, P)]  # fmt: skip
    plan = ExecutionPlan(run_id="", entry_kind=PipelineEntryKind.BUILD, project_name="a small program", summary="", repo=RepoProfile(root_path=""),
                         tasks=tasks)  # fmt: skip
    add(0, "build_started", run_id="", entry_kind="build", project_name="a small program", request="", mode="warroom", mock=False,
        agents=["claude", "gemini", "gpt"], models={}, repo_path="", resumed=False)  # fmt: skip
    add(0, "plan_created", agent=C, plan=plan.model_dump(mode="json"))
    work(0.3, "foundation", C, S.CONTRACT)
    status(3.5, "foundation", S.MERGED)
    work(4.8, "rules", P)
    work(5.2, "storage", G)
    attack(8, "rules", G, False)
    attack(8.6, "storage", C, True)
    status(11.8, "rules", S.BOUNCED, P, 1)
    status(12.4, "storage", S.MERGED)
    for i in range(3):
        add(12.4 + i * 0.7, "node_tool_activity", "rules", P, kind="edit", target="rules.py", ok=True)
    attack(15, "rules", G, True, 2)
    status(18.6, "rules", S.MERGED)
    work(20, "assembly", C)
    attack(23, "assembly", P, True)
    status(26.4, "assembly", S.MERGED)
    return sorted(out, key=lambda e: e.timestamp_ms)


def sample(at: float) -> BuildState:
    """The little build as it stands `at` seconds into its round."""
    state = BuildState()
    for event in _events():
        if event.timestamp_ms <= at * 1000:
            state.apply(event, event.timestamp_ms / 1000)
    return state
