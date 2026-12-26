# CRUCIBLE — Agent Operating Rules

## Architecture Invariants
- `src/crucible/contracts/` is FROZEN after Wave 0. Wave 1 parallel agents MUST NOT edit `src/crucible/contracts/`, `pyproject.toml`, or sibling directories.
- Blindness invariant: Prompts for Rounds 2, 3, and 4 MUST NEVER contain model names (`claude`, `gemini`, `gpt`, `agy`, `codex`) associated with any concept slot. Identities unmask ONLY after Round 4 tally completes.
- Subprocess safety: NEVER pass `--bare` to `claude`; always scrub `ANTHROPIC_API_KEY` and `CLAUDECODE` from child envs; always inspect `is_error == true` on Claude's result JSON; always pipe large prompts via stdin/file to prevent Windows command-length errors.
- Visual craft: All 4 modes (`warroom`, `tribunal`, `colosseum`, `studio`) must have genuinely distinct visual staging, typography, and layout hierarchy—verified via Wave 3 SVG screenshot inspection.

## Verification Commands
- Unit & E2E tests: `uv run pytest -v`
- Lint: `uv run ruff check .`
- CLI healthcheck: `uv run warroom doctor`
- Demo, all rooms: `uv run warroom demo --mode warroom`
- Visual capture pass (Wave 3): `uv run python scripts/capture_views.py`

## Amendments (these win over the spec where they differ)
- Prompts and mock agree on slots through `contracts/markers.py`; never hand-write those heading lines.
- `agy --sandbox` does NOT block file writes. Always pass the deny rules in `docs/cli-flags-verified.md`.
- Codex runs with `--disable apps --disable plugins --disable shell_tool` so research never touches the user's connected accounts.
- Concept authorship never appears in an event before `champion_unmasked` (see the table in `contracts/events.py`).
- Mock runs are flagged `mock` everywhere and never count toward the leaderboard.
- "Blind" is a promise between the MODELS: no prompt says who wrote a concept. Viewers see live searches and attackers, so a careful viewer can guess; the UI must not claim otherwise or add hints of its own.
- People read `contracts.TAG_WORDS`, never raw verdict codes, and never attack ids like `A5`.
- `AgentId` is a SEAT, not a brand: `claude-2` is Claude's second seat. Loop over `FAMILIES` when you mean the three brands and over `state.agents` / `engine.agents` when you mean who is playing. Never assume three seats or six ideas.
- The winner is told twice: `ChampionBlueprint.plain` is for the person who asked, written by a model that did NOT write the plan, in everyday words; everything else in the blueprint is for whoever builds it and is never simplified. The page opens with the first, and copying the full spec never mixes the two.
- Older runs have no `plain`; `Desk.explain` adds it on request. A debate never fails because nobody could explain it.
- Demos are recorded but never listed under past debates.
- Text and picture never share a cell: `test_plain_words.py` checks the search round and the Colosseum in low windows.
- The pictures in the README come from `scripts/film.py` (`uv run --with pillow`), never from hand-made mockups.
- `brief_read` is one model's reading of the prompt, for the viewer only. It never enters another prompt.
- The two-row strip and the round cards (`tui/story.py`) are the only place that explains. Write them for somebody who has never seen this: no codes, no "integrity", no round jargon.
- The demo always answers `DEMO_BRIEF`; ideas on screen must fit the question on screen.
- Tests never touch the real home folder (`tests/conftest.py`): settings, database and results all go to a temporary one.
- Bare `python` can hang on Windows (Store alias). Use `uv run python`.

## CRUCIBLE v2 Foundry & Gauntlet Invariants
- Preserve 100% backward compatibility with v1 Ideation (`run`, `replay`, `history`, `export`, `doctor`) and all existing v1 tests.
- `src/crucible/contracts/` is FROZEN after Wave 0. Wave 1 parallel agents MUST NOT edit `src/crucible/contracts/`, `pyproject.toml`, `cli.py`, `runtime.py`, or sibling directories.
- Hostile QA Independence: `assigned_reviewer` MUST NEVER equal `assigned_builder` when >= 2 providers are healthy.
- Proof-or-Shut-Up Rule: A Hostile Reviewer CANNOT bounce a worktree with prose alone; the orchestrator MUST execute the reviewer's reproducer test and observe a real non-zero failure exit code.
- Bounded Bounces: Never exceed `max_bounces` (default 2) per worktree; escalate cleanly instead of infinite-looping.
- Existing-Repo Safety (`crucible feat`): NEVER mutate the user's current branch or dirty working tree directly; always isolate work inside `.crucible_wt/` (excluded via `.git/info/exclude`) and a dedicated `crucible/<slug>` integration branch.
- Subprocess Safety: Pass large prompts via stdin or external temp files (never inside the git worktree); scrub `ANTHROPIC_API_KEY` and `CLAUDECODE`; always check `is_error == true` on Claude output.
- Write access: use exactly the write-mode flags in `docs/cli-flags-verified.md`. Never pass a flag that skips permissions or a sandbox. Models never run git and never install packages: we do, and only packages named in the approved plan.
- A model's report is not evidence. What changed comes from git, what works comes from an exit code we saw.
- Tests we run on model-written code get an environment without anything that looks like a secret.

## v2 Verification Commands
- Doctor (with write sandbox check): `uv run warroom doctor --write-check`
- End-to-end mock demo (debate, build, attack): `uv run warroom ship "demo tool" --mock --auto-ship`
