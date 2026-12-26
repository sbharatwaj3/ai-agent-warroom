# MASTER UPGRADE PROMPT: CRUCIBLE v2 — End-to-End Multi-AI Ideation, Foundry Build & Hostile Gauntlet Router

> **EXECUTION DIRECTIVE FOR CLAUDE CODE:**
> You are upgrading the **existing, working `crucible` v1 repository in-place** to **CRUCIBLE v2**.
> This document is the **finalized, approved upgrade specification**. Per `superpowers:using-superpowers` user-instruction precedence, **skip `superpowers:brainstorming` Q&A** unless you hit an unresolvable toolchain conflict.
> **Non-Regression Rule:** Every existing v1 feature (`crucible doctor`, `crucible run`, `crucible replay`, `crucible history`, `crucible export`, all 4 visual modes, Whisper Bar, and all v1 tests) MUST remain intact and passing throughout this upgrade.
> Execute Waves 0 → 3 in strict sequence using the Superpowers skills below. Prioritize **real git worktree execution, real Proof-or-Shut-Up test verification, clean quota failover, and flagship Act II Factory Floor visuals**.

---

## 1. Required Skills & 4-Wave Upgrade Lifecycle

Invoke these Superpowers skills explicitly at each wave—do not skip TDD, code review, visual critique, or verification gates:

1. **Wave 0 — Existing Repo Audit, Write-Mode CLI Verification & Additive Frozen Contracts (Single Context, `main`)**
   - Inspect the existing repository structure (`src/crucible/`, `tests/`, `pyproject.toml`, `CLAUDE.md`, `docs/cli-flags-verified.md`) and run `uv run pytest -v` to confirm v1 baseline is 100% green before making changes.
   - Verify **workspace-write & sandbox flags** on the installed binaries by running `claude --help`, `agy --help`, and `codex exec --help`, and append a **Write-Mode Flags** section to `docs/cli-flags-verified.md` (confirming exact flags for Claude `--permission-mode acceptEdits` / `--allowedTools` / `--max-turns`, Codex `--sandbox workspace-write` / `-C <dir>`, and Antigravity `--sandbox` / `--mode=auto` or verified equivalent).
   - Update `CLAUDE.md` (Section 9) and save this spec to `docs/superpowers/specs/crucible-v2-spec.md`.
   - **Additively** create `src/crucible/contracts/foundry.py`, append `invoke_workspace(...)` (with a safe default or protocol extension) to `src/crucible/contracts/interfaces.py`, and add new Act II event types to `src/crucible/contracts/events.py` WITHOUT breaking any existing v1 contract imports or tests.
   - Add `tests/test_foundry_contracts.py`, verify `uv run pytest -v` passes (both v1 + new contract tests), and commit to `main` (`chore: freeze crucible v2 foundry and gauntlet contracts`).
2. **Wave 1A — Detailed Upgrade Plan (`superpowers:writing-plans`)**
   - Invoke `superpowers:writing-plans` to write `docs/superpowers/plans/crucible-v2-plan.md`.
   - Partition Wave 1 into **4 strictly disjoint workstreams** (Agents 1–4 in Section 5) plus **Wave 2 (CLI/Runtime Integration & E2E)** and **Wave 3 (Act II Art-Direction & Visual Self-Critique)**.
3. **Wave 1B — Isolated Worktrees (`superpowers:using-git-worktrees`)**
   - Create 4 isolated branches/worktrees rooted at the Wave 0 commit:
     - `wt-v2-providers` (`feat/v2-write-providers`) → Agent 1 (Workspace-Write CLI Runners + Quota Failover + Mock Workspace Harness)
     - `wt-v2-git-gauntlet` (`feat/v2-git-gauntlet`) → Agent 2 (Git Worktree Manager + Diff-Scope Guard + Hostile Proof-or-Shut-Up QA + Selective Duel Runner)
     - `wt-v2-foundry` (`feat/v2-foundry-scheduler`) → Agent 3 (Architect DAG Planner + Existing-Repo Mapper + Async DAG Scheduler + SQLite Checkpoint/Resume + Live Whisper Steering)
     - `wt-v2-tui` (`feat/v2-factory-tui`) → Agent 4 (Launch Gate Modal + Act II Animated Factory Floor DAG Canvas + 3×3 Duel Kill Matrix + Quota Strip + Build Debrief Screen)
4. **Wave 1C — Parallel Execution (`superpowers:dispatching-parallel-agents` + `superpowers:subagent-driven-development`)**
   - Dispatch all 4 workstreams concurrently via `superpowers:dispatching-parallel-agents` using `superpowers:subagent-driven-development`.
   - Every subagent MUST strictly enforce `superpowers:test-driven-development` (RED → GREEN → REFACTOR) and keep all v1 tests green.
   - If a TUI design skill (e.g., `tui-design-skill`) is installed, Agent 4 MUST invoke it before writing Act II widgets/TCSS.
   - If any Windows `git worktree` lock, subprocess encoding, or async Textual bug occurs, invoke `superpowers:systematic-debugging`.
