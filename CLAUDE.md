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
- `brief_read` is one model's reading of the prompt, for the viewer only. It never enters another prompt.
- The two-row strip and the round cards (`tui/story.py`) are the only place that explains. Write them for somebody who has never seen this: no codes, no "integrity", no round jargon.
- The demo always answers `DEMO_BRIEF`; ideas on screen must fit the question on screen.
- Tests never touch the real home folder (`tests/conftest.py`): settings, database and results all go to a temporary one.
- Bare `python` can hang on Windows (Store alias). Use `uv run python`.
