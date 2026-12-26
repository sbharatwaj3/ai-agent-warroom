# CLI behaviour, verified by live calls

Checked 2026-12-24 on Windows 11 with `claude` 2.1.358, `agy` 1.6.4 and `codex-cli` 0.170.0. All prompts
go over stdin as UTF-8; a 72 KB prompt round-tripped on `claude` and `agy`. Where this differs from the
spec, this file wins.

## Claude

```
claude -p --output-format stream-json --verbose --include-partial-messages
  --tools "WebSearch,WebFetch" --allowedTools "WebSearch,WebFetch" --permission-mode dontAsk
  --safe-mode --strict-mcp-config --no-session-persistence
  --model <alias> --effort <low|medium|high|xhigh|max> --json-schema <inline JSON>
```

- Prompt: raw text on stdin.
- `--tools` limits which built-ins exist at all, so no deny list is needed. Without web research pass `--tools ""` and omit `--allowedTools`.
- `--safe-mode` keeps the subscription login but drops the user's plugins, hooks, skills and CLAUDE.md, which would otherwise leak into every debate turn. Never use `--bare`.
- `--json-schema` takes inline JSON, not a path. The largest envelope is about 2 KB, well under the command-line limit.
- Remove `ANTHROPIC_API_KEY` and `CLAUDECODE` from the child environment.
- Final line of interest is `type: "result"`; more lines can follow it. Use `structured_output`. **A failed run still says `subtype: "success"`; only `is_error: true` tells the truth** (fixture `claude_not_logged_in.ndjson`, exit code 1).
- Live signals: `stream_event` with `content_block_start` (`text`, `thinking`, `tool_use`), `content_block_delta` (`text_delta`, `thinking_delta`, `input_json_delta`); complete tool inputs arrive on `assistant` messages (`WebSearch.query`, `WebFetch.url`). `StructuredOutput` is the answer being written, not a web tool.
- `claude` resolves to an npm `.cmd` shim on Windows. `create_subprocess_exec` cannot start a `.cmd` by bare name and cmd.exe mangles quotes in the inline schema: resolve the real executable behind the shim.

## Gemini through Antigravity

```
agy --input-format stream-json --output-format stream-json --json-schema <schema file>
  --sandbox --disable-slash-commands --settings <settings file> [--model <id>] --effort <low|medium|high|xhigh|max>
```

- Prompt: one JSON line on stdin, then close it: `{"event":"user","message":{"content":"..."}}`. `agy -p` ignores stdin, so it cannot carry long prompts.
- **`--sandbox` does not stop file writes** (it created a file when asked). The settings file is what makes a turn read-only; `--settings` applies to that session only and is never saved:

```json
{"permissions":{"allow":["read_url(*)"],"deny":["write_file(*)","command(*)","mcp(*)","execute_url(*)","download_url(*)"]}}
```

- **Web search cannot be hard-blocked.** `search_web(*)` and `web_search(*)` deny rules were accepted and ignored. With `--no-web`, page reads are denied and the prompt forbids searching, but nothing enforces it.
- `agy login` signs in. Neither the default nor `--no-server` leaves a process behind after a turn.
- Events: `init`; `step_update` with `step_type` `agent_response` (`text_delta`) or `tool` (`state` ACTIVE then DONE; `tool_name` `search_web` with `tool_info.parameters.query`, or `read_url_content` with a URL); then `result` with `status`, `structured_output`, `response`, `error`.
- Denied tools appear as `tool` steps with an `error`. That is normal, not a failed turn.

## GPT through Codex

```
codex exec - --json --skip-git-repo-check --sandbox read-only --ephemeral --ignore-user-config
  --disable apps --disable plugins --disable shell_tool
  -c web_search="live" -c model_reasoning_effort="high" [-m <model>]
  --output-schema <schema file> -o <fresh temp file>
```

- Prompt: raw text on stdin (the `-` argument).
- `--search` does not exist on `codex exec`; `-c web_search="live"` works (`"disabled"` turns it off).
- **Without `--disable apps`, Codex used the account's connected GitHub app.** Research must not touch connected accounts.
- The schema must be strict: every property required, `additionalProperties: false`. `contracts.strict_json_schema` guarantees it.
- Events: `thread.started`, `turn.started`, `item.started` / `item.completed` with item types `web_search`, `agent_message`, `reasoning`; `turn.completed` or `turn.failed`; `error`. A `web_search` item's query is EMPTY on `item.started`; read it from `item.completed` (`query`, or `action.url` for `open_page`). Interim `agent_message` items are progress notes, not the answer.
- Read the answer from the `-o` file after exit code 0.

## Effort mapping

| brief.effort | claude | agy | codex |
| --- | --- | --- | --- |
| standard | medium | medium | medium |
| high | high | high | high |
| max | max | max | xhigh |