5. **Wave 1D — Contract & Non-Regression Code Review (`superpowers:requesting-code-review`)**
   - Review every worktree before merging into `main`. Reject any worktree that modified `src/crucible/contracts/` or edited another agent's files.
6. **Wave 2 — End-to-End Integration (`ship`, `build`, `feat`, `resume`)**
   - Merge all 4 worktrees into `main`.
   - Upgrade `src/crucible/cli.py` and `src/crucible/runtime.py` to wire all 4 new commands (`ship`, `build`, `feat`, `resume`) plus Launch Gate handoff between Act I (War Room) and Act II (Foundry + Gauntlet).
   - Write `tests/test_v2_e2e.py` exercising real temporary `git` repositories through:
     1. Full `crucible ship --mock --auto-ship` (Ideate → Contracts → Parallel Worktrees → Hostile Gauntlet bounce & pass → Merge → Final Repo).
     2. `crucible build <spec.md> --mock --duel <node>` (Spec → DAG → 3-way Duel Kill Matrix → Winner Merged).
     3. `crucible feat "<feature>" --repo <tmp_repo> --mock` (Existing Repo → Isolated Worktree → Hostile Proof-or-Shut-Up QA → Verified Feature Branch without mutating `main`).
     4. `crucible resume <run_id>` recovering cleanly after simulated mid-DAG interruption.
7. **Wave 3 — Act II Visual Art-Direction & Self-Critique Pass (MANDATORY)**
   - Extend `scripts/capture_views.py` to capture Textual SVGs at both `100x30` and `160x44` of:
     1. **Launch Gate Modal** (transitioning from Act I Champion Blueprint into Act II DAG preview with Duel Node toggles).
     2. **Act II Factory Floor DAG** (`warroom` mode: nodes simultaneously in `MERGED`, `BUILDING`, `GAUNTLET` with active crimson attack beam, and `BOUNCED`, plus Quota Strip & Whisper Bar).
     3. **Selective Duel 3×3 Kill Matrix** (Claude vs. Gemini vs. Codex attack-suite pass/fail grid + Braille latency race bars).
     4. **Existing-Repo `feat` Mode View** (showing repo file map + diff scope guard + verified branch output).
     5. **Final Build Debrief Screen** (commit log, test pass totals, provider workload/quota split, bounce/duel scoreboard, and repo path).
   - Inspect every captured SVG critically for spacing, alignment, readability, and animation clarity. Fix visual flaws, re-capture, and confirm polish.
8. **Final Verification & Finish**
   - Invoke `superpowers:verification-before-completion`: run `uv run pytest -v`, `uv run ruff check .`, and confirm `uv run crucible doctor` + `uv run crucible ship "demo" --mock --auto-ship` succeed end-to-end.
   - Invoke `superpowers:finishing-a-development-branch` to clean up temporary worktrees and report exact launch commands.

---

## 2. CRUCIBLE v2 Unified Architecture & User Experience

CRUCIBLE v2 turns your existing ideation War Room into a **complete daily multi-AI software router** across **Claude (`claude`)**, **Gemini (`agy`)**, and **GPT (`codex`)**.

### 2.1 Four Seamless Entry Commands (All Sharing One Engine & Replay Store)
1. **`crucible run "<topic>"`** *(Preserved v1)* — Pure 5-round War Room Ideation; stops at `CHAMPION_BLUEPRINT.md`.
2. **`crucible ship "<topic>" [--auto-ship] [--duel <module>]... [--out <dir>] [--mode ...] [--mock]`** — Runs Act I (5-round War Room Debate) → pauses at the **Launch Gate** (`[Enter] Build Repo`, `[E] Edit Blueprint`, `[D] Mark Duel Nodes`, `[Q] Stop Here`) → transitions seamlessly on the same screen into Act II (**Foundry DAG Build + Hostile Gauntlet QA**) → writes a complete, tested Git repository to `--out` (default `./crucible_builds/<slug>/`). Passing `--auto-ship` skips the Launch Gate for full unattended overnight runs.
3. **`crucible build <spec_or_blueprint.md> [--out <dir>] [--duel <module>]... [--mode ...] [--mock]`** — Skips Act I ideation when you already have a spec or prompt and jumps directly into Act II Foundry + Hostile Gauntlet.
4. **`crucible feat "<feature description>" [--repo .] [--branch <name>] [--duel <module>]... [--mode ...] [--mock]`** — Routes an **existing Git repository** through CRUCIBLE:
   - Maps the existing codebase's directory tree, language/test runner (`pytest`, `cargo test`, `npm test`, `go test`), and key module boundaries.
   - Never mutates the user's current dirty working tree or `main` directly—creates a clean integration branch (`crucible/<slug>`) plus isolated module worktrees.
   - Runs parallel multi-model implementation + Hostile Cross-Model Proof-or-Shut-Up QA + existing regression suite verification.
   - Leaves a clean, squashed-or-structured verified feature branch ready for `git merge` or PR creation (plus a Markdown `PR_SUMMARY.md`).
