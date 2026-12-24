# MASTER EXECUTION PROMPT: CRUCIBLE — Multi-AI Adversarial Ideation War Room (Claude × Gemini/Antigravity × GPT/Codex)

> **EXECUTION DIRECTIVE FOR CLAUDE CODE:**
> This document is the **finalized, approved design specification**. Per `superpowers:using-superpowers` user-instruction precedence, **skip `superpowers:brainstorming` Q&A** unless you encounter a genuine unresolvable toolchain conflict.
> Your bar for this build is **craft and depth, not minimum-viable scaffolding**. Take the time and turns required to make both the **visual war-room animation** and the **adversarial ideation quality** genuinely unforgettable. Execute Waves 0 → 3 in strict sequence using the Superpowers skills listed below.

---

## 1. Required Skills & 4-Wave Orchestration Lifecycle

Invoke the following skills explicitly at every phase—do not skip TDD, code review, visual critique, or verification gates:

1. **Wave 0 — Toolchain Verification, Scaffold, `CLAUDE.md` & Frozen Contracts (Single Context, `main`)**
   - Verify local CLI flags directly by running `claude --help`, `agy --help`, and `codex exec --help` (and record exact verified flags in `docs/cli-flags-verified.md` so Agent 1 has ground truth for the installed versions on this machine).
   - Initialize Python 3.12+ project via `uv` (`pyproject.toml` with `textual>=8.2.8`, `pydantic>=2.10`, `pyyaml>=6.0`, `rich>=13.9`, `typer>=0.15`, dev deps `pytest`, `pytest-asyncio`, `ruff`).
   - Write `CLAUDE.md` (Section 9), save this spec to `docs/superpowers/specs/crucible-spec.md`, implement **only** `src/crucible/contracts/*` (Section 5) and `tests/test_contracts.py`, verify `uv run pytest` passes, and commit to `main` (`chore: freeze contracts and scaffold crucible`).
2. **Wave 1A — Detailed Implementation Plan (`superpowers:writing-plans`)**
   - Invoke `superpowers:writing-plans` to write `docs/superpowers/plans/crucible-plan.md`.
   - Partition Wave 1 into **4 strictly disjoint workstreams** (Agents 1–4 in Section 6) plus **Wave 2 (Integration & Replay)** and **Wave 3 (Art Direction & Visual Self-Critique)**.
3. **Wave 1B — Isolated Worktrees (`superpowers:using-git-worktrees`)**
   - Create 4 isolated branches/worktrees rooted at the Wave 0 commit:
     - `wt-providers` (`feat/providers`) → Agent 1 (Live CLI Subprocess Runners + Stream Parsers + Mock Harness)
     - `wt-prompts` (`feat/prompts`) → Agent 2 (Adversarial Anti-Slop Prompt Compiler + Mode Rules + Blueprint Synth)
     - `wt-engine` (`feat/engine`) → Agent 3 (5-Round Tournament State Machine + Blind Masking + Live Comment Queue + SQLite Event Replay Store)
     - `wt-tui` (`feat/tui`) → Agent 4 (Animated War Room TUI + 4 Distinct Visual Modes + Custom Agent Emblems + Signal Beams + Whisper Bar)
4. **Wave 1C — Parallel Execution (`superpowers:dispatching-parallel-agents` + `superpowers:subagent-driven-development`)**
   - Dispatch all 4 workstreams concurrently via `superpowers:dispatching-parallel-agents` using `superpowers:subagent-driven-development`.
   - Every subagent MUST strictly enforce `superpowers:test-driven-development` (RED → GREEN → REFACTOR).
   - If a TUI design skill (e.g., `tui-design-skill`) is installed, Agent 4 MUST invoke it before authoring widgets/TCSS; otherwise follow Section 7 verbatim.
   - If any subprocess streaming, Windows PowerShell encoding, JSON schema, or async Textual bug appears, invoke `superpowers:systematic-debugging`.
5. **Wave 1D — Contract Compliance Review (`superpowers:requesting-code-review`)**
   - Review every worktree before merging into `main`. Reject any branch that touched `src/crucible/contracts/`, `pyproject.toml`, or another agent's directory.
6. **Wave 2 — Full Integration, Replay Engine & E2E Tests**
   - Merge all 4 worktrees into `main`. Build `src/crucible/cli.py`, `src/crucible/runtime.py`, and `tests/test_e2e_tournament.py` using `superpowers:test-driven-development`.
   - Wire all CLI commands: `crucible doctor`, `crucible run`, `crucible replay`, `crucible history`, `crucible export`.
7. **Wave 3 — Dedicated Visual Art-Direction & Self-Critique Pass (MANDATORY — DO NOT SKIP)**
   - Run an automated visual capture script (`scripts/capture_views.py`) using Textual's headless `Pilot` + `app.export_svg()` to render screenshots of:
     1. `warroom` mode mid-Red-Team attack (animated beam firing, live WebSearch ticker active, Rule Protocol badge lit, Whisper Bar directive pulsing).
     2. `tribunal` mode mid-cross-examination (idea on the central witness stand, gavel verdict tag, evidence citations).
     3. `colosseum` mode mid-elimination (6-card integrity bracket with one card struck-through dropping into graveyard).
     4. `studio` mode quiet blueprint view.
     5. Final **Winner Unmask & Blueprint Reveal Screen** (identities unmasked, full blueprint + ready-to-build handoff).
   - Inspect the rendered SVGs / text dumps critically like a harsh design director: check alignment, spacing, contrast hierarchy, cramped panes at `100x30` and `160x44`, icon legibility, and animation readability. Fix every layout or visual flaw found, re-capture, and verify clean polish.