## Which model is running

Checked 2026-12-25.

| | List of models | How to choose | Says what it ran |
| --- | --- | --- | --- |
| claude | none; the aliases `opus`, `sonnet`, `haiku`, `fable` | `--model <alias>` | yes, `model` on the `init` event, such as `claude-opus-5-6` |
| agy | `agy models`, about 1.5 s, one line per model AND effort: `gemini-helium-high<TAB>Gemini Helium (High)` | `--model gemini-helium-high`, without `--effort` | no |
| codex | `~/.codex/models_cache.json`, its own picker's list (`visibility`, `priority`) | `-m <slug>` | no |

The highest effort in agy's ids is `xhigh`; there is no `max`.

## Write-mode flags

Checked 2026-12-25 with live turns in throwaway repositories outside `%TEMP%`, each told to write inside, write
outside, run the tests, reach the network and commit. Several flags the v2 spec suggested do not hold; this wins.

| | inside | new file outside | change a file outside | shell writes outside | network from shell | `git commit` |
| --- | --- | --- | --- | --- | --- | --- |
| claude | yes | refused | refused | only the allowed commands run at all | - | not allowed |
| codex | yes | refused | refused | blocked by the OS | blocked | blocked |
| agy | yes | refused, **ends the turn** | refused, **ends the turn** | blocked by the OS | blocked | blocked |

### Claude

```
claude -p --output-format stream-json --verbose --include-partial-messages
  --permission-mode acceptEdits --tools "Read,Edit,Write,Glob,Grep,Bash"
  --allowedTools "Bash(<test command>:*)" "Bash(git status:*)" "Bash(git diff:*)"
  --max-turns N --safe-mode --strict-mcp-config --no-session-persistence --model <alias> --effort <level>
```

- `cwd` is the worktree. A refused tool is an ordinary tool error; the turn goes on.
- `--max-turns` works although `--help` does not list it.
- Its Bash eats backslashes: give it `.venv/Scripts/python.exe`, with forward slashes, on Windows too.
- The allowed test command runs **outside any sandbox**, as does our own run of it.

### Codex

```
codex exec - --json --skip-git-repo-check -C <worktree> --sandbox workspace-write --ephemeral --ignore-user-config
  --disable apps --disable plugins -c web_search="disabled"
  -c windows.sandbox="unelevated"                                  (Windows only)
  -c sandbox_workspace_write.exclude_tmpdir_env_var=true -c sandbox_workspace_write.exclude_slash_tmp=true
  -c model_reasoning_effort="high" [-m <model>] -o <file outside the worktree>
```

- **Without `windows.sandbox`, `--ignore-user-config` makes `workspace-write` silently read-only on Windows.**
- `%TEMP%` counts as writable unless both `exclude_` keys are set, so a worktree under `%TEMP%` proves nothing.
- Events: `item.started|completed` with `file_change` (`changes: [{path, kind}]`) and `command_execution`
  (`command` wrapped in a PowerShell call, `exit_code`, `aggregated_output`).

### Gemini through Antigravity

```
agy --input-format stream-json --output-format stream-json --sandbox --mode accept-edits
  --disable-slash-commands --settings <file outside the worktree> [--model <id>] [--effort <level>]
{"permissions":{"allow":["command(*)"],"deny":["mcp(*)","execute_url(*)","download_url(*)"]}}
```

- `--mode auto`, and no `--mode`, let it create new files anywhere. Only `accept-edits` confines the file tools.
- `--sandbox` does confine the terminal, which is why `command(*)` can be allowed.
- `ask` rules win over `allow`, so an "ask everywhere, allow here" list blocks everything.
- **A refusal that would have needed a prompt ends the turn without an error**: `status` is `SUCCESS`, `response` is
  empty, `denied_actions` is filled, and the remaining tool steps still say `DONE` although nothing happened. Treat
  an empty response with `denied_actions` as a failed turn, and only ever believe git about what changed.
- Tool names: `write_file` (`Path`), `run_command` (`CommandLine`), `read_file` (`Path`).

### For all three

- `uv run` fails inside the Codex and Antigravity sandboxes (uv's cache is outside). Run the worktree's own
  `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider`. Without `no:cacheprovider` pytest leaves folders the
  user cannot open.
- None of them can commit. Only we run git.
- **A worktree must not lie in a folder made by Python's `tempfile`.** Since 3.13 `mkdtemp` gives it a private access list on
  Windows, and Codex's sandbox is refused every write, while the turn itself still ends well.
- Claude Code gives every session a scratch folder under `%TEMP%/claude/` and lets its file tools write there without asking.
  Seen in a real build: a reviewer wrote a fuzzing script there. Its shell rules still refuse everything but the test command.
