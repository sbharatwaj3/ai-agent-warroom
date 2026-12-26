"""The second act: from a plan to a tested repository. FROZEN after v2's Wave 0.

The names follow docs/superpowers/specs/crucible-v2-spec.md. Fields it does not have are marked "added".
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from .models import AgentId, ArenaMode

FOUNDATION = "foundation"  # node ids every plan has; what lies between them is the architect's
ASSEMBLY = "assembly"
Stack = Literal["python", "node", "other"]
Role = Literal["contracts", "worker", "integration"]


class PipelineEntryKind(str, Enum):
    SHIP = "ship"  # debate, launch gate, build
    BUILD = "build"  # a spec or blueprint, launch gate, build
    FEAT = "feat"  # an existing repository, on a branch of its own


class NodeStatus(str, Enum):
    PENDING = "PENDING"  # waiting for the parts it needs, or for a free model
    CONTRACT = "CONTRACT"  # the foundation is being laid
    BUILDING = "BUILDING"
    DUELING = "DUELING"
    GAUNTLET = "GAUNTLET"  # a rival is trying to break it
    BOUNCED = "BOUNCED"  # broken by a real test, back with its builder
    TRIAGE = "TRIAGE"  # out of bounces: a third model decides who is right
    MERGED = "MERGED"
    ESCALATED = "ESCALATED"  # given up on, kept on disk for the user
    FAILED = "FAILED"  # never started, because something it needs was given up on


DONE_STATUSES = (NodeStatus.MERGED, NodeStatus.ESCALATED, NodeStatus.FAILED)
# What people read. The codes stay in events and in the database.
STATUS_WORDS: dict[NodeStatus, str] = {
    NodeStatus.PENDING: "waiting",
    NodeStatus.CONTRACT: "laying the base",
    NodeStatus.BUILDING: "being built",
    NodeStatus.DUELING: "in a duel",
    NodeStatus.GAUNTLET: "under attack",
    NodeStatus.BOUNCED: "broken, being fixed",
    NodeStatus.TRIAGE: "second opinion",
    NodeStatus.MERGED: "joined",
    NodeStatus.ESCALATED: "needs you",
    NodeStatus.FAILED: "not started",
}


class ProviderQuotaStatus(str, Enum):
    HEALTHY = "HEALTHY"
    BUSY = "BUSY"
    COOLDOWN = "COOLDOWN"
    OFFLINE = "OFFLINE"  # not signed in, or broken: no use waiting for it


class ProviderQuotaState(BaseModel):
    agent: AgentId
    status: ProviderQuotaStatus = ProviderQuotaStatus.HEALTHY
    cooldown_until_ms: int = 0  # wall clock, milliseconds since the epoch
    tasks_completed: int = 0
    gauntlet_kills_proven: int = 0
    duels_won: int = 0
    last_error: str | None = None


class RepoProfile(BaseModel):
    """How to work in one repository. The commands are run by us, in any worktree, with paths relative to it."""

    root_path: str
    is_existing_repo: bool = False
    base_branch: str = "main"
    integration_branch: str = "main"
    primary_language: str = "python"
    test_command: list[str] = Field(default_factory=lambda: ["uv", "run", "pytest", "-v"])
    lint_command: list[str] = Field(default_factory=list)
    file_tree_summary: str = ""
    key_files: list[str] = Field(default_factory=list)
    setup_command: list[str] = Field(default_factory=list)  # added: run once in a new worktree, may use the network
    stack: Stack = "python"  # added
    attack_glob: str = "tests/test_gauntlet_*.py"  # added: where attack tests go so the test command finds them
    uncommitted_files: int = 0  # added: changes of the user's that this build does not see


class WorktreeTask(BaseModel):
    node_id: str  # "foundation", "assembly", or a short kebab-case name
    title: str
    wave: int = 1  # 0 is the foundation
    role: Role = "worker"
    depends_on: list[str] = Field(default_factory=list)
    owned_globs: list[str] = Field(default_factory=list)  # POSIX, relative to the repository; ** spans folders
    instructions: str
    acceptance_checks: list[str] = Field(default_factory=list)
    assigned_builder: AgentId = AgentId.CLAUDE
    assigned_reviewer: AgentId = AgentId.GPT
    is_duel: bool = False
    status: NodeStatus = NodeStatus.PENDING
    bounce_count: int = 0
    max_bounces: int = 2
    branch_name: str = ""
    worktree_path: str = ""
    commit_sha: str | None = None
    files_changed: list[str] = Field(default_factory=list)
    last_failure_summary: str | None = None
    blurb: str = ""  # added: what this part does, in one plain sentence for whoever is watching
    high_risk: bool = False  # added: the architect suggests a duel; the user decides at the gate


class ExecutionPlan(BaseModel):
    run_id: str
    entry_kind: PipelineEntryKind
    project_name: str
    summary: str
    repo: RepoProfile
    tasks: list[WorktreeTask]
    mode: ArenaMode = ArenaMode.WARROOM
    packages: list[str] = Field(default_factory=list)  # added: third-party packages we will install

    def task(self, node_id: str) -> WorktreeTask:
        return next(t for t in self.tasks if t.node_id == node_id)


class GateDecision(BaseModel):
    """What the user said at the launch gate."""

    approved: bool
    duels: list[str] = Field(default_factory=list)  # node ids; replaces what the plan had
    constraints: list[str] = Field(default_factory=list)  # rules added at the gate


class ProofFailure(BaseModel):
    """Something broke, and we watched it break: our own run of `test_command` ended with `exit_code`."""

    reproducer_file: str  # relative to the worktree; "" when the project's own tests failed
    test_command: list[str]
    exit_code: int
    stdout_tail: str
    stderr_tail: str
    root_cause_summary: str  # one line a person can read
    tests_failed: int = 0  # added


class GauntletVerdict(BaseModel):
    node_id: str
    builder: AgentId
    reviewer: AgentId
    attempt: int
    passed: bool
    scope_violation_files: list[str] = Field(default_factory=list)
    proven_failures: list[ProofFailure] = Field(default_factory=list)
    ignored_unproven_notes: list[str] = Field(default_factory=list)
    reviewer_summary: str = ""
    tests_run: int = 0  # added
    attack_files: list[str] = Field(default_factory=list)  # added: kept in the repository once the part passes
    reviewed: bool = True  # added: False if nobody could attack it (all others offline); the debrief says so


class DuelCellResult(BaseModel):
    attacker: AgentId
    defender: AgentId
    passed: bool
    tests_run: int = 0
    tests_failed: int = 0
    failure_excerpt: str = ""


class DuelOutcome(BaseModel):
    node_id: str
    contestants: list[AgentId]
    matrix: list[DuelCellResult] = Field(default_factory=list)
    pass_rates: dict[str, float] = Field(default_factory=dict)  # agent -> 0..1
    median_latency_ms: dict[str, float] = Field(default_factory=dict)
    winner: AgentId
    winning_branch: str
    archive_dir: str = ""
    winning_worktree: str = ""  # added
    decided_by: str = ""  # added: one plain sentence
    open_failures: list[ProofFailure] = Field(default_factory=list)  # added: what still breaks the winner


class WorkspaceTurnResult(BaseModel):
    """How a turn with write access ended. What it changed is read from git, never from here."""

    agent: AgentId
    ok: bool
    rate_limited: bool = False
    auth_error: bool = False
    summary: str = ""
    files_touched: list[str] = Field(default_factory=list)
    commands_run: list[str] = Field(default_factory=list)
    error_message: str | None = None
    duration_ms: int = 0
    retry_at_ms: int | None = None  # added: when the CLI says the limit resets, wall clock


class BuildDebrief(BaseModel):
    run_id: str
    entry_kind: PipelineEntryKind
    project_name: str
    output_repo_path: str
    final_branch: str
    all_tests_passed: bool
    total_tests_passed: int = 0
    merged_nodes: list[str] = Field(default_factory=list)
    escalated_nodes: list[str] = Field(default_factory=list)
    gauntlet_verdicts: list[GauntletVerdict] = Field(default_factory=list)
    duel_outcomes: list[DuelOutcome] = Field(default_factory=list)
    provider_stats: list[ProviderQuotaState] = Field(default_factory=list)
    directives_honored: list[str] = Field(default_factory=list)
    pr_summary_path: str | None = None
    commits: list[str] = Field(default_factory=list)  # added: "sha subject", oldest first
    how_to_run: str = ""  # added: one command, or what to open
    blocked_nodes: list[str] = Field(default_factory=list)  # added: never started
    unreviewed_nodes: list[str] = Field(default_factory=list)  # added: joined without an attack


class PartDraft(BaseModel):
    """One part, as the architect writes it down."""

    node_id: str = Field(description="Short kebab-case name, such as 'rate-limit'. Not 'foundation' or 'assembly'.")
    title: str = Field(description="At most 3 plain words.")
    blurb: str = Field(description="What it does, for somebody who does not write code. At most 14 words.")
    depends_on: list[str] = Field(description="node_ids of parts whose code this one imports. Usually empty.")
    owned_globs: list[str] = Field(description="Every file it may create or change, its tests included.")
    instructions: str = Field(description="Everything its builder needs, with exact names and signatures.")
    acceptance_checks: list[str] = Field(description="Facts a test can check. 3 to 6.")
    kind: Literal["logic", "data", "interface"] = Field(description="Decides who builds it.")
    high_risk: bool = Field(description="True for at most one part: the one where a subtle bug would hurt most.")


class PlanDraft(BaseModel):
    """What the architect returns. The scheduler turns it into an ExecutionPlan."""

    project_name: str = Field(description="kebab-case, usable as a folder name.")
    summary: str = Field(description="What will exist when this is done, in two plain sentences.")
    stack: Literal["python", "node"]
    packages: list[str] = Field(description="Third-party packages that are really needed. Prefer none.")
    foundation_globs: list[str] = Field(description="The shared interface files everything else imports.")
    foundation_instructions: str = Field(description="Exact shared types and signatures, in code.")
    parts: list[PartDraft] = Field(min_length=1, max_length=6)
    assembly_globs: list[str] = Field(description="Entry point, README and end-to-end test.")
    assembly_instructions: str
    how_to_run: str = Field(description="The one command that starts the finished thing.")