5. **`crucible resume <run_id|latest>`** — Resumes any interrupted, rate-limited, or escalated Foundry run directly from its SQLite DAG checkpoint without re-running already-merged worktrees.

### 2.2 Foundry Backbone + Hostile Gauntlet + Selective Duel Semantics

**Phase A — Architect Decomposition & Frozen Contracts (`Wave 0`)**
- An Architect pass inspects the blueprint (or existing repo map for `feat`) and emits a validated `ExecutionPlan` DAG:
  - `setup_node` (`Wave 0`): Initializes repo/branch, installs deps, writes **strictly frozen shared contracts/interfaces** and a baseline smoke test, commits to integration branch.
  - `worker_nodes` (`Wave 1..N`): Parallel module tasks with **strictly disjoint `owned_globs`** (e.g. `src/app/engine/**`, `tests/test_engine.py`) and explicit `depends_on` edges.
  - `duel_nodes` (optional): Any module flagged via `--duel <id>`, toggled at the Launch Gate, or auto-flagged by the Architect as `high_risk=True` runs as a **3-Way Competitive Duel** instead of a single builder.
  - `integration_node` (final wave): Wires modules together, runs full E2E test suite + linter + build verification.

**Phase B — Smart Role Routing & Automatic Quota Failover**
Default provider affinity (overridable via `--assign` or automatic failover):
- **Claude (`claude`):** System Architect, Frozen Contracts (`Wave 0`), TUI/Frontend Craft, Final Integration.
- **Codex (`codex`):** Core Algorithms/Backend Logic, Hostile QA / Fuzzing Reviewer, Performance Optimization.
- **Gemini (`agy`):** Data/Schema/API Modules, Web-Grounded Dependency Research, Cross-Model Independent Reviewer, Parallel Worker Overflow.
- **Automatic Quota Failover (`QuotaTracker`):** If any provider returns a rate-limit, quota-exhausted, or expired-auth error mid-run, the scheduler immediately marks that provider `COOLDOWN` (with backoff timestamp), emits a `provider_cooldown` event onto the live Quota Strip, and automatically reassigns pending/bounced tasks to the remaining healthy providers—ensuring a run never stalls at 75% overnight.

**Phase C — Strict Diff-Scope Enforcement (`worktree_mgr.py`)**
- Before a completed worker branch even reaches QA, the orchestrator inspects `git diff --name-only <base>..HEAD` inside that worktree.
- If the agent modified ANY file outside its assigned `owned_globs` (e.g. touching frozen contracts or a sibling module), the diff is **automatically rejected** with an explicit `SCOPE_VIOLATION` bounce before wasting reviewer tokens.

**Phase D — Hostile Cross-Model Gauntlet ("Proof-or-Shut-Up" QA)**
- **Ironclad Independence Rule:** A module's Hostile Reviewer MUST ALWAYS be a **different provider** than its Builder (`reviewer != builder`, falling back to another healthy provider if one is in cooldown).
- **Proof-or-Shut-Up Rule:** The Hostile Reviewer checks out the builder's worktree and attempts to break it (edge cases, bad inputs, concurrency races, security holes, contract mismatches, missing requirements). The reviewer is **forbidden from rejecting a branch on vague prose opinions**—a `REJECT` verdict is ONLY accepted by the orchestrator if the reviewer writes a **real executable test or check** (`gauntlet_attack_<node>.py` / test file) and the orchestrator independently executes it inside the worktree and confirms a **real non-zero failure exit code**!
- **Bounded Bounce Loop (Max 2 Bounces):**
  - On a proven failure, the worktree visibly flashes `BOUNCED` in the TUI and returns to the Builder with the exact failing test file and stack trace attached.
  - After **2 failed bounce cycles**, the orchestrator refuses to infinite-loop: it triggers one cross-model **Triage Patch** (3rd provider inspects builder + attacker diff) or cleanly marks the node `ESCALATED`, preserves the worktree + failing reproducer test on disk, and alerts the user in the Debrief Screen.

**Phase E — Selective 3-Way Duel Nodes (`is_duel=True`)**
For any module marked as a Duel:
1. All 3 providers (`claude`, `gemini`, `codex`) spin up 3 isolated worktrees from the same base commit and build competing implementations of that single module against the frozen contracts.
2. **Cross-Attack Phase:** Each provider writes an adversarial test/fuzz suite targeting the contract and the rivals' implementations.
3. **3×3 Kill Matrix Execution:** The orchestrator runs *all 3 attack suites* + a deterministic benchmark (execution latency + peak RSS memory) against *all 3 implementations*—displaying the live 3×3 matrix in the TUI.
4. **Winner Selection:** Ranked strictly by (1) highest pass rate across all test suites, (2) zero lint/type errors, (3) lowest median latency. Only the winning worktree merges into the integration branch; the 2 losing implementations are archived into `.crucible_duels/<node_id>/` for inspection.

