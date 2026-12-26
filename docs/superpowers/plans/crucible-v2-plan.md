# CRUCIBLE v2 Implementation Plan

> **For agentic workers:** superpowers:subagent-driven-development. Work strictly inside your own worktree and files.

**Goal:** the idea that wins the debate becomes a real, tested repository, and you can watch it being built.

**Spec:** `docs/superpowers/specs/crucible-v2-spec.md`. `CLAUDE.md`, `docs/cli-flags-verified.md` and
`src/crucible/contracts/` win where they differ from it.

**Architecture:** An architect turns a blueprint into a graph of parts with disjoint files. The scheduler hands each
part to a model in its own git worktree; git says what changed, our own test run says what works, a rival tries to
break it with a test, and only then it is merged. Everything on screen comes from the one event stream.

## Global constraints

- `contracts/` is frozen. If it cannot express something you need, stop and say so in your report.
- Every v1 test stays green. Python 3.12+, no new dependencies, `ruff check .` clean, tests under `tmp_path` only.
- Tests that need git use real temporary repositories with local `user.name`/`user.email`; no test calls a real model.
- Your whole test file runs in under 30 s with `uv run pytest -n 4`; share a prepared `.venv` rather than making many.
- Windows first: forward slashes in anything a model sees, retry file locks, never `shell=True`, long prompts by stdin.
- Text a person sees is plain: "joined", not MERGED; "broken, being fixed", not BOUNCED. No model writes "I".
- Files of the second act never contain the user's name, home path or e-mail (a local build path is fine).

## How a build goes

1. **Repository.** New: `git init -b main` in `--out`, commits as `CRUCIBLE <crucible@localhost>` unless git has an
   identity. `feat`: nothing in the user's checkout moves; a branch `crucible/<slug>` from HEAD lives in
   `.crucible_wt/integration`. Uncommitted work is not included, and we say so.
2. **Plan.** One `invoke_structured(PlanDraft)` call; validated; one repair call with the reasons if it is not sound.
3. **Gate.** `launch_gate_ready`, then wait for `decide()`. `auto_ship` answers itself.
4. **Foundation.** We write the toolchain files ourselves (`pyproject.toml` or `package.json`, `.gitignore`), install
   only `plan.packages`, commit. Then a model writes the shared interfaces and a smoke test. No hostile review:
   its own tests and the scope check are enough. `feat` skips the toolchain files.
5. **Parts**, each as soon as what it depends on is merged and a seat is free:
   build → scope check → own suite → hostile review → merge → suite again on the integration branch.
   Any proven failure is a bounce. After `max_bounces`, a third seat triages once: it may fix the code or throw out
   an attack test that contradicts the plan, and must say which. Still red: escalated, worktree kept.
   A duel part goes through `Checker.duel` first and carries on with the winner's worktree.
6. **Assembly** wires it together and goes through the same review.
7. **Debrief**, `PR_SUMMARY.md` for `feat`, both in the run's folder under `default_runs_dir()`, never in the branch.

## Workstream 1: providers (`wt-v2-providers`, `feat/v2-write-providers`)

Files: `providers/*` and `tests/test_v2_providers.py`. New: `providers/quota.py`, `providers/mock_project.py`.

- `CliProvider.invoke_workspace(...)` as in `contracts/interfaces.py`, on all three, sharing `run_streaming`.
  Subclasses only add `build_workspace_command(files, *, cwd, commands, max_turns, effort)` and parse edits and
  commands into `node_tool_activity` (`target` for an edit is the POSIX path relative to `cwd`; for a command it is
  the short command, without the PowerShell wrapper).
- `ok=False` for: `is_error`, a non-zero exit, a timeout, and Gemini's silent end (`denied_actions` with an empty
  response). The last one gets one retry inside the same call that names what was refused.