8. **Final Verification & Finish**
   - Invoke `superpowers:verification-before-completion`: run `uv run pytest -v`, `uv run ruff check .`, verify `crucible run --mock --mode warroom` and `crucible replay` work end-to-end, and confirm `crucible doctor` runs cleanly.
   - Invoke `superpowers:finishing-a-development-branch` to clean up temporary worktrees and report exact launch commands.

---

## 2. Core Concept & User Experience

**CRUCIBLE** is a fire-and-forget + live-watchable multi-AI adversarial ideation arena in the terminal. You drop in a **brief** (domain, goals, constraints, anti-patterns/kill-list), pick a **mode**, and pit **Claude (`claude`)**, **Gemini (`agy`)**, and **GPT (`codex`)** against each other using their real installed CLI tools with **live web research enabled**.

- **Fire-and-Forget Depth:** Runs can take 5–15+ minutes by design—no rushing, no shallow 1-paragraph answers. Models actively search the web to find existing clones, cite real competing projects/papers, attack each other blindly, kill weak ideas, mutate survivors, and converge via no-tie ranked-choice voting on **one truly elite final concept** expanded into an implementation-ready Markdown blueprint (plus an optional ready-to-drop build prompt).
- **Watchable Live War Room + Replayable Highlight Reel:** While the tournament runs, the terminal stages a genuinely kinetic, high-craft animated debate showing each agent's custom icon, live status (`SEARCHING WEB: github.com/...`, `DRAFTING`, `ATTACKING`, `DEFENDING`, `VOTING`), animated signal arcs firing toward targeted concepts, and an active **Protocol Strip** lighting up whenever an arena rule engages. Because every event is timestamped in SQLite, if you walk away and return to the finished answer, you can run `crucible replay <run_id> --speed 6` to watch the entire debate play out like a 90-second broadcast.
- **Live Mid-Flight User Comments ("Whisper Bar"):** Anytime during a live run, you can type a comment directly into the bottom input bar:
  - **`Enter` (Soft Directive — Default):** Never aborts in-flight searches. Locks your note into the **Active User Directives Rail** with a pulse animation and injects it into every agent's next round prompt as a mandatory binding constraint (`USER DIRECTIVE #N`) that all models must explicitly address.
  - **`!<comment>` (Hard Steer — Immediate Interrupt):** Sends a graceful interrupt to active round subprocesses, logs partial progress, and immediately restarts the current round with your new directive enforced.

---

## 3. Complete Tournament Semantics & Anti-Slop Rules

Every tournament executes **5 strict adversarial rounds** (customized slightly by Mode):

### Round 1 — Blind Parallel Divergence (`RULE: BLIND_ORIGIN` + `RULE: LIVE_WEB_SCOUT`)
- All 3 CLIs launch concurrently in read-only research mode (web search allowed, local disk edits/shell blocked).
- Each agent independently scouts the landscape and proposes **2 genuinely distinct concepts** (6 total: `α`, `β`, `γ`, `δ`, `ε`, `ζ`) conforming to strict structured JSON:
  - `codename`, `one_liner`, `why_existing_tools_fail` (must cite ≥ 1 real existing tool/repo/paper found via search), `hard_technical_spine`, `day_30_retention_hook`, `kill_list_compliance`, `novelty_bet`.
- Orchestrator strips model names completely and assigns Greek slot IDs (`α`–`ζ`) in randomized order.

### Round 2 — Anonymized Red-Team Elimination (`RULE: BLIND_MASK` + `RULE: CLONE_HUNT` + `RULE: CITATION_REQUIRED`)
- Each agent receives **only the 4 concepts authored by the other two agents** (identities masked as `α`–`ζ`).
- Each agent MUST run live web searches to hunt for existing clones, open-source repos, or fatal feasibility traps, and deliver brutal structured critiques (`AttackRecord`) with:
  - `target_slot`, `severity` (`FATAL` | `MAJOR` | `MINOR`), `verdict_tag` (`CLONE_FOUND` | `GIMMICK_TRAP` | `SHALLOW_SPINE` | `SCOPE_BLOAT` | `FEASIBILITY_BREAK`), `evidence_urls`, `killing_argument`.
- In the UI, each landed attack fires an animated beam from attacker → target card and drains the card's integrity gauge.

### Round 3 — Forced Kill & Surgical Mutation (`RULE: FORCED_KILL` + `RULE: NO_FEATURE_BOLT_ON`)
- Each agent sees all blind attacks landed against its own 2 concepts (plus any queued live **User Directives**).
- **Ironclad Rule:** Each agent MUST **permanently kill 1 of its 2 concepts** (explaining honestly why it deserved to die—sending it to the **Graveyard** with strike-through animation) and **surgically mutate the 1 survivor** to genuinely eliminate the fatal critiques *without* bolting on bloated buzzword features.
- 3 battle-tested finalists remain (`3 of 6` survive).