**Phase F — Live Whisper Bar During Act II**
The Whisper Bar remains active throughout the entire Foundry + Gauntlet run:
- **`Enter` (Soft Directive):** Appends a binding engineering directive (`"Use SQLite WAL mode"`, `"Keep dependencies minimal"`) injected into all queued nodes, upcoming Gauntlet reviews, and any bounced retries.
- **`!<directive>` (Hard Steer):** Gracefully pauses or cancels active non-merged worker tasks matching the current wave (or a named node like `!wt-tui switch to 2-column layout`), injects the directive, and re-runs cleanly without discarding already-merged worktrees.

---

## 3. Verified Workspace-Write CLI Rules (Agent 1)

Preserve all existing v1 read-only `invoke_structured(...)` behavior untouched, and add `invoke_workspace(...)` with real sandboxed workspace editing per `docs/cli-flags-verified.md`:

1. **Claude (`claude`):**
   - Run with `cwd=worktree_path`, `--output-format stream-json --verbose --include-partial-messages --permission-mode acceptEdits --max-turns <budget>` and scoped `--allowedTools` (file read/write/edit + test execution inside worktree; never `--bare`; scrub `ANTHROPIC_API_KEY` and `CLAUDECODE`; always inspect `is_error == True`).
2. **Codex (`codex exec`):**
   - Run with `-C <worktree_path> --sandbox workspace-write --json --skip-git-repo-check --ephemeral` (verify exact write flag via `codex exec --help` in Wave 0; never rely on deprecated `--full-auto` if removed). Parse live JSONL tool/command/file events to stream into the TUI.
3. **Antigravity (`agy`, fallback `gemini`):**
   - Run with `cwd=worktree_path`, `--output-format stream-json --sandbox --mode=auto` (verify exact autonomous-edit flag via `agy --help` in Wave 0). Stream live `step_update` file edits and test runs into the TUI.
4. **Windows Resilience:**
   - Pass long prompts via UTF-8 `stdin` or a temporary prompt file inside the system temp dir (outside the git repo so it never pollutes `git status`!) to prevent `WinError 206`.
   - Force `PYTHONUTF8=1` and UTF-8 pipe decoding.
   - Clean process-tree termination on Hard Steer / timeout.

---

## 4. Frozen Additive Contracts (`src/crucible/contracts/foundry.py`) — Commit in Wave 0

Create `src/crucible/contracts/foundry.py` in Wave 0 without breaking any existing v1 contract files:

```python
from __future__ import annotations
from enum import Enum
from pydantic import BaseModel, Field
from .models import AgentId, ArenaMode

class PipelineEntryKind(str, Enum):
    SHIP = "ship"           # Act I Ideate -> Launch Gate -> Act II Build
    BUILD = "build"         # Spec/Blueprint -> Act II Build
    FEAT = "feat"           # Existing Repo -> Isolated Feature Branch + Gauntlet

class NodeStatus(str, Enum):
    PENDING = "PENDING"
    CONTRACT = "CONTRACT"
    BUILDING = "BUILDING"
    DUELING = "DUELING"
    GAUNTLET = "GAUNTLET"
    BOUNCED = "BOUNCED"
    TRIAGE = "TRIAGE"
    MERGED = "MERGED"
    ESCALATED = "ESCALATED"
    FAILED = "FAILED"

class ProviderQuotaStatus(str, Enum):
    HEALTHY = "HEALTHY"
    BUSY = "BUSY"
    COOLDOWN = "COOLDOWN"
    OFFLINE = "OFFLINE"

class ProviderQuotaState(BaseModel):
    agent: AgentId
    status: ProviderQuotaStatus = ProviderQuotaStatus.HEALTHY
    cooldown_until_ms: int = 0
    tasks_completed: int = 0
    gauntlet_kills_proven: int = 0
    duels_won: int = 0
    last_error: str | None = None

class RepoProfile(BaseModel):
    root_path: str
    is_existing_repo: bool = False
    base_branch: str = "main"
    integration_branch: str = "main"
    primary_language: str = "python"
    test_command: list[str] = Field(default_factory=lambda: ["uv", "run", "pytest", "-v"])
    lint_command: list[str] = Field(default_factory=list)
    file_tree_summary: str = ""
    key_files: list[str] = Field(default_factory=list)

class WorktreeTask(BaseModel):
    node_id: str                           # e.g. "wave0-contracts", "mod-engine", "integration"
    title: str
    wave: int = 1
    role: str = "worker"                   # "contracts" | "worker" | "duel" | "integration"
    depends_on: list[str] = Field(default_factory=list)
    owned_globs: list[str] = Field(default_factory=list)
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

class ExecutionPlan(BaseModel):
    run_id: str
    entry_kind: PipelineEntryKind
    project_name: str
    summary: str
    repo: RepoProfile
    tasks: list[WorktreeTask]
    mode: ArenaMode = ArenaMode.WARROOM

class ProofFailure(BaseModel):
    reproducer_file: str
    test_command: list[str]
    exit_code: int
    stdout_tail: str
    stderr_tail: str
    root_cause_summary: str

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
    pass_rates: dict[str, float] = Field(default_factory=dict)   # agent_id -> 0.0..1.0
    median_latency_ms: dict[str, float] = Field(default_factory=dict)
    winner: AgentId
    winning_branch: str
    archive_dir: str = ""

class WorkspaceTurnResult(BaseModel):
    agent: AgentId
    ok: bool
    rate_limited: bool = False
    auth_error: bool = False
    summary: str = ""
    files_touched: list[str] = Field(default_factory=list)
    commands_run: list[str] = Field(default_factory=list)
    error_message: str | None = None
    duration_ms: int = 0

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
```

