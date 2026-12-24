# CRUCIBLE Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A terminal arena where Claude, Gemini and GPT research, attack, kill, mutate and rank ideas blind, ending in one implementation-ready blueprint, watchable live and replayable.

**Architecture:** The engine is the only thing that knows the rules. It asks a `PromptCompiler` for text and an `AgentProvider` for a validated answer, and emits `ArenaEvent`s. The TUI, SQLite store and replay all consume that one event stream, so a replay is indistinguishable from a live run.

**Tech Stack:** Python 3.12+, uv, Pydantic v2, Textual 8, Rich, Typer, stdlib sqlite3 and asyncio.

**Spec:** `docs/superpowers/specs/crucible-spec.md`, amended by `CLAUDE.md`, `docs/cli-flags-verified.md` and `docs/design-direction.md`.

## Global Constraints

- `src/crucible/contracts/`, `pyproject.toml` and sibling packages are read-only for Tasks 1-4. A contract problem is reported, not patched.
- Prompts for rounds 2-4 never associate a model name with a concept. No event before `champion_unmasked` reveals an author.
- Subprocesses: `asyncio.create_subprocess_exec` only, prompts over stdin, UTF-8 with `errors="replace"`, `PYTHONUTF8=1`.
- No new dependencies. TDD: each test is seen failing first.
- The repo is public: no user names, home paths, emails or session ids in code, fixtures or docs.
- Tests: a file's suite finishes in under 30 s, with no network and no real CLI calls. Never sleep for a fixed time when you can wait on a condition.
- `uv run ruff check .` clean, `uv run pytest -q` clean with no warnings.

## Review Focus

1. A provider dies, times out or returns nonsense mid-run: the run finishes on the other two, and says so on screen. (Task 3)
2. The user quits or hard-steers while three CLIs are searching: no orphan `claude`, `agy` or `codex` processes survive. (Task 1)
3. The user's text contains Rich markup, newlines, quotes, emoji or a fake `### CONCEPT α` line: shown literally, cannot crash the UI or fool a parser. (Tasks 2, 4)
4. Models return much longer or shorter text than the mock: cards truncate cleanly at every size, and the terminal can be resized mid-run. (Task 4)
5. The final synthesis fails after ten minutes of debate: the champion, graveyard and transcript are still saved. (Task 3)

---

### Task 1: Providers (`feat/providers`)

**Files:** Create `src/crucible/providers/{__init__,base,claude_cli,agy_cli,codex_cli,registry,mock_provider}.py`; Test `tests/test_providers.py`. Fixtures exist in `tests/fixtures/*.ndjson`.