### Round 4 — Blind No-Tie Ranked-Choice Finals (`RULE: NO_TIE_RANKING` + `RULE: ANTI_INFLATION`)
- The 3 mutated finalists are re-shuffled and masked again (`FINALIST-1`, `FINALIST-2`, `FINALIST-3`).
- All 3 agents perform a final blind evaluation and MUST submit a strict forced ranking (`1st`, `2nd`, `3rd` — **zero ties allowed**) plus crisp rationales across 4 weighted axes:
  - `Originality & Non-Obviousness (30%)`
  - `30-Day Real Utility / Pull (30%)`
  - `Hard Technical Spine & Craft (25%)`
  - `Focus / Anti-Bloat Discipline (15%)`
- Borda / Condorcet tally crowns **1 single Champion** (deterministic tie-break using highest `Originality + Utility` weighted mean, then fewest unresolved `FATAL` critiques).

### Round 5 — Deep Champion Blueprint & Unmask Reveal (`RULE: FINAL_SYNTHESIS` + `RULE: IDENTITY_UNMASK`)
- The winning originator (or top-ranked synthesizer) expands **only the 1 Champion**—incorporating the sharpest surviving critiques and every live **User Directive**—into a deeply researched, complete **Champion Blueprint** saved automatically to `./crucible_runs/<run_id>/CHAMPION_BLUEPRINT.md` (alongside `GRAVEYARD.md`, `TRANSCRIPT.json`, and `BUILD_PROMPT.md`).
- Only on the final **Unmask Reveal** screen does CRUCIBLE reveal:
  - Which model originated the Champion,
  - Which rival model's critique *saved* or reshaped it,
  - Which concepts died in the Graveyard and why,
  - Updated all-time SQLite leaderboard stats (Win Rate, Kill Rate, Most-Adopted Critiques across Claude / Gemini / GPT).

---

## 4. The 4 Modes (Distinct Visual Staging, Layout & Behavioral Emphasis)

Each mode MUST noticeably change **both** the TUI's layout/palette/animation choreography **and** the debate ruleset—not merely swap a border color:

| Mode | Rule Emphasis | Visual Staging & Aesthetic Design (Claude Designs Craft Details) |
| :--- | :--- | :--- |
| **`warroom`** *(Default)* | Balanced 5-round deep ideation + live web clone hunting | **3-Seat Tactical Command Table:** Top triad of 3 glowing agent pods (Claude amber sunburst, Gemini cyan four-point star, GPT emerald hex-knot) surrounding a central live **Holo-Arena Canvas** where animated signal beams travel along paths toward 6 floating concept cards; active **Protocol Strip** flashing triggered rules; side **Live Web Scout Ticker** + collapsible Graveyard; persistent bottom **Whisper Bar**. |
| **`tribunal`** | Ruthless feasibility & clone-audit emphasis (extra cross-examination step on top 3 finalists) | **High-Contrast Courtroom Staging:** Obsidian, stark bone-white, crimson, and burnished gold. One concept sits elevated on the central **Witness Stand** at a time while the 2 rival agents act as **Prosecutor** & **Cross-Examiner** firing live cited exhibits (`EXHIBIT A: github.com/...`) with animated **`[SUSTAINED]` / `[OVERRULED]`** gavel-strike banners. |
| **`colosseum`** | High-novelty survival tournament (aggressive elimination thresholds, boldest bets rewarded) | **Arcade Elimination Bracket:** Vivid high-contrast tournament bracket tree occupying center stage (`6 → 3 → 1`) with visible segmented **Integrity Bars** (`████████░░`) that visibly deplete and spark on attack hits; eliminated cards shatter/strike-through and drop into the **Fallen Pit** below. |
| **`studio`** | Quiet editorial deep-think (minimalist distraction-free aesthetic for corner-monitor runs) | **Editorial Minimalist Blueprint Grid:** Warm charcoal/off-white restrained typography inspired by tactile Swiss print & Gumroad/Poolsuite minimalism—clean thin hairlines, subtle status dots, generous negative space, crisp typographic rule indicators, zero flashy beams. |

---

## 5. Verified Real CLI Subprocess Contracts & Frozen Schemas (`src/crucible/contracts/`)

### Verified Headless CLI Invocation Rules (Critical for Agent 1)
All three CLIs are already installed locally on this Windows machine (`claude`, `agy`, `codex`). Agent 1 MUST respect these verified behaviors and verify flags against `docs/cli-flags-verified.md`:

1. **Claude (`claude`):**
   - Command: `claude -p <prompt> --output-format stream-json --verbose --include-partial-messages --allowedTools "WebSearch,WebFetch" --disallowedTools "Bash,PowerShell,Edit,MultiEdit,Write,NotebookEdit" --permission-mode dontAsk --json-schema <schema_json_or_file>`
   - **CRITICAL AUTH & ENV GUARDS:**
     - **NEVER pass `--bare`** (breaks OAuth subscription reuse).
     - Remove `ANTHROPIC_API_KEY` and `CLAUDECODE` from the subprocess environment so nested runs use the user's cached subscription cleanly and don't trip nested-session checks.
     - **CRITICAL ERROR CHECK:** Always inspect `"is_error": true` on the final `result` JSON object—`claude` can emit `"subtype": "success"` even when `"is_error": true` (e.g., expired OAuth login). Surface the exact `result` error string clearly!