Also additively extend `src/crucible/contracts/interfaces.py` with `invoke_workspace(...)` on `AgentProvider` (accepting `cwd: str`, `prompt: str`, `owned_globs: list[str]`, `max_turns: int`, `timeout_seconds: int`, `on_event: EventCallback`, returning `WorkspaceTurnResult`) and document the new Act II `ArenaEvent.event_type` values in `events.py`:
`"launch_gate_ready"`, `"plan_created"`, `"node_status"`, `"node_tool_activity"`, `"scope_violation"`, `"gauntlet_attack"`, `"gauntlet_verdict"`, `"duel_started"`, `"duel_cell_result"`, `"duel_winner"`, `"provider_cooldown"`, `"node_merged"`, `"node_escalated"`, `"build_completed"`.

---

## 5. Repository Expansion & Strictly Disjoint Agent Ownership (Wave 1)

```text
src/crucible/
├── contracts/                  # WAVE 0 FROZEN — READ-ONLY FOR WAVE 1 AGENTS
│   ├── models.py               # (v1 preserved)
│   ├── events.py               # (v1 preserved + Act II event doc/helpers)
│   ├── interfaces.py           # (v1 preserved + invoke_workspace protocol)
│   └── foundry.py              # NEW Wave 0 frozen contracts
├── providers/                  # AGENT 1 ONLY (additive upgrades)
│   ├── base.py                 # Add cwd, temp-prompt-file, cancel tree helper
│   ├── claude_cli.py           # Add invoke_workspace + rate-limit classifier
│   ├── agy_cli.py              # Add invoke_workspace + rate-limit classifier
│   ├── codex_cli.py            # Add invoke_workspace + rate-limit classifier
│   ├── quota.py                # NEW: ProviderQuotaState tracker + cooldown/failover picker
│   └── mock_provider.py        # Add realistic mock invoke_workspace (writes real files & tests in tmp worktrees!)
├── foundry/                    # SPLIT CLEANLY BETWEEN AGENT 2 & AGENT 3
│   ├── __init__.py
│   ├── worktree_mgr.py         # AGENT 2 ONLY: real git worktree create/merge/cleanup + owned_globs diff guard
│   ├── gauntlet.py             # AGENT 2 ONLY: Proof-or-Shut-Up QA verifier + bounded bounce + 3-way Duel runner
│   ├── repo_mapper.py          # AGENT 3 ONLY: Existing-repo analyzer for `crucible feat` (detects stack/tests/modules)
│   ├── architect.py            # AGENT 3 ONLY: Blueprint/Spec/Feat -> validated disjoint ExecutionPlan DAG
│   ├── scheduler.py            # AGENT 3 ONLY: Async DAG wave runner, role affinity, quota failover, Whisper steering
│   └── checkpoints.py          # AGENT 3 ONLY: SQLite DAG checkpoint save/load for `crucible resume`
├── tui/                        # AGENT 4 ONLY (additive upgrades preserving all v1 screens & 4 modes)
│   ├── launch_gate.py          # NEW: Act I -> Act II Launch Gate Modal (edit blueprint, toggle Duel nodes, approve)
│   ├── factory_canvas.py       # NEW: Animated Act II Factory Floor DAG + Attack Beams + 3x3 Duel Kill Matrix
│   ├── quota_widgets.py        # NEW: Live Provider Quota/Cooldown Strip + Build Diff Ticker
│   ├── debrief_screen.py       # NEW: Final Build Debrief Screen (commits, tests, bounces, duels, PR summary)
│   ├── screens.py              # Wire seamless Act I -> Launch Gate -> Act II -> Debrief transitions
│   └── crucible.tcss           # Additive styling for Act II Factory Floor across all 4 modes
├── cli.py                      # WAVE 2: Add `ship`, `build`, `feat`, `resume` commands
└── runtime.py                  # WAVE 2: Wire end-to-end pipelines + Act II replay
```