**Interfaces — Produces:**
- `base.run_streaming(cmd: list[str], *, stdin: str, env: dict[str, str], cwd: Path, timeout: float, on_line: Callable[[str], Awaitable[None]]) -> ProcessResult(returncode, stderr_tail)`; kills the whole tree on cancel or timeout.
- `base.CliProvider`: shared `invoke_structured`, with `build_command(...)`, `encode_stdin(prompt)` and a per-turn stream parser supplied by each subclass.
- `ClaudeProvider()`, `GeminiProvider()`, `GptProvider()`; models from `CRUCIBLE_CLAUDE_MODEL` (default `opus`), `CRUCIBLE_GEMINI_MODEL`, `CRUCIBLE_GPT_MODEL` (default: CLI's own).
- `registry.build_providers(*, mock: bool = False, speed: float = 1.0) -> dict[AgentId, AgentProvider]`
- `registry.run_doctor(providers) -> list[ProviderHealth]` (parallel; a tiny structured call each)
- `MockProvider(agent_id, *, speed: float = 1.0, seed: int = 7)`; `speed=0` means no delays.

**Behaviour the tests must pin:**
- [ ] Each fixture parsed line by line yields the exact search queries and URLs as `web_search` events with `kind`, `SEARCHING_WEB` / `THINKING` / `DRAFTING` states, and the right final object. Codex queries come from `item.completed`.
- [ ] `claude_not_logged_in.ndjson` raises `ProviderError` containing the CLI's own message, despite `subtype: "success"`.
- [ ] `agy_write_denied.ndjson` is a successful turn. `agy_error.ndjson` raises.
- [ ] Commands contain exactly the verified flags; `--bare` never appears; child env lacks `ANTHROPIC_API_KEY` and `CLAUDECODE` and has `PYTHONUTF8=1`; the prompt is never in argv; `web_research=False` removes web access on all three.
- [ ] JSON wrapped in fences or prose is recovered. A schema violation triggers exactly one retry whose prompt includes the validation error; a second one raises `ProviderError`. Auth errors are not retried.
- [ ] A 200 KB unicode prompt reaches a child process intact (use a small Python child).
- [ ] An output line over 64 KB does not break the reader (asyncio's default limit).
- [ ] Cancelling and timing out both kill a child AND its grandchild (Python child that spawns one; assert both pids are gone).
- [ ] Temp files are removed, each turn runs in its own empty temp cwd, and a missing binary gives a `ProviderError` that names the install or login command.
- [ ] Doctor runs the three in parallel, reports path, latency, `ok`, `error` and an exact `fix` command.
- [ ] Mock: answers about the slots found with `contracts.markers`, honours `find_doomed_slot`, returns valid envelopes for all six response models including the two-finalist case, and streams believable searches, partial thoughts and drafts. Six distinct, specific, non-embarrassing concepts citing real tools. At `speed=1` a full mock run takes roughly 60-90 s. Deterministic per seed.

### Task 2: Prompts (`feat/prompts`)

**Files:** Create `src/crucible/prompts/{__init__,templates,presets}.py`; Test `tests/test_prompts.py`.

**Interfaces — Consumes:** `contracts.PromptCompiler`, `contracts.markers`, `contracts.MODE_RULES`, envelopes in `contracts.responses`. **Produces:** `prompts.TemplateCompiler()` implementing `PromptCompiler`.

(There is no `prompts/schemas.py`: the envelopes live in contracts so all tasks share them.)

**Behaviour the tests must pin:**
- [ ] Rounds 2-4 and cross-exam prompts contain no `claude|gemini|gpt|codex|agy|anthropic|openai|google` from the compiler itself, even when `author` and `attacker` are set. User-supplied text may contain them.
- [ ] Concept, attack and doomed headings come from markers and round-trip through the `find_*` functions; a brief, directive or concept field containing a line `### CONCEPT α` does not create an extra match.
- [ ] Every directive appears near the top AND the bottom of every round's prompt, under `LIVE USER OVERRIDE DIRECTIVES`, labelled `USER DIRECTIVE #n`, with an instruction to report compliance. No directives, no section.
- [ ] `web_research=False` removes citation demands and says not to invent sources.
- [ ] Each mode's prompts differ in substance, and finals prompts quote that mode's actual weights.
- [ ] Two-finalist finals ask for an empty third place.
- [ ] The synthesis prompt carries the attacks, the ballots' `must_fix_before_build`, runners-up and directives, and demands the sections listed in the brief below.

**Prompt quality is the deliverable.** See the dispatch for the craft bar.

### Task 3: Engine (`feat/engine`)

**Files:** Create `src/crucible/engine/{__init__,tournament,scoring,store,replay}.py`; Test `tests/test_engine.py`.

**Interfaces — Consumes:** providers and compiler only through the contracts Protocols (tests use local stubs that read `contracts.markers`). **Produces:**
- `CrucibleEngine(brief, providers, compiler, *, store: Store | None = None, runs_dir: Path = Path("crucible_runs"), mock: bool = False, seed: int | None = None)`; implements `RunSession` (`replay = None`); after `run`, `.result: RunResult | None` with `run_id, champion, blueprint, export_dir`.
- `scoring.tally(ballots, authors, attacks, weights) -> Tally(points, order, decided_by)`; `scoring.saving_critic(...) -> AgentId | None`.
- `store.Store(path: Path | None = None)` (default `~/.crucible/crucible.db`, env `CRUCIBLE_DB`): `create_run`, `append_event`, `finish_run`, `list_runs`, `load_events`, `resolve_run_id("latest" | id | unique prefix)`, `leaderboard`, `load_result`; `store.export_run(...) -> Path`.
- `replay.ReplaySession(store, run_id, *, speed: float = 4.0, mode: ArenaMode | None = None)`; implements `RunSession` and exposes itself as `ReplayPort`.

**Scoring rule (a deliberate change from the spec).** With three voters each ranking a field that includes their own idea, everyone voting for themselves ties 1-1-1. So a ballot's points for the voter's OWN concept are ignored: 1st = 2, 2nd = 1, 3rd = 0 (two finalists: 1, 0), counted from rivals only. Ties break by rivals' mean of originality + utility, then fewest FATAL attacks not overruled, then rivals' weighted axis mean, then slot order. `decided_by` names the step in plain words.

**Behaviour the tests must pin:**
- [ ] A full run with stubs: rounds in order, 6 pitches, 12+ attacks, 3 kills, 3 finalists, 3 votes, 1 champion; every event matches its row in the `contracts/events.py` table; `seq` strictly increases; timestamps never go backwards.
- [ ] Each agent is asked to attack only the four concepts it did not write; attacks on its own or unknown slots are dropped.
- [ ] Blindness: no event before `champion_unmasked` contains an author, and pitch, kill and mutate events come in shuffled order after the round completes. Provider-emitted text is forwarded live except in rounds 1 and 3, where chunks that quote a codename or slot are not passed on.
- [ ] Semantic violations (killing a slot it does not own, same slot killed and kept, repeated or missing ranks) get one retry with the problem stated, then a deterministic fallback, with a non-fatal `run_error`.
- [ ] Colosseum: 1.4x damage, and a concept at 0 integrity becomes `must_kill` (lowest first; both at 0, lower id). Tribunal: cross-exam runs between rounds 3 and 4, each agent rules only on the other rival's attacks against concepts it did not write, rulings move integrity and overruled FATALs stop counting. Studio and warroom skip it.
- [ ] Soft directive: visible at once, first present in the NEXT round's prompts, not the current one's. Sent during the last round it still reaches synthesis if that has not started, otherwise it is reported as too late.
- [ ] Hard steer: cancels in-flight provider calls (assert they saw `CancelledError`), emits `hard_steer`, re-emits `round_started` with `restart: true`, and the directive is in the restarted prompts. Results from the cancelled attempt never appear. Two hard steers in quick succession both apply.
- [ ] One provider failing in any given round (parametrize over all): run completes on two. Two failing in round 1: a fatal `run_error` with a clear message, saved to the store. If synthesis fails, the next provider tries; if all fail, a blueprint is assembled from the champion pitch, and labelled as such.
- [ ] Artifacts: `CHAMPION_BLUEPRINT.md`, `BUILD_PROMPT.md`, `GRAVEYARD.md`, `TRANSCRIPT.json` in `<runs_dir>/<YYYYMMDD-HHMMSS>_<slug>/`; slug is safe for any topic, including unicode-only, path separators and 300 characters.
- [ ] Store round-trips events exactly; cancelling the run marks it `aborted` and keeps its events; mock runs never touch the leaderboard.
- [ ] Replay: same events, same order; gaps longer than 2.5 s compress to 2.5 s before speed is applied; pause, speed and jump-to-round work (a jump delivers the skipped events immediately so the UI state is right). Tests use an injected clock or sleep.

### Task 4: TUI (`feat/tui`)

**Files:** Create `src/crucible/tui/{__init__,crucible.tcss,icons,arena_canvas,widgets,screens}.py`, plus further modules in that package where a file would grow past about 400 lines; Test `tests/test_tui.py`; a dev-only scripted event source in `tests/`.

**Interfaces — Consumes:** `RunSession`, `ReplayPort`, `ArenaEvent`. **Produces:** `tui.WarRoomApp(session: RunSession | None = None, *, launch: Callable[[IdeationBrief], RunSession] | None = None, mode: ArenaMode = WARROOM)`. With no session it opens the brief builder and calls `launch`. `app.event_sink(event)` is the async callback given to `session.run`.

**Design:** `docs/design-direction.md` is binding.

**Behaviour the tests must pin:**
- [ ] All state lives in one pure `ArenaState.apply(event)` with no Textual imports, so switching mode mid-run loses nothing.
- [ ] Every mode renders at 100x30 and 160x44 at every stage (before any event, round 1, mid-attack, after kills, finals, champion), with no exception and no line wider than the screen; the four modes' layouts really differ.
- [ ] Rule chips light on `rule_triggered`; attack drains integrity and starts a beam (not in studio); kill strikes through and moves to the graveyard; ruling shows a stamp in tribunal.
- [ ] Whisper bar: `/` focuses, Enter sends soft, a leading `!` sends hard, blank and lone `!` do nothing, Escape leaves it; hotkeys do not fire while typing.
- [ ] `m` cycles modes, `g` graveyard, `t` transcript, `p` / `+` / `-` in replay only, `q` asks once during a live run. The footer lists only keys that work now.
- [ ] `champion_unmasked` opens the reveal; `b` build prompt, `c` copy, `g` graveyard, `r` replay the reel, Escape back.
- [ ] Rich markup, newlines and very long words from models or the user render literally. Resizing mid-run works. A fatal `run_error` is shown with its message, not a traceback.
- [ ] A frame at 160x44 costs under 20 ms on average, and an idle studio repaints nothing.

### Task 5: Integration (`main`, after merge)

**Files:** `src/crucible/{cli,runtime}.py`, `tests/test_e2e_tournament.py`, `README.md`.

- [ ] `crucible doctor | run | replay | history | export` as in spec section 8, all with useful errors and exit codes.
- [ ] `--headless` prints progress and writes the blueprint to stdout; a pipe gets Markdown only, progress goes to stderr.
- [ ] E2E: real prompts, mock providers, real engine, real store, real TUI under Pilot, in all four modes; then replay of the same run.

### Task 6: Visual critique (`main`)

- [ ] `scripts/capture_views.py` renders every required view at both sizes to SVG and PNG. Independent critics review the PNGs against `docs/design-direction.md`; fix; re-capture; repeat until clean.

### Task 7: Real tournaments (`main`)

- [ ] Doctor against the real CLIs, then real runs on real briefs. Judge the answers for specificity, novelty and truth of citations. Fix the prompts that caused weak ones.