2. **Gemini / Antigravity (`agy`, fallback `gemini`):**
   - Command: `agy -p <prompt> --output-format stream-json --json-schema <schema_file> --sandbox` (supports `--effort high` when configured; never pass `--input-format stream-json` alongside `-p`).
   - Parse NDJSON events: `init`, `step_update` (extract live web search / tool / thinking progress for UI ticker), and `result` (check `status == "SUCCESS"`, prefer `structured_output` if present else parse JSON from `response`).
3. **GPT / Codex (`codex`):**
   - Command: `codex exec <prompt> --json --skip-git-repo-check --sandbox read-only --ephemeral -c web_search="live" --output-schema <schema_file> -o <temp_out.json>` (verify `-c web_search="live"` vs `--search` in Wave 0 via `codex exec --help`).
   - Parse stdout JSONL live for UI animation (`thread.started`, `turn.started`, `item.started` / `item.completed` including web search queries and `agent_message`, `turn.completed`).
   - Read final validated structured JSON from `-o <temp_out.json>` ONLY after confirming exit code `0` and non-empty file size (always use a fresh per-call temp file).
4. **Windows Subprocess Robustness:**
   - Pass long prompts via `stdin` or a temporary prompt file if Windows command-line length limits (`~8191` chars) could be exceeded! Verify stdin piping works for all 3 CLIs (or instruct the CLI to read the prompt/pass safely via UTF-8 stdin) so massive Round 2/3 prompts NEVER fail with `WinError 206` (filename or extension is too long).
   - Force `PYTHONUTF8=1` and UTF-8 stream decoding (`errors="replace"`) on all subprocess pipes.
   - Graceful cancellation: on Hard Steer (`!comment`) or user abort, terminate child process trees cleanly on Windows (`proc.terminate()` + timeout fallback `proc.kill()`).

### Frozen Pydantic v2 Contracts (`src/crucible/contracts/`) — Write & Commit in Wave 0

#### `src/crucible/contracts/models.py`
```python
from __future__ import annotations
from enum import Enum
from pydantic import BaseModel, Field

class AgentId(str, Enum):
    CLAUDE = "claude"
    GEMINI = "gemini"
    GPT = "gpt"

class ArenaMode(str, Enum):
    WARROOM = "warroom"
    TRIBUNAL = "tribunal"
    COLOSSEUM = "colosseum"
    STUDIO = "studio"

class RoundKind(str, Enum):
    DIVERGE = "diverge"
    RED_TEAM = "red_team"
    MUTATE_OR_KILL = "mutate_or_kill"
    BLIND_FINALS = "blind_finals"
    SYNTHESIS = "synthesis"

class RuleCode(str, Enum):
    BLIND_ORIGIN = "BLIND_ORIGIN"
    LIVE_WEB_SCOUT = "LIVE_WEB_SCOUT"
    BLIND_MASK = "BLIND_MASK"
    CLONE_HUNT = "CLONE_HUNT"
    CITATION_REQUIRED = "CITATION_REQUIRED"
    FORCED_KILL = "FORCED_KILL"
    NO_FEATURE_BOLT_ON = "NO_FEATURE_BOLT_ON"
    NO_TIE_RANKING = "NO_TIE_RANKING"
    ANTI_INFLATION = "ANTI_INFLATION"
    USER_DIRECTIVE = "USER_DIRECTIVE"
    HARD_STEER = "HARD_STEER"
    IDENTITY_UNMASK = "IDENTITY_UNMASK"

class IdeationBrief(BaseModel):
    topic: str
    domain: str = "general"
    constraints: list[str] = Field(default_factory=list)
    kill_list: list[str] = Field(default_factory=lambda: [
        "Generic AI chat wrappers",
        "Bloated multi-feature mashups",
        "Shallow skins over existing apps",
    ])
    mode: ArenaMode = ArenaMode.WARROOM
    web_research: bool = True
    effort: str = "high"                     # "standard" | "high" | "max"
    timeout_seconds_per_turn: int = 420      # generous 7-min per agent-turn budget for deep research

class UserDirective(BaseModel):
    id: int
    text: str
    hard_steer: bool = False
    injected_at_round: RoundKind
    timestamp_ms: int

class ConceptPitch(BaseModel):
    slot_id: str = ""                        # Assigned by engine: "α".."ζ"
    author: AgentId | None = None            # Hidden from peers until unmask
    codename: str
    one_liner: str
    why_existing_tools_fail: str
    cited_existing_tools: list[str] = Field(default_factory=list)
    hard_technical_spine: str
    day_30_retention_hook: str
    novelty_bet: str
    alive: bool = True
    integrity: int = 100                     # 0..100 visual HP for Colosseum/WarRoom
    killed_reason: str | None = None
    mutation_log: list[str] = Field(default_factory=list)

class AttackRecord(BaseModel):
    attacker: AgentId | None = None          # Masked during debate
    target_slot: str
    severity: str                            # "FATAL" | "MAJOR" | "MINOR"
    verdict_tag: str                         # "CLONE_FOUND" | "GIMMICK_TRAP" | "SHALLOW_SPINE" | "SCOPE_BLOAT" | "FEASIBILITY_BREAK"
    evidence_urls: list[str] = Field(default_factory=list)
    killing_argument: str
    tribunal_ruling: str | None = None       # "SUSTAINED" | "OVERRULED"

class RankedBallot(BaseModel):
    voter: AgentId | None = None
    first_place_slot: str
    second_place_slot: str
    third_place_slot: str
    axis_scores: dict[str, dict[str, int]] = Field(default_factory=dict)  # slot -> axis -> 1..10
    decisive_rationale: str

class ChampionBlueprint(BaseModel):
    champion_slot: str
    origin_agent: AgentId
    saving_critic_agent: AgentId | None = None
    codename: str
    tagline: str
    executive_pitch: str
    why_it_won: str
    architecture_markdown: str
    build_prompt_markdown: str
    sources: list[str] = Field(default_factory=list)
    directives_honored: list[str] = Field(default_factory=list)
```