**IRONCLAD RULE:** Wave 1 agents MUST NOT edit `src/crucible/contracts/`, `pyproject.toml`, `cli.py`, `runtime.py`, or any file assigned to another agent.

---

## 6. Parallel Agent Specifications (Wave 1)

### Agent 1 — Workspace-Write Providers, Quota Failover & Mock Builder (`src/crucible/providers/`)
- Implement `invoke_workspace(...)` on `claude_cli.py`, `agy_cli.py`, and `codex_cli.py` using the verified flags recorded in `docs/cli-flags-verified.md`, emitting live `node_tool_activity` events (`EDIT src/foo.py`, `RUN pytest`, `SEARCH ...`) as NDJSON lines stream in.
- Detect rate limits (`429`, `"usage limit"`, `"rate limit"`, `"quota"`, `"too many requests"`) and auth expiry (`is_error: true` + auth strings) reliably into `WorkspaceTurnResult.rate_limited` / `auth_error`.
- Implement `quota.py` (`QuotaManager`): tracks `ProviderQuotaState` per agent, enforces cooldown windows, selects optimal fallback providers while preserving the `reviewer != builder` invariant whenever ≥ 2 providers are healthy.
- Upgrade `mock_provider.py` so `invoke_workspace(...)` actually creates real Python files and real `pytest` tests inside the real temporary git worktree (and on configurable mock scenarios, intentionally introduces a bug on attempt 1, gets caught by a real failing rival test in the Hostile Gauntlet, and fixes it on bounce 1!). That makes Wave 2 E2E tests exercise **real git worktrees and real pytest execution** with zero API token burn.
- **TDD Tests (`tests/test_v2_providers.py`):** Rate-limit detection fixtures, env scrubbing on write-mode calls, `QuotaManager` cooldown + failover preserving `reviewer != builder`, and real-file `MockProvider.invoke_workspace` verification.

### Agent 2 — Real Git Worktrees, Diff-Scope Guard, Hostile Gauntlet & Duel Arena (`src/crucible/foundry/worktree_mgr.py`, `gauntlet.py`)
- **`worktree_mgr.py` (`WorktreeManager`):**
  - Creates isolated branches & git worktrees under `<repo>/.crucible_wt/<node_id>` (auto-adding `.crucible_wt/` to `.git/info/exclude` so it never pollutes `git status`!).
  - Enforces **Diff-Scope Guard**: runs `git diff --name-only <base>..HEAD` (plus untracked non-ignored files), matches POSIX-normalized paths against `task.owned_globs`, and returns any out-of-bounds files as `scope_violation_files` before QA runs.
  - Handles clean fast-forward or `--no-ff` merges back to the integration branch, auto-commits uncommitted agent changes with structured commit messages, and includes Windows-safe worktree removal with retry/backoff for transient file locks.
- **`gauntlet.py` (`GauntletEngine` + `DuelEngine`):**
  - **Proof-or-Shut-Up Hostile QA:** Checks out the builder's worktree, instructs the rival provider (`reviewer != builder`) to write executable attack tests inside a designated test path (`tests/gauntlet_<node_id>_*.py`). Then **independently runs the repo's real test runner** in a subprocess against those attack tests:
    - If all tests exit `0`, any vague text complaint is downgraded to `ignored_unproven_notes` and the branch **PASSES**!
    - Only if a test exits non-zero does it construct a verified `ProofFailure` and emit `passed=False` (`BOUNCED`) with the exact failing test file & stderr/stdout attached for the builder's fix turn.
    - Also runs the full existing test suite so regressions in existing code are automatically caught as proven failures.
  - **Selective 3-Way Duel Runner (`DuelEngine`):** Spins up 3 sibling worktrees (`duel-<node>-claude`, `duel-<node>-gemini`, `duel-<node>-gpt`), builds all 3 in parallel, has each write an attack suite, executes the full **3×3 Kill Matrix** + `time.perf_counter()` median latency benchmark, emits live `duel_cell_result` events per cell, merges ONLY the winner, and archives the 2 losing diffs under `.crucible_duels/<node_id>/`.
- **TDD Tests (`tests/test_v2_git_gauntlet.py`):** Real temporary `git` repo tests for worktree isolation, `SCOPE_VIOLATION` detection, Proof-or-Shut-Up ignoring unproven prose vs. bouncing on a real failing pytest file, max-2-bounce cap, and full 3×3 Duel Kill Matrix winner selection.