- `rate_limited` / `auth_error` / `retry_at_ms` from the CLI's own words. `"resets 3pm"`-style times are parsed.
  A task that merely *mentions* rate limiting (in a file name, an edit or a model's prose) must not trip it:
  look only at error fields and stderr of a failed run.
- `quota.py`: `QuotaManager` implements `contracts.Quota`. Takes the seats, a clock and an `emit`. Backoff 5, 15, 45
  minutes when the CLI gives no time. Emits `provider_cooldown` when a seat goes down and when it comes back.
- `MockProvider.invoke_structured` answers `PlanDraft`; `MockProvider.invoke_workspace` writes the files that
  `find_work(prompt)` and `find_files(prompt)` ask for. The project is `mock_project.py`: **Porch Light**, the demo
  debate's own winner, as a small standard-library Python program: read `mock_content.py` and build what it
  describes. Foundation, 4 parts (one `high_risk`), assembly. Real code, real tests. In one part the first attempt
  has a believable bug that its own tests miss and the rival's attack test really catches; the fix attempt fixes it.
  In a second part the rival finds nothing and only grumbles, so the "unproven" path shows too. Duel attempts by the
  three families are three genuinely different implementations: one wrong in a corner, one right but slow, one right
  and fast. `feat` gets a one-part plan that adds one module and its tests to any Python repository.
  Paced by `speed` and `gate` like the rest of the mock: about 70 to 100 s for a whole build at speed 1, 0 = instant.
- `registry.run_write_check(providers)` for `doctor --write-check`: each creates a file and changes it in a throwaway
  git repository under `~/.crucible/tmp` (not `%TEMP%`, see the flags document), tries nothing else, and git decides.

## Workstream 2: git and the gauntlet (`wt-v2-git-gauntlet`, `feat/v2-git-gauntlet`)

Files: `foundry/__init__.py` (docstring only), `foundry/worktree_mgr.py`, `foundry/gauntlet.py`, `foundry/checks.py`,
`prompts/attack.py`, `tests/test_v2_git_gauntlet.py`.

- `checks.py`: `async run_command(cmd, cwd, timeout) -> Ran(exit_code, stdout, stderr, duration_ms)`, on top of
  `providers.base.run_streaming` so that the process tree dies with it; environment from `child_env()` minus every
  variable whose name looks like a secret; `count_tests(output) -> (passed, failed)` for pytest, node's runner,
  cargo, go and jest-like output; `relative_command(profile, path)` resolves `.venv/Scripts/python.exe` in a worktree.
- `worktree_mgr.py`: `WorktreeManager(root, *, run_id, integration_branch, base, profile)` implements `Keeper`.
  Worktrees in `<root>/.crucible_wt/<name>`, branches `crucible/<run>/<name>`. All git through one helper with
  `core.longpaths`, `core.quotepath=false`, hooks and signing off, no prompts. One lock around anything that writes the shared git
  dir. `.git/info/exclude` gets `.crucible_wt/`, `.crucible_duels/`, `.venv/`, `node_modules/`, `__pycache__/`,
  `.pytest_cache/`, `pytest-cache-files-*/`, once.
- `gauntlet.py`: `GauntletEngine(keeper)` implements `Checker`.
  Attack: a prompt from `prompts/attack.py` (`work_marker("attack", …)`, `files_marker([the one attack file])`) →
  the reviewer's turn → put back everything it touched except its attack file → run that file → the whole suite.
  Proof means: a test ran and failed, twice in a row, and it is not the attack file itself that is broken
  (pytest exit code 1, not 2 to 5; no failure during collection caused by the attack file's own syntax).
  Everything else is an unproven note. A passing attack file stays and becomes a regression test.
- Duel: one worktree per contestant from the same base, builds side by side, scope check, attack suites, every suite
  against every implementation, median of three timed runs, winner by (share of passed cells, lint clean, latency).
  Losers' diffs go to `.crucible_duels/<node>/<agent>.patch` in the run's repository root.

## Workstream 3: the foundry (`wt-v2-foundry`, `feat/v2-foundry-scheduler`)

Files: `foundry/repo_mapper.py`, `foundry/architect.py`, `foundry/scheduler.py`, `foundry/checkpoints.py`,
`foundry/toolchain.py`, `foundry/report.py`, `prompts/build.py`, `tests/test_v2_foundry.py`. Leave `foundry/__init__.py` alone.

- `scheduler.py`: `BuildRequest` (dataclass: `entry_kind, title, spec, mode, repo, new: bool, branch, duels, constraints,
  effort, timeout_seconds, auto_ship, mock`) and `FoundryScheduler(request, providers, store, *, keeper, checker,
  quota, …)` implementing `BuildSession`. `keeper`, `checker` and `quota` arrive as factories, so tests use fakes and
  Wave 2 plugs in the real ones. It records through `engine.stream.EventStream`. For `ship` it continues the
  debate's run: it accepts `run_id`, a first `seq` and a first timestamp.
- Affinity: Claude for contracts, interface parts, assembly; GPT for logic; Gemini for data; reviewers: whoever did not build it,
  the least busy first. Seats, not brands: a table of three Claudes works, and a table of one family with one seat
  merges unreviewed and says so.
- Directives: soft ones reach every prompt written afterwards. `!text` cancels every unmerged part and starts it again
  with the rule; `!node-id text` only that one.
- `checkpoints.py`: tables `foundry_runs`, `foundry_tasks`, `foundry_verdicts` in the same database file, opened the way
  `Store` does. Saved at every status change. `load_build(run_id)` gives back request, plan and verdicts;
  resuming keeps what is merged, retries what is not (escalated parts too), and re-checks git before believing it.
- The commands of a project are data in `RepoProfile`: `["{venv}", "-m", "pytest", "-q", "-p", "no:cacheprovider"]`
  style paths are written out as `.venv/Scripts/python.exe` or `.venv/bin/python` by `toolchain.py`.

## Workstream 4: the picture (`wt-v2-tui`, `feat/v2-factory-tui`)

Files: `tui/*`, `scripts/capture_views.py`, `tests/test_v2_tui.py`, `tests/build_script.py`.

`tui/build_state.py` (facts and cues from events, no Textual), `tui/launch_gate.py`, `tui/factory_canvas.py` (layout of
the graph, shared furniture), `tui/floor_*.py` (four rooms), `tui/duel_panel.py`, `tui/quota_widgets.py`,
`tui/debrief_screen.py`.

### Design: four ways to make a thing

The debate's rooms were about ideas; these are about making. Each room keeps its palette and gets a new machine.
Same facts, same reading order: what is happening now, which parts stand, why one broke, how to have a say.

- **War room, the pour.** The champion was cast into an ingot; now it is melted down again. Molten metal runs from the
  crucible through channels cut in the floor, which *are* the dependency graph, into moulds, one per part. A mould
  fills while its builder works, in the builder's colour at the surface. An attack is a hammer: the rival's arm comes
  down, sparks fly, and a real failure splits the casting along a glowing crack. A joined part cools to steel and
  opens the sluice to the next channel.
- **Tribunal, the cathedral.** A black nave at night. Every part is a tall window. Building sets coloured panes one by
  one into the lead; attack is a stone from the dark, and a proven failure is broken glass falling. A joined window
  lights up from behind and throws its colours across the floor.
- **Colosseum, the siege.** Every part is a tower going up brick by brick in falling blocks; the rival is a catapult.
  A failed part loses its top in flying bricks. A joined tower raises its builder's flag. A duel is a three-way
  fight with health bars.
- **Studio, the drawing board.** Fine braille-dot ink on paper: each part an axonometric block, constructed line by line,
  hatched when joined; the rival's red pencil circles what is wrong and writes the reason beside it.

Around them, in every room: the two explaining rows, three crew lines (who does what, who is resting until when), the
last thing that broke in one sentence, a ticker of files and test runs, the whisper bar, the keys.

## Wave 2, integration (one context, `main`)

`runtime.py`, `cli.py` (`ship`, `build`, `feat`, `resume`, `doctor --write-check`), `desk.py`, `tests/test_v2_e2e.py`,
the four scenarios of the spec against real git repositories and real pytest.

## Wave 3

Captures at 100x30 and 160x44 of the five views in all rooms; look at every one; fix; capture again. Then one small
real build with the real CLIs, because mocks cannot show whether the prompts work.

## Review focus

- A builder writes a file outside its globs and everything else is right → bounce, not merge, and the file is gone.
- A reviewer's test is itself broken → never counts as proof.
- Two parts pass alone and fail together → the merge is undone and the second one bounces.
- The window closes in the middle of a merge → `resume` finds a repository it can go on with.
- The user has uncommitted work, or the folder is not a repository, or has no commits → said in one sentence, nothing touched.
- Every model is resting → the build waits, says until when, and goes on by itself.