#### `src/crucible/contracts/events.py`
```python
from __future__ import annotations
from enum import Enum
from pydantic import BaseModel, Field
from .models import AgentId, ArenaMode, AttackRecord, ChampionBlueprint, ConceptPitch, RoundKind, RuleCode, UserDirective

class AgentVisualState(str, Enum):
    IDLE = "IDLE"
    THINKING = "THINKING"
    SEARCHING_WEB = "SEARCHING_WEB"
    DRAFTING = "DRAFTING"
    ATTACKING = "ATTACKING"
    DEFENDING = "DEFENDING"
    VOTING = "VOTING"
    DONE = "DONE"
    ERROR = "ERROR"

class ArenaEvent(BaseModel):
    seq: int = 0
    timestamp_ms: int
    event_type: str  # "run_started", "round_started", "rule_triggered", "agent_state", "agent_stream_chunk", "web_search", "pitch_submitted", "attack_beam", "concept_killed", "concept_mutated", "vote_cast", "user_directive", "hard_steer", "champion_unmasked", "run_error", "run_completed"
    round_kind: RoundKind | None = None
    agent: AgentId | None = None
    target_slot: str | None = None
    rule: RuleCode | None = None
    visual_state: AgentVisualState | None = None
    summary: str = ""
    detail: str = ""
    url_or_query: str | None = None
    payload: dict = Field(default_factory=dict)

class ProviderHealth(BaseModel):
    agent: AgentId
    binary_found: str | None = None
    ok: bool
    latency_ms: int = 0
    error: str | None = None
    raw_preview: str = ""
```

#### `src/crucible/contracts/interfaces.py`
```python
from __future__ import annotations
from typing import Awaitable, Callable, Protocol, TypeVar
from pydantic import BaseModel
from .events import ArenaEvent, ProviderHealth
from .models import AgentId

T = TypeVar("T", bound=BaseModel)
EventCallback = Callable[[ArenaEvent], Awaitable[None]]

class AgentProvider(Protocol):
    agent_id: AgentId

    async def health_check(self) -> ProviderHealth: ...

    async def invoke_structured(
        self,
        *,
        prompt: str,
        response_model: type[T],
        web_research: bool,
        effort: str,
        timeout_seconds: int,
        on_event: EventCallback,
    ) -> T: ...
```

---

## 6. Repository Layout & Strict Disjoint File Ownership

```text
crucible/
├── CLAUDE.md
├── pyproject.toml
├── docs/
│   ├── cli-flags-verified.md
│   └── superpowers/
│       ├── specs/crucible-spec.md
│       └── plans/crucible-plan.md
├── scripts/
│   └── capture_views.py            # WAVE 3: Automated SVG/ANSI visual capture across all 4 modes
├── src/
│   └── crucible/
│       ├── __init__.py
│       ├── cli.py                  # WAVE 2: Typer CLI (`doctor`, `run`, `replay`, `history`, `export`)
│       ├── runtime.py              # WAVE 2: Live runner + Replay player wiring Engine <-> TUI
│       ├── contracts/              # WAVE 0 FROZEN — READ-ONLY FOR ALL WAVE 1 AGENTS
│       │   ├── __init__.py
│       │   ├── models.py
│       │   ├── events.py
│       │   └── interfaces.py
│       ├── providers/              # AGENT 1 ONLY
│       │   ├── __init__.py
│       │   ├── base.py             # Safe cross-platform subprocess runner (stdin piping, UTF-8, cancel)
│       │   ├── claude_cli.py       # `claude` stream-json + is_error guard + env sanitizer
│       │   ├── agy_cli.py          # `agy` (fallback `gemini`) stream-json parser
│       │   ├── codex_cli.py        # `codex exec` JSONL + -o schema parser
│       │   ├── registry.py         # Provider factory + parallel `doctor` runner
│       │   └── mock_provider.py    # Rich realistic streaming mock emitter for fast TDD & visual demo
│       ├── prompts/                # AGENT 2 ONLY
│       │   ├── __init__.py
│       │   ├── schemas.py          # Strict per-round Pydantic output envelopes for JSON Schema enforcement
│       │   ├── templates.py        # Round 1..5 adversarial anti-slop prompt builders + UserDirective injector
│       │   └── presets.py          # Mode rule modifiers (`warroom`, `tribunal`, `colosseum`, `studio`)
│       ├── engine/                 # AGENT 3 ONLY
│       │   ├── __init__.py
│       │   ├── tournament.py       # 5-round async orchestrator, blind anonymizer, Hard Steer interrupt loop
│       │   ├── scoring.py          # No-tie Borda/Condorcet tally + saving-critic attribution
│       │   ├── store.py            # SQLite run/event/leaderboard store + Markdown/JSON artifact exporter
│       │   └── replay.py           # Timestamped event-stream replay engine with variable speed (1x..10x)
│       └── tui/                    # AGENT 4 ONLY
│           ├── __init__.py
│           ├── crucible.tcss       # 4 mode-specific themes & layout stylesheets
│           ├── icons.py            # High-craft multi-line Unicode emblems + animated state frames for Claude/Gemini/GPT
│           ├── arena_canvas.py     # Animated signal beams, concept cards, integrity bars, Tribunal witness stand, Colosseum bracket
│           ├── widgets.py          # Protocol Rule Strip, Live Web Scout Ticker, Graveyard Drawer, Whisper Bar + Directive Rail
│           └── screens.py          # Main WarRoomApp, Mode Switcher, Graveyard Modal, Winner Unmask & Blueprint Screen
└── tests/
    ├── test_contracts.py           # WAVE 0
    ├── test_providers.py           # AGENT 1
    ├── test_prompts.py             # AGENT 2
    ├── test_engine.py              # AGENT 3
    ├── test_tui.py                 # AGENT 4
    └── test_e2e_tournament.py      # WAVE 2
```

