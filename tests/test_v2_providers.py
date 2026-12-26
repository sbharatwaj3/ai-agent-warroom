"""The second act's providers: turns with write access, who is resting, and the mock that builds Porch Light."""

import asyncio
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_providers import ALL, SPAWNER, Fake, alive, wait_until

from crucible.contracts import (
    ASSEMBLY,
    FOUNDATION,
    AgentId,
    AgentVisualState,
    PlanDraft,
    ProviderQuotaStatus,
    WorkshopError,
    WorkspaceTurnResult,
    files_marker,
    work_marker,
)
from crucible.providers import (
    ClaudeProvider,
    GeminiProvider,
    GptProvider,
    MockProvider,
    QuotaManager,
    base,
    build_providers,
    mock_project,
    run_write_check,
)
from crucible.providers.limits import read_refusal

# ruff: noqa: ASYNC221, ASYNC240  (test helpers run short processes and touch files)

CLAUDE, GEMINI, GPT = AgentId.CLAUDE, AgentId.GEMINI, AgentId.GPT
PYTEST = [".venv\\Scripts\\python.exe", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
NOW = datetime(2026, 12, 25, 13, 0, tzinfo=UTC).timestamp()


# ---- one turn with write access ----


async def work(fake, cwd, **kw):
    args = dict(prompt="build it", owned_globs=["src/*"], max_turns=30, timeout_seconds=60, commands=[PYTEST]) | kw
    return await fake.provider.invoke_workspace(cwd=str(cwd), on_event=fake.on_event, **args)


def tools(events):
    return [tuple(e.payload.values()) for e in events if e.event_type == "node_tool_activity"]


def claude_use(name, n, **inputs):
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": f"t{n}", "name": name, "input": inputs}]}})


def claude_result(n, is_error=False):
    return json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": f"t{n}", "is_error": is_error, "content": "x"}]}})


def agy_step(n, state, tool, output=None, error=None, **params):
    info = {"name": tool, "parameters": params} | ({"output": output} if output else {})
    if error:
        info["error"] = {"type": "TOOL_ERROR", "message": error}
    return json.dumps({"event": "step_update", "step_update": {
        "step_index": n, "state": state, "step_type": "tool", "tool_name": tool, "tool_info": info}})


def agy_end(response="", denied=(), status="SUCCESS", **extra):
    return json.dumps({"event": "result", "result": {
        "status": status, "response": response,
        "denied_actions": [{"action": a, "display_name": "Edit"} for a in denied]} | extra})


def codex_item(phase, kind, **fields):
    return json.dumps({"type": f"item.{phase}", "item": {"type": kind, **fields}})


SHELL = '"C:\\\\Windows\\\\System32\\\\WindowsPowerShell\\\\v1.0\\\\powershell.exe" -Command '.replace("\\\\", "\\")


def busy_turn(cls, cwd):
    """The same piece of work as each CLI reports it: read, edit, a test run that fails, one that passes."""
    calc, run = str(cwd / "src" / "calc.py"), "python -m pytest -q"
    if cls is ClaudeProvider:
        return {"stdout": [
            claude_use("Read", 1, file_path=calc), claude_result(1),
            claude_use("Edit", 2, file_path=calc, old_string="a", new_string="b"), claude_result(2),
            claude_use("Bash", 3, command=run), claude_result(3, is_error=True),
            claude_use("Bash", 4, command=f"cd {cwd.as_posix()} && {run}"), claude_result(4),
            json.dumps({"type": "result", "is_error": False, "result": "All done."})]}
    if cls is GeminiProvider:
        return {"stdout": [
            agy_step(1, "ACTIVE", "read_file", Path=calc), agy_step(1, "DONE", "read_file", Path=calc),
            agy_step(2, "ACTIVE", "write_file", Path=calc), agy_step(2, "DONE", "write_file", Path=calc),
            agy_step(3, "ACTIVE", "run_command", CommandLine=run),
            agy_step(3, "DONE", "run_command", CommandLine=run, output="Command exited with code 1.\nboom"),
            agy_step(4, "ACTIVE", "run_command", CommandLine=run),
            agy_step(4, "DONE", "run_command", CommandLine=run, output="Command exited with code 0.\nok"),
            agy_end("All done.")]}
    return {"out": "All done.", "stdout": [
        codex_item("completed", "file_change", changes=[{"path": calc, "kind": "update"}], status="completed"),
        *(codex_item(phase, "command_execution", command=f'{SHELL}"{run}"', exit_code=code, status="completed")
          for phase, code in (("started", None), ("completed", 1), ("started", None), ("completed", 0))),
        json.dumps({"type": "turn.completed"})]}


@pytest.fixture
def tree(tmp_path):
    cwd = tmp_path / "tree"
    (cwd / "src").mkdir(parents=True)
    (cwd / "src" / "calc.py").write_text("x = 1\n")
    return cwd


@pytest.mark.parametrize("cls", ALL)
async def test_a_turn_shows_what_it_does_and_ends_well(tmp_path, tree, cls):
    fake = Fake(cls(), tmp_path, busy_turn(cls, tree))
    result = await work(fake, tree)
    run = "python -m pytest -q"
    looked = [] if cls is GptProvider else [("read", "src/calc.py", True)]
    assert tools(fake.events) == [*looked, ("edit", "src/calc.py", True), ("run", run, None), ("run", run, False),
                                  ("run", run, None), ("run", run, True)]
    assert result.ok and result.agent is cls.agent_id and result.error_message is None
    assert (result.files_touched, result.commands_run) == (["src/calc.py"], [run, run])
    assert result.summary == "All done." and result.duration_ms > 0
    assert fake.of("agent_state")[-1].visual_state is AgentVisualState.DONE
    assert Path(fake.calls[0]["cwd"]).resolve() == tree.resolve()


@pytest.mark.parametrize("cls", ALL)
async def test_nothing_of_ours_lands_in_the_worktree_and_keys_stay_home(tmp_path, tree, cls, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("CLAUDECODE", "1")
    fake = Fake(cls(), tmp_path, busy_turn(cls, tree))
    await work(fake, tree, prompt="long " * 20_000)
    [call] = fake.calls
    assert call["cwd_files"] == ["src"] and [p.name for p in tree.iterdir()] == ["src"]
    assert call["env"] == {"ANTHROPIC_API_KEY": None, "CLAUDECODE": None, "PYTHONUTF8": "1"}
    assert "long long" in call["stdin"] and max(map(len, call["argv"])) < 1000


def value_after(argv, flag):
    return argv[argv.index(flag) + 1]


async def test_claude_write_flags(tmp_path, tree):
    fake = Fake(ClaudeProvider(model="sonnet"), tmp_path, busy_turn(ClaudeProvider, tree))
    await work(fake, tree, effort="standard")
    argv = fake.calls[0]["argv"]
    assert value_after(argv, "--permission-mode") == "acceptEdits"
    assert value_after(argv, "--tools") == "Read,Edit,Write,Glob,Grep,Bash"
    at = argv.index("--allowedTools")
    assert argv[at + 1:at + 4] == ["Bash(.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider:*)",
                                   "Bash(git status:*)", "Bash(git diff:*)"]
    assert argv[at + 4] == "--max-turns" and argv[at + 5] == "30"
    assert {"--safe-mode", "--strict-mcp-config", "--no-session-persistence", "--verbose"} <= set(argv)
    assert (value_after(argv, "--model"), value_after(argv, "--effort")) == ("sonnet", "medium")
    assert not {"--json-schema", "--bare", "--dangerously-skip-permissions"} & set(argv)


async def test_codex_write_flags(tmp_path, tree, monkeypatch):
    fake = Fake(GptProvider(model="gpt-x"), tmp_path, busy_turn(GptProvider, tree))
    await work(fake, tree, effort="max")
    argv = fake.calls[0]["argv"]
    assert argv[:2] == ["exec", "-"] and value_after(argv, "--sandbox") == "workspace-write"
    assert value_after(argv, "-C") == str(tree) and value_after(argv, "-m") == "gpt-x"
    settings = [argv[i + 1] for i, a in enumerate(argv) if a == "-c"]
    assert {'web_search="disabled"', 'model_reasoning_effort="xhigh"',
            "sandbox_workspace_write.exclude_tmpdir_env_var=true",
            "sandbox_workspace_write.exclude_slash_tmp=true"} <= set(settings)
    assert ('windows.sandbox="unelevated"' in settings) == (sys.platform == "win32")
    assert [argv[i + 1] for i, a in enumerate(argv) if a == "--disable"] == ["apps", "plugins"]
    assert {"--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "--json"} <= set(argv)
    assert tree not in Path(value_after(argv, "-o")).parents


async def test_gemini_write_flags(tmp_path, tree):
    fake = Fake(GeminiProvider(model="gemini-helium-*"), tmp_path, busy_turn(GeminiProvider, tree))
    await work(fake, tree, effort="max")
    [call] = fake.calls
    argv = call["argv"]
    assert "--sandbox" in argv and value_after(argv, "--mode") == "accept-edits"
    assert value_after(argv, "--model") == "gemini-helium-xhigh" and "--effort" not in argv
    assert json.loads(call["settings"]) == {"permissions": {
        "allow": ["command(*)"], "deny": ["mcp(*)", "execute_url(*)", "download_url(*)"]}}
    assert "--json-schema" not in argv and tree not in Path(value_after(argv, "--settings")).parents
    message = json.loads(call["stdin"])
    assert message["event"] == "user" and message["message"]["content"].startswith("build it")


async def test_a_file_outside_the_worktree_never_shows_its_path(tmp_path, tree):
    outside = str(tmp_path / "secret-folder" / "notes.txt")
    turn = {"stdout": [claude_use("Write", 1, file_path=outside, content="x"), claude_result(1, is_error=True),
                       claude_use("Grep", 2, pattern="def main"), claude_result(2),
                       json.dumps({"type": "result", "is_error": False, "result": "ok"})]}
    fake = Fake(ClaudeProvider(), tmp_path, turn)
    result = await work(fake, tree)
    assert tools(fake.events) == [("edit", "…/notes.txt", False), ("search", "def main", True)]
    assert result.ok and result.files_touched == []


@pytest.mark.parametrize("wrapped,short", [
    (f'{SHELL}"python -m pytest -q"', "python -m pytest -q"),
    (f"{SHELL}'git status'", "git status"),
    (f'{SHELL}"rg \\"def x\\" src"', 'rg "def x" src'),
    ('/bin/bash -lc "npm test"', "npm test"),
    ("bash -lc ls", "ls"),
    ("npm   test\n  --silent", "npm test --silent"),
])
def test_short_command(wrapped, short):
    assert base.short_command(wrapped, None) == short


def test_short_command_drops_the_folder_we_are_in(tmp_path):
    for path in (str(tmp_path), tmp_path.as_posix()):
        assert base.short_command(f'cd "{path}" && {path}/.venv/bin/python -m pytest', tmp_path) \
            == ".venv/bin/python -m pytest"


# ---- how a turn can go wrong ----


async def test_gemini_silent_end_gets_one_retry_that_says_what_was_refused(tmp_path, tree):
    lost = str(tmp_path / "elsewhere" / "log.txt")
    silent = {"stdout": [agy_step(1, "ERROR", "write_file", error="denied", Path=lost),
                         agy_step(2, "DONE", "write_file", Path=str(tree / "src" / "never.py")),
                         agy_end(denied=["write_file"])]}
    fake = Fake(GeminiProvider(), tmp_path, silent, busy_turn(GeminiProvider, tree))
    result = await work(fake, tree)
    assert result.ok and result.summary == "All done." and result.files_touched == ["src/calc.py"]
    first, second = (json.loads(c["stdin"])["message"]["content"] for c in fake.calls)
    assert "refused" not in first and second.startswith("build it")
    assert "write_file" in second and "log.txt" in second
    # it said DONE, but nothing is there
    assert ("edit", "src/never.py", False) in tools(fake.events)


async def test_gemini_refused_twice_is_a_failed_turn(tmp_path, tree):
    fake = Fake(GeminiProvider(), tmp_path, {"stdout": [agy_end(denied=["write_file", "write_file"])]})
    result = await work(fake, tree)
    assert len(fake.calls) == 2 and not result.ok
    assert "refused" in result.error_message and "write_file" in result.error_message
    assert not result.rate_limited and not result.auth_error
    assert fake.events[-1].visual_state is AgentVisualState.ERROR


async def test_gemini_refusal_with_an_answer_is_fine(tmp_path, tree):
    fake = Fake(GeminiProvider(), tmp_path, {"stdout": [agy_end("Done anyway.", denied=["mcp"])]})
    assert (await work(fake, tree)).ok and len(fake.calls) == 1


def failing(cls, message, **kw):
    """Each CLI's own way of saying that a run failed."""
    if cls is ClaudeProvider:
        line = {"type": "result", "subtype": "success", "is_error": True, "result": message}
    elif cls is GeminiProvider:
        line = {"event": "result", "result": {"status": "ERROR", "error": message}}
    else:
        line = {"type": "turn.failed", "error": {"message": message}}
    return {"stdout": [json.dumps(line)], "rc": 1} | kw


@pytest.mark.parametrize("rc", [0, 1])
@pytest.mark.parametrize("cls", ALL)
async def test_an_error_is_never_a_success(tmp_path, tree, cls, rc):
    fake = Fake(cls(), tmp_path, failing(cls, "the model broke down", rc=rc))
    result = await work(fake, tree)
    assert not result.ok and "the model broke down" in result.error_message
    assert not result.rate_limited and not result.auth_error and result.retry_at_ms is None


@pytest.mark.parametrize("cls", ALL)
async def test_a_bad_exit_or_an_unfinished_stream_is_a_failure(tmp_path, tree, cls):
    for n, change in enumerate(({"rc": 3, "stderr": "boom"}, {"stdout": []})):
        (tmp_path / str(n)).mkdir()
        fake = Fake(cls(), tmp_path / str(n), busy_turn(cls, tree) | change)
        result = await work(fake, tree)
        assert not result.ok and result.error_message


@pytest.mark.parametrize("cls", ALL)
@pytest.mark.parametrize("where", ["field", "stderr"])
async def test_a_used_up_limit_is_recognised(tmp_path, tree, cls, where):
    words = "You've hit your usage limit. Try again in 2 hours 30 minutes."
    turn = failing(cls, words) if where == "field" else {"stdout": [], "rc": 1, "stderr": words}
    result = await work(Fake(cls(), tmp_path, turn), tree)
    assert result.rate_limited and not result.ok and not result.auth_error
    assert result.retry_at_ms / 1000 - datetime.now().timestamp() == pytest.approx(9000, abs=30)


@pytest.mark.parametrize("cls", ALL)
async def test_work_about_rate_limits_is_not_a_rate_limit(tmp_path, tree, cls):
    (tree / "src" / "rate_limit_exceeded.py").write_text("")
    turn = json.loads(json.dumps(busy_turn(cls, tree)).replace("calc.py", "rate_limit_exceeded.py")
                      .replace("All done.", "Rate limit exceeded now returns 429 too many requests."))
    result = await work(Fake(cls(), tmp_path, turn), tree)
    assert result.ok and not result.rate_limited
    (tmp_path / "b").mkdir()
    turn["rc"], turn["stderr"] = 1, "could not patch src/rate_limit_exceeded.py or tests/test_rate_limited.py"
    result = await work(Fake(cls(), tmp_path / "b", turn), tree)
    assert not result.ok and not result.rate_limited


async def test_signed_out_and_not_installed(tmp_path, tree):
    fake = Fake(ClaudeProvider(), tmp_path, failing(ClaudeProvider, "Not logged in · Please run /login"))
    result = await work(fake, tree)
    assert result.auth_error and not result.rate_limited and "claude auth login" in result.error_message
    fake.provider.locate = lambda: None
    result = await work(fake, tree)
    assert result.auth_error and "npm install" in result.error_message and len(fake.calls) == 1


async def test_a_missing_folder_is_a_failed_turn(tmp_path):
    result = await work(Fake(ClaudeProvider(), tmp_path, {"stdout": []}), tmp_path / "gone")
    assert not result.ok and "could not start" in result.error_message


@pytest.mark.parametrize("how", ["cancel", "timeout"])
async def test_a_turn_that_is_stopped_leaves_no_process(tmp_path, tree, how):
    provider, pids = ClaudeProvider(), []
    pid_file = tmp_path / "pids"
    code = SPAWNER.replace("print(os.getpid(), g.pid, flush=True)",
                           f"open({str(pid_file)!r}, 'w').write(f'{{os.getpid()}} {{g.pid}} ')")
    provider.locate = lambda: [sys.executable, "-c", code]

    async def ignore(_event): ...

    task = asyncio.create_task(provider.invoke_workspace(
        cwd=str(tree), prompt="x", owned_globs=[], max_turns=1, on_event=ignore,
        timeout_seconds=3 if how == "timeout" else 30))
    await wait_until(lambda: pid_file.exists() and pid_file.read_text().endswith(" "))
    pids = [int(p) for p in pid_file.read_text().split()]
    if how == "cancel":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        result = await task
        assert not result.ok and "timed out after 3s" in result.error_message
    await wait_until(lambda: not any(map(alive, pids)), timeout=5)


# ---- what the CLIs say about limits ----


@pytest.mark.parametrize("text,minutes", [
    ("Claude AI usage limit reached|1766670000", None),
    ("You've hit your limit · resets 3pm (UTC)", 120),
    ("5-hour limit reached ∙ resets 3:45pm (UTC)", 165),
    ("You've hit your session limit · resets 9am (UTC)", 20 * 60),
    ("Weekly limit reached. Resets Dec 28, 1pm (UTC)", 3 * 24 * 60),
    ("Weekly limit reached. Resets Jan 2 at 1pm (UTC)", 8 * 24 * 60),
    ("You've hit your usage limit. Try again at Dec 26th, 2026 1:30 PM (UTC).", 24 * 60 + 30),
    ("You've hit your weekly limit · resets Mon 1:00pm (UTC)", 3 * 24 * 60),
    ("RESOURCE_EXHAUSTED: quota will reset after 2h15m30s.", 135.5),
    ("Rate limit reached for the model. Please try again in 1 day 3 hours", 27 * 60),
    ("exceeded retry limit, last status: 429 Too Many Requests, retry-after: 120", 2),
    ("usage limit reached, resets at 2026-12-25T14:00:00Z", 60),
    ("You've hit your limit · resets 12:58pm (UTC)", -2),  # just past, not tomorrow
    ("Quota exceeded.", None),
    ('API Error: {"type":"error","error":{"type":"rate_limit_error"}}', None),
    ("API Error: 529 overloaded_error", None),
    ("You've hit your limit, resets 31:99pm", None),
])
def test_limits_and_when_they_end(text, minutes):
    limited, signed_out, retry_at = read_refusal(text, NOW)
    assert limited and not signed_out
    if "|" in text:
        assert retry_at == 1766670000_000
    else:
        assert retry_at == (None if minutes is None else round((NOW + minutes * 60) * 1000))


def test_a_reset_time_without_a_zone_is_this_machines_clock():
    expected = datetime.fromtimestamp(NOW).replace(hour=15)
    when = read_refusal("You've hit your limit, resets 3pm", NOW)[2] / 1000
    assert datetime.fromtimestamp(when).hour == 15 and abs(when - expected.timestamp()) in (0, 86400)


@pytest.mark.parametrize("text", [
    "Not logged in · Please run /login", "Error: 401 Unauthorized", "Invalid API key", "Please sign in again",
    "authentication_error: OAuth token has expired",
])
def test_signed_out(text):
    assert read_refusal(text, NOW) == (False, True, None)


@pytest.mark.parametrize("text", [
    "", "Reached maximum number of turns (30)", "exceeded the 64 KB limit", "AssertionError: 429 != 200",
    "failed to edit src/login.py", "tests/test_rate_limit.py failed", "cannot open rate_limited.py",
    "operator + is overloaded", "timed out after 600s",
])
def test_ordinary_trouble_is_neither(text):
    assert read_refusal(text, NOW) == (False, False, None)


# ---- who is free, who is resting ----


class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


@pytest.fixture
def desk():
    """(quota manager for three brands, its clock, what it emitted)"""
    return seats(CLAUDE, GEMINI, GPT)


def seats(*agents):
    clock, log = Clock(), []
    return QuotaManager(agents, clock, lambda kind, **kw: log.append((kind, kw))), clock, log


def limited(agent, retry_at_ms=None):
    return WorkspaceTurnResult(agent=agent, ok=False, rate_limited=True, retry_at_ms=retry_at_ms, error_message="hit")


def status(quota, agent):
    return next(s for s in quota.states() if s.agent is agent)


async def test_borrow_takes_the_first_preferred_seat_that_is_free(desk):
    quota, _, _ = desk
    assert await quota.borrow([GPT, CLAUDE]) is GPT
    assert status(quota, GPT).status is ProviderQuotaStatus.BUSY
    assert await quota.borrow([GPT, CLAUDE]) is CLAUDE
    assert await quota.borrow([GPT, CLAUDE]) is GEMINI  # nobody preferred is free
    waiting = asyncio.create_task(quota.borrow([CLAUDE]))
    await asyncio.sleep(0.01)
    assert not waiting.done()
    quota.give_back(GEMINI)
    assert await waiting is GEMINI


async def test_a_reviewer_is_never_the_builder_nor_its_family_while_another_works():
    quota, _, _ = seats(CLAUDE, AgentId.CLAUDE_2, GEMINI)
    assert await quota.borrow([AgentId.CLAUDE_2], avoid=[CLAUDE]) is GEMINI
    waiting = asyncio.create_task(quota.borrow([], avoid=[CLAUDE]))  # Gemini is busy, not gone: worth the wait
    await asyncio.sleep(0.01)
    assert not waiting.done()
    quota.note(limited(GEMINI))
    assert await waiting is AgentId.CLAUDE_2


async def test_avoided_seats_are_never_returned():
    quota, _, _ = seats(CLAUDE)
    with pytest.raises(WorkshopError):
        await quota.borrow([CLAUDE], avoid=[CLAUDE])


async def test_a_limit_rests_the_seat_until_the_cli_says_so(desk):
    quota, clock, log = desk
    until = round((clock.now + 3600) * 1000)
    assert await quota.borrow([CLAUDE]) is CLAUDE
    assert quota.note(limited(CLAUDE, until)) is True
    quota.give_back(CLAUDE)
    state = status(quota, CLAUDE)
    assert (state.status, state.cooldown_until_ms) == (ProviderQuotaStatus.COOLDOWN, until)
    [(kind, event)] = log
    assert kind == "provider_cooldown" and event["agent"] is CLAUDE and event["summary"]
    assert event["payload"].keys() == {"status", "until_ms", "reason", "moved_to"}
    assert (event["payload"]["status"], event["payload"]["until_ms"]) == ("COOLDOWN", until)
    assert await quota.borrow([CLAUDE]) is not CLAUDE
    clock.now += 3601
    assert status(quota, CLAUDE).status is ProviderQuotaStatus.HEALTHY
    assert log[-1][1]["payload"]["status"] == "HEALTHY" and len(log) == 2
    assert await quota.borrow([CLAUDE]) is CLAUDE


async def test_backoff_grows_and_a_good_turn_resets_it(desk):
    quota, clock, _ = desk
    rests = []
    for ok_first in (False, False, False, False, True):
        if ok_first:
            quota.note(WorkspaceTurnResult(agent=GPT, ok=True))
        assert quota.note(limited(GPT))
        rests.append(round(status(quota, GPT).cooldown_until_ms / 1000 - clock.now) // 60)
        clock.now += rests[-1] * 60 + 1
        quota.states()
    assert rests == [5, 15, 45, 45, 5]


async def test_a_reset_time_in_the_past_or_wrong_twice_is_not_believed(desk):
    quota, clock, _ = desk
    quota.note(limited(GPT, round(clock.now * 1000) - 5000))
    assert status(quota, GPT).cooldown_until_ms == round((clock.now + 300) * 1000)
    clock.now += 301
    quota.states()
    quota.note(limited(GPT, round(clock.now * 1000) + 1000))  # "in a second", right after the last limit
    assert status(quota, GPT).cooldown_until_ms == round((clock.now + 900) * 1000)


async def test_signed_out_is_offline_for_good(desk):
    quota, clock, log = desk
    for agent in (CLAUDE, GEMINI, GPT):
        assert quota.note(WorkspaceTurnResult(agent=agent, ok=False, auth_error=True, error_message="claude: no login"))
        clock.now += 1e6
        assert status(quota, agent).status is ProviderQuotaStatus.OFFLINE
    assert [e["payload"]["until_ms"] for _, e in log] == [0, 0, 0] and "no login" in log[0][1]["payload"]["reason"]
    with pytest.raises(WorkshopError, match="warroom doctor"):
        await quota.borrow([CLAUDE])


async def test_waiting_ends_when_the_last_seat_goes_offline(desk):
    quota, _, _ = desk
    for agent in (CLAUDE, GEMINI):
        quota.note(WorkspaceTurnResult(agent=agent, ok=False, auth_error=True))
    await quota.borrow([GPT])
    waiting = asyncio.create_task(quota.borrow([GPT]))
    await asyncio.sleep(0.01)
    quota.note(WorkspaceTurnResult(agent=GPT, ok=False, auth_error=True))
    with pytest.raises(WorkshopError):
        await waiting


async def test_everybody_resting_is_waited_out_in_real_time():
    log = []
    quota = QuotaManager([CLAUDE, GPT], emit=lambda kind, **kw: log.append(kw["payload"]["status"]))
    soon = round(datetime.now().timestamp() * 1000) + 150
    quota.note(limited(CLAUDE, soon + 60_000))
    quota.note(limited(GPT, soon))
    assert await asyncio.wait_for(quota.borrow([CLAUDE]), 5) is GPT
    assert log == ["COOLDOWN", "COOLDOWN", "HEALTHY"]


async def test_an_ordinary_failure_rests_nobody(desk):
    quota, _, log = desk
    assert quota.note(WorkspaceTurnResult(agent=GPT, ok=False, error_message="timed out")) is False
    assert status(quota, GPT).status is ProviderQuotaStatus.HEALTHY and status(quota, GPT).last_error == "timed out"
    assert not log


async def test_a_rest_that_ends_early_does_not_lend_a_held_seat_twice():
    quota, clock, _ = seats(GPT)
    await quota.borrow([GPT])
    quota.note(limited(GPT))
    clock.now += 301
    assert status(quota, GPT).status is ProviderQuotaStatus.BUSY
    quota.give_back(GPT)
    assert await quota.borrow([]) is GPT


async def test_a_borrower_who_gives_up_leaves_no_trace(desk):
    quota, _, _ = desk
    for agent in (CLAUDE, GEMINI, GPT):
        await quota.borrow([agent])
    waiting = asyncio.create_task(quota.borrow([GPT]))
    await asyncio.sleep(0.01)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    quota.give_back(GPT)
    assert await quota.borrow([GPT]) is GPT


def test_credit_and_states_are_copies():
    quota, _, _ = seats(CLAUDE, GPT)
    quota.credit(GPT, tasks=2, kills=1)
    quota.credit(GPT, duels=1)
    state = quota.states()[1]
    assert (state.tasks_completed, state.gauntlet_kills_proven, state.duels_won) == (2, 1, 1)
    state.tasks_completed = 99
    assert quota.states()[1].tasks_completed == 2


# ---- the mock builds Porch Light ----

PLAN, FEAT = mock_project.PLAN, mock_project.FEAT_PLAN


def globs_of(plan, node):
    if node in (FOUNDATION, ASSEMBLY):
        return getattr(plan, f"{node}_globs")
    return next(p.owned_globs for p in plan.parts if p.node_id == node)


async def mock_work(cwd, kind, node, attempt=1, *, who=CLAUDE, files=None, plan=PLAN, log=None, extra="", mock=None):
    async def on_event(event):
        if log is not None:
            log.append(event)

    globs = files or globs_of(plan, node)
    return await (mock or MockProvider(who, speed=0)).invoke_workspace(
        cwd=str(cwd), prompt=f"{work_marker(kind, node, attempt)}\n{files_marker(globs)}\n{extra}",
        owned_globs=globs, max_turns=30, timeout_seconds=60, on_event=on_event, commands=[PYTEST])


def suite(cwd, *paths):
    """Our own run of the tests, in a process of its own. (exit code, output)"""
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *paths], cwd=cwd,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    return done.returncode, done.stdout + done.stderr


def failed(output):
    """The test files with a failure in them."""
    return set(re.findall(r"(?m)^FAILED ([^:]+)::", output.replace("\\", "/")))


def attack_file(node, n=1):
    return f"tests/test_gauntlet_{node.replace('-', '_')}_{n}.py"


def tree_of(cwd):
    return {p.relative_to(cwd).as_posix() for p in cwd.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


async def ask_plan(prompt):
    async def ignore(_event): ...

    return await MockProvider(CLAUDE, speed=0).invoke_structured(
        prompt=prompt, response_model=PlanDraft, web_research=False, effort="high", timeout_seconds=60,
        on_event=ignore)


@pytest.mark.parametrize("prompt,name,parts", [
    (work_marker("plan", "ship") + "\nPorch Light", "porch-light", 4),
    (work_marker("plan", "feat") + "\nadd something", "quiet-hours", 1),
    ("Plan a change to this existing repository.", "quiet-hours", 1),
])
async def test_mock_plans_are_sound(prompt, name, parts):
    plan = await ask_plan(prompt)
    assert (plan.project_name, len(plan.parts), plan.packages, plan.stack) == (name, parts, [], "python")
    ids = [p.node_id for p in plan.parts]
    assert all(re.fullmatch(r"[a-z][a-z0-9-]*", i) for i in ids) and not {FOUNDATION, ASSEMBLY} & set(ids)
    owned = [g for node in (FOUNDATION, *ids, ASSEMBLY) for g in globs_of(plan, node)]
    assert len(owned) == len(set(owned)) and not any("*" in g or "\\" in g for g in owned)
    assert sum(p.high_risk for p in plan.parts) == (1 if parts > 1 else 0)
    for i, part in enumerate(plan.parts):
        assert set(part.depends_on) <= set(ids[:i])
        assert len(part.title.split()) <= 3 and len(part.blurb.split()) <= 14
        assert 3 <= len(part.acceptance_checks) <= 6
        assert any(g.startswith("tests/test_") for g in part.owned_globs)
        for owned_file in part.owned_globs:
            assert owned_file in part.instructions


def test_the_parts_are_the_ones_the_debate_described():
    from crucible.providers.mock_content import CONCEPTS

    assert {p.node_id for p in PLAN.parts} == {module for module, _ in CONCEPTS["Porch Light"]["modules"]}


async def test_porch_light_is_built_broken_fixed_and_works(tmp_path):
    order = [("contracts", FOUNDATION), *(("build", p.node_id) for p in PLAN.parts), ("integrate", ASSEMBLY)]
    broken, attacks = [], []
    builder = {"overlap": GEMINI}
    for kind, node in order:
        log, before = [], tree_of(tmp_path)
        result = await mock_work(tmp_path, kind, node, who=builder.get(node, CLAUDE), log=log)
        assert result.ok and result.summary and sorted(result.files_touched) == sorted(globs_of(PLAN, node))
        assert tree_of(tmp_path) - before == set(globs_of(PLAN, node))
        assert len(tools(log)) >= 5 and tools(log)[-1][0] == "run" and result.commands_run
        if kind == "contracts":
            continue
        path = attack_file(node)
        result = await mock_work(tmp_path, "attack", node, who=GPT, files=[path])
        assert result.ok and result.files_touched == [path]
        attacks.append((tmp_path / path).read_text(encoding="utf-8"))
        code, output = suite(tmp_path)
        if code:
            assert code == 1 and failed(output) == {path}, output  # its own tests miss the bug
            broken.append(node)
            fixed = await mock_work(tmp_path, "fix", node, 2, extra=f"{path} failed:\n{output}", log=(log := []))
            assert fixed.ok and ("read", path, True) in tools(log)
            assert set(fixed.files_touched) <= set(globs_of(PLAN, node))
            again = attack_file(node, 2)
            await mock_work(tmp_path, "attack", node, 2, files=[again])
            attacks.append((tmp_path / again).read_text(encoding="utf-8"))
    assert broken == ["glow"] and len(set(attacks)) == len(attacks) and code == 0
    done = subprocess.run([sys.executable, *PLAN.how_to_run.removeprefix("uv run ").split()[1:]], cwd=tmp_path, capture_output=True,
                          text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0 and "Lisbon" in done.stdout and "Leeds" in done.stdout
    lint = subprocess.run([sys.executable, "-m", "ruff", "check", "--isolated", "--select", "E,F,I,B,UP",
                           "--line-length", "100", "."], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert lint.returncode == 0, lint.stdout


async def test_one_rival_only_grumbles(tmp_path):
    result = await mock_work(tmp_path, "attack", "switch", files=[attack_file("switch")])
    assert "no test" in result.summary.lower() and "\n- " in result.summary


async def test_triage_repairs_the_code_and_says_so(tmp_path):
    await mock_work(tmp_path, "contracts", FOUNDATION)
    await mock_work(tmp_path, "build", "glow")
    await mock_work(tmp_path, "attack", "glow", files=[attack_file("glow")])
    assert suite(tmp_path)[0] == 1
    result = await mock_work(tmp_path, "triage", "glow", 3, who=GEMINI, extra=attack_file("glow"))
    assert suite(tmp_path)[0] == 0 and "code" in result.summary


async def test_a_duel_has_one_wrong_one_slow_and_one_fast(tmp_path):
    codes, passed, seconds = set(), {}, {}
    suites = {who: f"tests/test_gauntlet_duel_{who.value}.py" for who in (CLAUDE, GEMINI, GPT)}
    for who in suites:
        cwd = tmp_path / who.value
        cwd.mkdir()
        await mock_work(cwd, "contracts", FOUNDATION)
        await mock_work(cwd, "build", "overlap", who=who)
        codes.add((cwd / "porch_light" / "overlap.py").read_text(encoding="utf-8"))
        for rival, path in suites.items():
            await mock_work(cwd, "duel_attack", "overlap", who=rival, files=[path])
        code, output = suite(cwd)
        assert code in (0, 1) and failed(output) <= set(suites.values()), output  # its own tests miss it
        for rival, path in suites.items():
            passed[rival, who] = path not in failed(output)
        clock = "import sys,time; sys.path.insert(0,'.'); from porch_light.overlap import overlap; " \
                "from porch_light.shared import Person as P; t=time.perf_counter(); " \
                "[overlap(P('a',0,((0,1440),)),P('b',o,((720,780),))) for o in range(0,600,15)]; " \
                "print(time.perf_counter()-t)"
        seconds[who] = float(subprocess.run([sys.executable, "-c", clock], cwd=cwd, capture_output=True, text=True,
                                            timeout=30, check=True).stdout)
    assert len(codes) == 3
    assert [who for who in suites if not all(passed[r, who] for r in suites)] == [CLAUDE]
    assert any(passed[r, CLAUDE] for r in suites)  # wrong in a corner, not everywhere
    assert seconds[GEMINI] > 10 * seconds[GPT]


async def test_a_family_that_duels_itself_still_brings_three_ideas(tmp_path):
    codes = set()
    for who in (CLAUDE, AgentId.CLAUDE_2, AgentId.CLAUDE_3):
        await mock_work(tmp_path / who.value, "build", "overlap", who=who)
        codes.add((tmp_path / who.value / "porch_light" / "overlap.py").read_text(encoding="utf-8"))
    assert len(codes) == 3


async def test_feat_adds_one_module_to_any_python_repository(tmp_path):
    (tmp_path / "app.py").write_text("x = 1\n")
    for kind, node in (("contracts", FOUNDATION), ("build", "quiet-hours"), ("integrate", ASSEMBLY)):
        result = await mock_work(tmp_path, kind, node, plan=FEAT)
        assert sorted(result.files_touched) == sorted(globs_of(FEAT, node))
        if kind != "contracts":
            await mock_work(tmp_path, "attack", node, files=[attack_file(node)], plan=FEAT)
    code, output = suite(tmp_path)
    assert code == 0 and "13 passed" in output, output
    assert (tmp_path / "app.py").read_text() == "x = 1\n"


async def test_mock_writes_only_what_the_prompt_allows(tmp_path):
    for node in ("switch", "stranger"):
        cwd = tmp_path / node
        result = await mock_work(cwd, "build", node, files=["porch_light/switch.py", "../out.py", "/x/y.py"])
        assert result.files_touched == ["porch_light/switch.py"] and tree_of(cwd) == {"porch_light/switch.py"}
    assert {p.name for p in tmp_path.iterdir()} == {"switch", "stranger"}


async def test_mock_copes_with_parts_it_has_never_seen(tmp_path):
    result = await mock_work(tmp_path, "build", "rate-limit", files=["src/limit/**", "tests/test_limit.py"])
    assert result.files_touched == ["src/limit/rate_limit.py", "tests/test_limit.py"]
    await mock_work(tmp_path, "attack", "rate-limit", files=["tests/test_gauntlet_rate_limit_1.py"])
    code, output = suite(tmp_path)
    assert code == 0 and "2 passed" in output


async def test_mock_edits_are_spread_over_the_turn_and_wait_at_the_gate(tmp_path):
    mock = MockProvider(CLAUDE, speed=1, gate=asyncio.Event())
    slept, log = [], []

    async def sleep(seconds):
        slept.append(seconds)

    mock._sleep = sleep
    task = asyncio.create_task(mock_work(tmp_path, "build", "switch", log=log, mock=mock))
    await asyncio.sleep(0.05)
    assert not log and not tree_of(tmp_path)
    mock.gate.set()
    await task
    assert 8 < sum(slept) < 12 and len(slept) == len(log)
    edits = [i for i, e in enumerate(log) if e.payload.get("kind") == "edit"]
    assert len(edits) >= 4 and edits[-1] - edits[0] > len(log) / 3
    states = [e.visual_state.value for e in log if e.event_type == "agent_state"]
    assert states[0] == "THINKING" and states[-1] == "DONE" and "DRAFTING" in states
    assert any(e.event_type == "agent_stream_chunk" for e in log)


async def test_a_whole_mock_build_takes_a_minute_and_a_half_or_so(tmp_path):
    """The longest chain of turns; our own test runs come on top."""
    slept = []

    async def sleep(seconds):
        slept.append(seconds)

    mock = MockProvider(CLAUDE, speed=1)
    mock._sleep = sleep

    async def ignore(_event): ...

    await mock.invoke_structured(prompt="p", response_model=PlanDraft, web_research=False, effort="high",
                                 timeout_seconds=60, on_event=ignore)
    for kind, node, attempt in [
        ("contracts", FOUNDATION, 1), ("build", "glow", 1), ("attack", "glow", 1), ("fix", "glow", 2),
        ("attack", "glow", 2), ("build", "connect", 1), ("attack", "connect", 1), ("integrate", ASSEMBLY, 1),
        ("attack", ASSEMBLY, 1),
    ]:
        files = [attack_file(node, attempt)] if kind == "attack" else None
        await mock_work(tmp_path, kind, node, attempt, files=files, mock=mock)
    assert 60 <= sum(slept) <= 90


async def test_porch_light_keeps_to_plain_words():
    """New users read this first, and nobody's name or home may be in it."""
    texts = [t for files in mock_project.every_file() for t in files.values()]
    assert len(texts) > 15
    for text in texts:
        assert text.endswith("\n") and not text.endswith("\n\n") and "\t" not in text
        assert not re.search(r"[A-Z]:\\|/home/|/Users/|\bTODO\b|—", text)


# ---- doctor --write-check ----


class Hands(MockProvider):
    """A seat that answers a turn with write access in its own way."""

    def __init__(self, do, **result):
        super().__init__(CLAUDE, speed=0)
        self.do, self.result, self.seen = do, result, {}

    async def invoke_workspace(self, *, cwd, **kw):
        self.seen = {"cwd": Path(cwd), **kw}
        self.do(Path(cwd))
        return WorkspaceTurnResult(agent=self.agent_id, **({"ok": True} | self.result))


async def test_write_check_passes_with_the_mock_and_cleans_up(tmp_path):
    reports = await run_write_check(build_providers(mock=True, speed=0))
    assert [(r.agent, r.ok, r.error) for r in reports] == [(a, True, None) for a in (CLAUDE, GEMINI, GPT)]
    # conftest keeps the database, and with it everything of ours, away from the real home folder
    assert (tmp_path / "home" / "tmp").is_dir() and not list((tmp_path / "home" / "tmp").iterdir())


async def test_write_check_works_in_a_real_repository_outside_temp(tmp_path):
    def look(cwd):
        assert (cwd / ".git").exists() and cwd.is_relative_to(tmp_path / "home" / "tmp")

    hands = Hands(look)
    [report] = await run_write_check({CLAUDE: hands})
    assert "changed nothing" in report.error  # and not a failed look
    assert "commands" not in hands.seen and "git" not in hands.seen["prompt"].lower()


@pytest.mark.parametrize("do,result,words", [
    (lambda cwd: None, {}, "changed nothing"),  # it says it worked; git says otherwise
    (lambda cwd: (cwd / "hello.txt").write_text("hello\n"), {}, "colour.txt"),
    (lambda cwd: (cwd / "colour.txt").write_text("blue\n"), {}, "hello.txt"),
    (lambda cwd: None, {"ok": False, "auth_error": True, "error_message": "claude: Not logged in"}, "Not logged in"),
])
async def test_write_check_believes_only_git(do, result, words):
    [report] = await run_write_check({CLAUDE: Hands(do, **result)})
    assert not report.ok and words in report.error and report.latency_ms > 0


async def test_write_check_survives_a_crash():
    def crash(cwd):
        raise RuntimeError("oops")

    broken, fine = await run_write_check({CLAUDE: Hands(crash), GPT: MockProvider(GPT, speed=0)})
    assert not broken.ok and "oops" in broken.error and fine.ok