### Agent 3 — Architect Planner, Repo Mapper, Async DAG Scheduler & Checkpoints (`src/crucible/foundry/repo_mapper.py`, `architect.py`, `scheduler.py`, `checkpoints.py`)
- **`repo_mapper.py`:** Scans an existing repository for `crucible feat`, automatically detecting `git` status, primary language, test runner (`uv run pytest`, `pytest`, `cargo test`, `npm test`, `go test`), linter, directory tree (ignoring `.git`, `node_modules`, `.venv`, `target`), and key entry-point files. Refuses to clobber dirty `main`—creates a dedicated `crucible/<slug>` integration branch cleanly.
- **`architect.py`:** Uses the Architect provider (`claude` default, with failover) to convert a `CHAMPION_BLUEPRINT.md`, a `--spec` file, or a `RepoProfile + feature prompt` into a strict JSON `ExecutionPlan` DAG. Validates:
  - Acyclic DAG (topological sort check),
  - Strictly non-overlapping `owned_globs` within the same parallel wave,
  - `assigned_reviewer != assigned_builder` on every task,
  - Explicit `--duel` overrides applied cleanly.
- **`scheduler.py` (`FoundryScheduler`):**
  - Executes the DAG wave-by-wave using `asyncio`, running parallel worktrees concurrently across Claude, Gemini, and Codex.
  - Runs each completed node through `WorktreeManager` diff-scope check → `GauntletEngine` Proof-or-Shut-Up QA → up to 2 bounce fixes → optional 3rd-provider Triage Patch → clean merge (or `ESCALATED` preservation if still failing).
  - Integrates `QuotaManager` for automatic mid-run provider cooldown & failover.
  - Integrates live **Whisper Bar** directives (soft directives queued to pending/bounced tasks; `!hard steer` cancels active unmerged tasks cleanly and restarts them with the directive baked in).
  - Generates `PR_SUMMARY.md` in `feat` mode (diff summary, test results, gauntlet catches, branch merge instructions).
- **`checkpoints.py`:** Extends CRUCIBLE's SQLite store with `foundry_runs`, `foundry_tasks`, and `foundry_verdicts` tables so `crucible resume <run_id>` picks up directly from the last `MERGED` wave cleanly.
- **TDD Tests (`tests/test_v2_foundry.py`):** Acyclic DAG validation, overlapping-glob rejection, `repo_mapper` detection on Python/Rust/Node fixtures, full async scheduler wave execution with simulated bounce + quota failover + Hard Steer interrupt, and SQLite checkpoint resume round-trip.

### Agent 4 — Act II Factory Floor TUI, Launch Gate & Duel Matrix (`src/crucible/tui/`)
Preserve ALL existing v1 War Room visuals and 4 modes (`warroom`, `tribunal`, `colosseum`, `studio`), and make Act II feel like an authentic, jaw-dropping live engineering command deck:
- **`launch_gate.py` (`LaunchGateScreen`):** Clean transition screen shown between Act I Champion Reveal and Act II Build: displays Champion title, planned module DAG preview, keyboard toggles (`d` to toggle any module into a **3-Way Duel**, `e` to edit/append constraints, `Enter` to ignite Foundry, `q` to stop with blueprint only).
- **`factory_canvas.py` (`FactoryFloorCanvas` + `DuelMatrixPanel`):**
  - Renders the live Dependency DAG visually with box-drawing dependency pipes (`──▶`, `╰─▶`), provider emblems (`Claude` amber sunburst, `Gemini` cyan star, `Codex` emerald hex), crisp state chips (`CONTRACT`, `BUILDING`, `DUELING`, `GAUNTLET`, `BOUNCED 1/2`, `MERGED`, `ESCALATED`), live file-diff counts (`+4 files`), and animated crimson attack beams firing from the Hostile Reviewer pod into the defending module node during `GAUNTLET`!
  - Automatically slides open the **3×3 Duel Kill Matrix** panel whenever a Duel Node runs—displaying live attacker × defender cells (`PASS` emerald / `KILL` crimson with failure reason) alongside Braille median-latency race bars.
  - Adapts styling cleanly across all 4 modes (`warroom`, `tribunal`, `colosseum`, `studio`).
- **`quota_widgets.py`:** Compact top **Provider Quota Strip** showing real-time status (`CLAUDE: BUSY [2 merged]` | `GEMINI: HEALTHY [1 kill]` | `CODEX: COOLDOWN 4m`) and a scrolling **Live Build & Test Ticker** showing real files edited and pytest runs.
- **`debrief_screen.py` (`BuildDebriefScreen`):** Clean executive finish screen showing Output Repo Path, Final Branch, Total Tests Passed, Provider Scoreboard (Modules Built / Bugs Proven / Duels Won), Escalated Warnings (if any), and 1-key `[P]` inspect `PR_SUMMARY.md`, `[R]` replay full Act I + Act II animation, `[Q]` quit.
- **TDD Tests (`tests/test_v2_tui.py`):** Async Textual `Pilot` tests verifying Launch Gate toggles, Act II DAG state transitions (`BUILDING` → `GAUNTLET` → `BOUNCED` → `MERGED`), Duel 3×3 Kill Matrix rendering, Quota Cooldown badge display, Whisper Bar live injection during Act II, and zero panics at `100x30` and `160x44`.