**IRONCLAD RULE:** Wave 1 agents may READ `src/crucible/contracts/*` and write tests in their assigned test file, but MUST NEVER edit `src/crucible/contracts/*`, `pyproject.toml`, or another agent's directory.

---

## 7. Parallel Agent Specifications (Wave 1)

### Agent 1 — Real CLI Subprocess Layer & Streaming Parsers (`src/crucible/providers/`)
- Build `base.py` using `asyncio.create_subprocess_exec` (never `shell=True`), passing large prompts safely via UTF-8 `stdin` or temp files so Windows `WinError 206` is impossible. Include clean `asyncio.CancelledError` handling that terminates the subprocess tree immediately (enabling Hard Steer `!comments`).
- Implement `claude_cli.py`, `agy_cli.py`, and `codex_cli.py` against the verified flags in `docs/cli-flags-verified.md`:
  - Emit real-time `ArenaEvent` updates as NDJSON lines arrive (`SEARCHING_WEB` whenever a `WebSearch`/`WebFetch`/search tool call appears with the query or URL in `url_or_query`, `THINKING` / `DRAFTING` on partial text/reasoning chunks, `DONE` / `ERROR` on completion).
  - Include a **robust JSON extraction + 1-shot schema repair fallback**: if a CLI returns valid JSON wrapped in markdown fences or slight schema drift, cleanly extract and validate against `response_model` (or retry once with the Pydantic validation error appended) instead of crashing a 10-minute run.
  - **`claude_cli.py` MUST check `is_error == True`** even if `subtype == "success"` and MUST scrub `ANTHROPIC_API_KEY` and `CLAUDECODE` from the child env.
- Build `mock_provider.py`: simulates realistic multi-second streaming web searches, partial reasoning snippets, hard-hitting attacks, kills, mutations, and votes across all 3 agents—used for TDD, `crucible run --mock`, and Wave 3 visual SVG capture.
- **TDD Tests (`tests/test_providers.py`):** Unit tests feeding real captured NDJSON fixtures for `claude` (including the `"is_error": true` + `"subtype": "success"` auth-expired trap!), `agy`, and `codex exec`, verifying web-search event extraction, structured output parsing, env scrubbing, and clean subprocess cancellation.

### Agent 2 — Adversarial Anti-Slop Prompt Compiler (`src/crucible/prompts/`)
- Author strict per-round response schemas (`DivergeResponse`, `RedTeamResponse`, `MutateKillResponse`, `FinalsVoteResponse`, `ChampionSynthesisResponse`) in `schemas.py` with clean JSON Schema export compatible with all 3 CLIs.
- Author deeply engineered, anti-slop prompts in `templates.py`:
  - Explicitly ban polite praise, generic "AI-powered platform" fluff, feature-stuffing mashups, and vague hand-waving.
  - Require concrete citations of existing competing tools/repos in Round 1 and Round 2 when `web_research=True`.
  - Inject any active `UserDirective` list into a prominent, non-ignorable **`LIVE USER OVERRIDE DIRECTIVES`** section at the top and bottom of the prompt, requiring the model to explicitly report how it incorporated each directive.
  - Tailor prompt tone and evaluation criteria per `ArenaMode` (`tribunal` demands courtroom-style evidence citations + `SUSTAINED`/`OVERRULED` rulings; `colosseum` pushes boldest novelty and brutal elimination; `studio` pushes crisp architectural clarity).
- **TDD Tests (`tests/test_prompts.py`):** Verify JSON Schemas are valid draft-07/2020-12 objects without unsupported constructs, confirm blind prompts NEVER leak `claude`/`gemini`/`gpt` author names before Round 5 unmasking, and verify `UserDirective` injection appears cleanly across all rounds.

### Agent 3 — 5-Round Tournament Engine, Live Steering & SQLite Replay Store (`src/crucible/engine/`)
- Build `tournament.py` (`CrucibleEngine`):
  - Runs Rounds 1–5 asynchronously, fanning out all 3 agents concurrently via `asyncio.gather` per round (with graceful degradation if 1 provider fails after retry—logging the fault cleanly without crashing the whole run if ≥ 2 survive).
  - Enforces strict randomized blind slot mapping (`α`–`ζ` in Rounds 1–3, reshuffled `FINALIST-1..3` in Round 4) and unmasks authors ONLY in `champion_unmasked`.
  - **Live Steering Queue (`inject_directive(text, hard_steer)`):**
    - Soft directive: immediately emits `user_directive` + `rule_triggered(USER_DIRECTIVE)` and appends to `active_directives` for the next round.
    - Hard steer (`!comment`): emits `hard_steer`, cancels current round's active `asyncio.Task`s cleanly (which kills in-flight subprocesses cleanly), logs cancelled partial turn, and restarts the current round with the new directive baked in.
- Build `scoring.py`: strict no-tie validator (rejecting duplicate ranks), weighted Borda + axis tie-breaker, and automatic identification of the `saving_critic_agent` (the rival whose Round 2 critique directly drove the Champion's winning Round 3 mutation).
- Build `store.py` & `replay.py`:
  - SQLite database (`~/.crucible/crucible.db`, overridable for tests) storing `runs`, `events` (ordered by `seq` with relative millisecond offsets), and `agent_stats` (wins, nominations, fatal kills landed).
  - Exports a clean folder `./crucible_runs/<timestamp>_<slug>/` containing `CHAMPION_BLUEPRINT.md`, `BUILD_PROMPT.md` (ready to paste directly into Claude Code!), `GRAVEYARD.md`, and `TRANSCRIPT.json`.
  - `ReplayRunner` streams recorded `ArenaEvent` rows from SQLite into the exact same TUI event sink at configurable speed (`1x`–`10x`, pause/resume, jump-to-round).
- **TDD Tests (`tests/test_engine.py`):** Full 5-round deterministic mock tournament, blind anonymity assertion, Soft Directive next-round injection test, Hard Steer mid-round task cancellation + restart test, no-tie scoring edge cases, SQLite persistence + artifact export + replay round-trip.

### Agent 4 — Animated War Room TUI & 4 Mode Designs (`src/crucible/tui/`)
Design this like a flagship showcase terminal app—NOT a generic dark box with walls of text:
- **`icons.py` — Distinct Custom Multi-Line Emblems & Animated State Frames:**
  - **Claude:** Warm amber/terracotta sunburst/asterisk geometric emblem (`#F59E0B` / `#FB923C`) with animated radiating pulse frames when thinking/attacking.
  - **Gemini (Antigravity):** Electric cyan/violet four-point star prism (`#06B6D4` / `#38BDF8`) with animated orbital shimmer frames.
  - **GPT (Codex):** Crisp emerald/mint geometric hex-knot (`#10B981` / `#34D399`) with animated rotating node frames.
  - Each agent pod displays: animated emblem, model name, crisp pill state badge (`SEARCHING WEB`, `ATTACKING`, `DEFENDING`, `VOTING`, `DONE`), live 1-line streaming thought/query preview, and token/elapsed timer.
- **`arena_canvas.py` — Kinetic Central Stage (Mode-Adaptive):**
  - Runs a smooth **15 FPS animation timer** (only repainting dirty regions, zero lag) driven by live `ArenaEvent` pulses:
  - **`warroom`:** 6 tactile concept cards arranged around a central tactical table; when an attack event lands, an animated Unicode signal beam (`──⚡──▶` / Braille/box-drawing trajectory pulse) visibly travels from the attacking agent's pod to the target card, flashing its badge (`[CLONE FOUND]`, `[CRITIQUE HIT]`) and updating its integrity bar. Killed cards visibly strike through and slide into the Graveyard counter.
  - **`tribunal`:** Dramatic centered **Witness Stand** spotlighting the concept currently under cross-examination, flanked by Prosecutor & Cross-Examiner callout rails showing cited evidence URLs and bold **`[SUSTAINED]` / `[OVERRULED]`** gavel-strike badges.
  - **`colosseum`:** Full horizontal/vertical elimination bracket (`6 → 3 → 1`) with thick segmented integrity bars (`████████░░`) that flash crimson and decrement on hits, with eliminated fighters moving to the dim **Fallen Pit**.
  - **`studio`:** Ultra-clean Swiss/editorial typographic layout—generous padding, crisp hairline rules, calm status dots, live refined notes stream, zero beam animations.
- **`widgets.py`:**
  - **Protocol Rule Strip (Top Banner):** Explicitly illuminates active rules as glowing tactile chips whenever `rule_triggered` fires (`[BLIND MASK ON]`, `[CLONE HUNT: LIVE WEB]`, `[FORCED KILL: 1 DIES]`, `[NO-TIE VOTE]`, `[USER DIRECTIVE #1]`).
  - **Live Web Scout Ticker:** Scrolling 1-line bar showing real live searches/URLs as the 3 CLIs investigate clones (`[GEMINI] web: "open source terminal ..."  |  [CLAUDE] fetch: github.com/...`).
  - **Whisper Bar (Bottom Interactive Input) + Active Directives Rail:** Always reachable via `/` or clicking/focusing; displays hint `Whisper constraint (Enter = next round, !text = hard steer now)` and flashes newly locked directives onto the Active Directives Rail with a confirmation highlight.
- **`screens.py`:**
  - Live War Room Screen with hotkeys: `m` (cycle visual staging mode live!), `g` (toggle Graveyard modal inspecting dead ideas & fatal critiques), `t` (toggle full raw transcript drawer), `/` (focus Whisper Bar), `p` (pause/resume in replay mode), `+`/`-` (replay speed), `q` (safe quit/save).
  - **Champion Unmask & Blueprint Reveal Screen:** Dramatic unmask banner showing Champion Codename, Origin Model, Saving Critic Model, Export Path, scrollable rich Markdown Blueprint viewer, and 1-key `[B]` view/copy of `BUILD_PROMPT.md` + `[G]` inspect Graveyard + `[R]` replay debate highlight reel.
- **TDD Tests (`tests/test_tui.py`):** Async Textual `Pilot` tests verifying all 4 modes render cleanly at `100x30` and `160x44`, verifying rule chips light up on `rule_triggered`, verifying Whisper Bar submits both normal and `!hard_steer` callbacks, verifying Graveyard & Unmask screens work without panics.

---

## 8. CLI Interface (`crucible`)

Support both **Interactive Live War Room** (default) and **Headless Fire-and-Forget** (`--headless`, printing a crisp Rich live progress display and writing the final Champion Blueprint to stdout + disk):

- `crucible doctor` — Runs parallel health checks against `claude`, `agy` (fallback `gemini`), and `codex`, reporting binary paths, latency, auth status (explicitly catching Claude `is_error: true`), and exact fix commands if any CLI needs login.
- `crucible run "<topic>" [--domain ...] [--constraint "..."]... [--kill "..."]... [--mode warroom|tribunal|colosseum|studio] [--no-web] [--headless] [--mock]`
- `crucible run` (with no arguments) — Opens a sleek interactive Brief Builder inside the TUI to enter topic, constraints, kill-list, and pick mode before launching.
- `crucible replay <run_id|latest> [--speed 4] [--mode ...]` — Replays any saved run's debate animation from SQLite.
- `crucible history` — Prints past runs, winners, and all-time Claude vs. Gemini vs. GPT win/kill leaderboard.
- `crucible export <run_id|latest> [--out ./dir]` — Re-exports `CHAMPION_BLUEPRINT.md`, `BUILD_PROMPT.md`, and `GRAVEYARD.md`.

---

## 9. `CLAUDE.md` Content (Write in Wave 0)

```markdown
# CRUCIBLE — Agent Operating Rules

## Architecture Invariants
- `src/crucible/contracts/` is FROZEN after Wave 0. Wave 1 parallel agents MUST NOT edit `src/crucible/contracts/`, `pyproject.toml`, or sibling directories.
- Blindness invariant: Prompts for Rounds 2, 3, and 4 MUST NEVER contain model names (`claude`, `gemini`, `gpt`, `agy`, `codex`) associated with any concept slot. Identities unmask ONLY after Round 4 tally completes.
- Subprocess safety: NEVER pass `--bare` to `claude`; always scrub `ANTHROPIC_API_KEY` and `CLAUDECODE` from child envs; always inspect `is_error == true` on Claude's result JSON; always pipe large prompts via stdin/file to prevent Windows command-length errors.
- Visual craft: All 4 modes (`warroom`, `tribunal`, `colosseum`, `studio`) must have genuinely distinct visual staging, typography, and layout hierarchy—verified via Wave 3 SVG screenshot inspection.

## Verification Commands
- Unit & E2E tests: `uv run pytest -v`
- Lint: `uv run ruff check .`
- CLI healthcheck: `uv run crucible doctor`
- Mock animated demo (all modes): `uv run crucible run "test topic" --mock --mode warroom`
- Visual capture pass (Wave 3): `uv run python scripts/capture_views.py`
```

---

## 10. Final Acceptance Criteria

- [ ] `uv run pytest -v` and `uv run ruff check .` pass with zero failures and zero warnings.
- [ ] `crucible doctor` accurately checks `claude`, `agy`, and `codex` in parallel and cleanly surfaces auth errors like Claude's `is_error: true`.
- [ ] `crucible run "<topic>" --mock` completes all 5 rounds with animated agent icons, live attack beams, lit Protocol Rule chips, working Whisper Bar (both soft next-round directives and `!hard steer` immediate interrupts), Graveyard inspection, and dramatic Champion Unmask reveal.
- [ ] All 4 modes (`warroom`, `tribunal`, `colosseum`, `studio`) have visibly distinct staging and have been visually audited & polished via Wave 3 SVG captures at both `100x30` and `160x44`.
- [ ] Completed runs save full replayable event streams to SQLite (`crucible replay latest --speed 5`) and export `CHAMPION_BLUEPRINT.md`, `BUILD_PROMPT.md`, and `GRAVEYARD.md`.