---

## 7. CLI Upgrades (`src/crucible/cli.py`)

Add these commands alongside the existing v1 commands (zero breaking changes to v1 CLI flags):
- `crucible doctor [--write-check]` — Existing v1 healthcheck, plus optional `--write-check` verifying each CLI can create/edit a file inside a temporary sandbox directory.
- `crucible ship "<topic>" [--domain ...] [--constraint "..."]... [--kill "..."]... [--mode warroom|tribunal|colosseum|studio] [--duel <node>]... [--out <dir>] [--auto-ship] [--no-web] [--headless] [--mock]`
- `crucible build <spec_path> [--out <dir>] [--mode ...] [--duel <node>]... [--headless] [--mock]`
- `crucible feat "<feature>" [--repo .] [--branch <name>] [--mode ...] [--duel <node>]... [--headless] [--mock]`
- `crucible resume <run_id|latest> [--mode ...] [--headless] [--mock]`

---

## 8. Wave 3 Visual Art-Direction Checklist

Before completing the build, run `uv run python scripts/capture_views.py` and visually audit all Act II SVGs:
- DAG connector lines and node cards align cleanly with zero text clipping at `100x30` and `160x44`.
- Active Gauntlet attack beam, `BOUNCED` crimson flash, `MERGED` emerald lock, and `COOLDOWN` amber badge are unmistakable at a glance.
- 3×3 Duel Kill Matrix clearly separates attacker rows, defender columns, and Braille latency bars.
- Whisper Bar remains visually anchored and responsive in both Act I and Act II.

---

## 9. Updated `CLAUDE.md` Content (Merge into Existing `CLAUDE.md` in Wave 0)

```markdown
## CRUCIBLE v2 Foundry & Gauntlet Invariants
- Preserve 100% backward compatibility with v1 Ideation (`run`, `replay`, `history`, `export`, `doctor`) and all existing v1 tests.
- `src/crucible/contracts/` is FROZEN after Wave 0. Wave 1 parallel agents MUST NOT edit `src/crucible/contracts/`, `pyproject.toml`, `cli.py`, `runtime.py`, or sibling directories.
- Hostile QA Independence: `assigned_reviewer` MUST NEVER equal `assigned_builder` when >= 2 providers are healthy.
- Proof-or-Shut-Up Rule: A Hostile Reviewer CANNOT bounce a worktree with prose alone; the orchestrator MUST execute the reviewer's reproducer test and observe a real non-zero failure exit code.
- Bounded Bounces: Never exceed `max_bounces` (default 2) per worktree; escalate cleanly instead of infinite-looping.
- Existing-Repo Safety (`crucible feat`): NEVER mutate the user's current branch or dirty working tree directly; always isolate work inside `.crucible_wt/` (excluded via `.git/info/exclude`) and a dedicated `crucible/<slug>` integration branch.
- Subprocess Safety: Pass large prompts via stdin or external temp files (never inside the git worktree); scrub `ANTHROPIC_API_KEY` and `CLAUDECODE`; always check `is_error == true` on Claude output.

## Verification Commands
- Full test suite (v1 + v2): `uv run pytest -v`
- Lint: `uv run ruff check .`
- Doctor (with write sandbox check): `uv run crucible doctor --write-check`
- End-to-end mock demo (Ideate -> Build -> Gauntlet): `uv run crucible ship "demo tool" --mock --auto-ship`
- Visual capture pass (Wave 3): `uv run python scripts/capture_views.py`
```

---

## 10. Final Acceptance Criteria

- [ ] All v1 tests AND all new v2 unit/integration/E2E tests pass via `uv run pytest -v`, and `uv run ruff check .` reports zero errors.
- [ ] `crucible ship "<topic>" --mock --auto-ship` runs smoothly from Act I War Room → Act II Factory Floor DAG → real temporary Git worktrees → real Hostile Gauntlet bounce & fix → final tested repo + `BuildDebrief`.
- [ ] `crucible build <spec.md> --mock --duel <node>` executes a real 3×3 Duel Kill Matrix across 3 competing worktrees and merges only the fastest passing winner.
- [ ] `crucible feat "<feature>" --repo <tmp_repo> --mock` builds and hostile-tests a feature on an isolated `crucible/<slug>` branch without touching `main`, outputting `PR_SUMMARY.md`.
- [ ] `crucible resume <run_id>` cleanly recovers an interrupted DAG run from SQLite checkpoints, and `QuotaManager` automatically fails over when a provider hits cooldown.
- [ ] All Act II views (Launch Gate, Factory Floor DAG, 3×3 Duel Matrix, `feat` view, Debrief Screen) are visually audited via Wave 3 SVG captures at `100x30` and `160x44`.
