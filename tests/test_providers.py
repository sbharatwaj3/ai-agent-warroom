import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from crucible.providers import base

# ruff: noqa: ASYNC109, ASYNC110, ASYNC240  (test helpers poll and touch files)

FIXTURES = Path(__file__).parent / "fixtures"


def lines(name):
    return (FIXTURES / name).read_text(encoding="utf-8").splitlines()


async def noop(_line):
    pass


async def run_py(code, tmp_path, *, stdin="", timeout=20, on_line=noop, args=()):
    return await base.run_streaming(
        [sys.executable, "-c", code, *map(str, args)],
        stdin=stdin, env=base.child_env(), cwd=tmp_path, timeout=timeout, on_line=on_line,
    )


# ---- process layer ----


def test_child_env_scrubs_keys_and_forces_utf8(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("CLAUDECODE", "1")
    env = base.child_env()
    assert "ANTHROPIC_API_KEY" not in env and "CLAUDECODE" not in env
    assert env["PYTHONUTF8"] == "1"


async def test_large_unicode_prompt_round_trips(tmp_path):
    prompt = "αβγ 🔥 \"quoted\"\n" * 14000
    assert len(prompt.encode()) > 200_000
    got = []

    async def keep(line):
        got.append(line)

    # the child echoes line by line while we are still writing, so a sequential writer would deadlock
    code = "import sys\nfor l in sys.stdin: sys.stdout.write(l); sys.stderr.write(l)"
    res = await run_py(code, tmp_path, stdin=prompt, on_line=keep)
    assert res.returncode == 0
    assert "\n".join(got) + "\n" == prompt
    assert 0 < len(res.stderr_tail) <= 4000


async def test_output_line_over_64kb(tmp_path):
    got = []

    async def keep(line):
        got.append(line)

    await run_py("print('x' * 300000); print('end', end='')", tmp_path, on_line=keep)
    assert [len(got[0]), got[1]] == [300000, "end"]


async def test_child_that_ignores_stdin(tmp_path):
    res = await run_py("raise SystemExit(3)", tmp_path, stdin="y" * 500_000)
    assert res.returncode == 3


def alive(pid):
    if os.name == "nt":
        import ctypes

        k = ctypes.windll.kernel32
        handle = k.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(handle, ctypes.byref(code))
        k.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = Path(f"/proc/{pid}/stat")
    return not (stat.exists() and stat.read_text().rsplit(")", 1)[1].split()[0] == "Z")


async def wait_until(cond, timeout=10):
    async with asyncio.timeout(timeout):
        while not cond():
            await asyncio.sleep(0.02)


SPAWNER = """
import os, subprocess, sys, time
g = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(os.getpid(), g.pid, flush=True)
time.sleep(60)
"""


@pytest.mark.parametrize("how", ["cancel", "timeout"])
async def test_cancel_and_timeout_kill_the_whole_tree(tmp_path, how):
    pids = []

    async def keep(line):
        pids.extend(int(p) for p in line.split())

    task = asyncio.create_task(run_py(SPAWNER, tmp_path, on_line=keep, timeout=3 if how == "timeout" else 30))
    await wait_until(lambda: len(pids) == 2)
    if how == "cancel":
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        with pytest.raises(TimeoutError):
            await task
    await wait_until(lambda: not any(map(alive, pids)), timeout=5)


def test_unwrap_shim_to_exe(tmp_path):
    exe = tmp_path / "node_modules" / "@a" / "cc" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    shim = tmp_path / "claude.cmd"
    shim.write_text('@ECHO off\nSETLOCAL\n"%dp0%\\node_modules\\@a\\cc\\bin\\claude.exe"   %*\n')
    assert base.unwrap_shim(shim) == [str(exe)]


def test_unwrap_shim_to_node_script(tmp_path):
    js = tmp_path / "node_modules" / "@a" / "cc" / "cli.js"
    js.parent.mkdir(parents=True)
    js.write_text("")
    node = tmp_path / "node.exe"
    node.write_text("")
    shim = tmp_path / "claude.cmd"
    shim.write_text(
        'IF EXIST "%dp0%\\node.exe" (\n  SET "_prog=%dp0%\\node.exe"\n) ELSE (\n  SET "_prog=node"\n)\n'
        'endLocal & "%_prog%"  "%dp0%\\node_modules\\@a\\cc\\cli.js" %*\n'
    )
    assert base.unwrap_shim(shim) == [str(node), str(js)]


def test_unwrap_shim_leaves_real_binaries_and_rejects_unknown_shims(tmp_path):
    exe = tmp_path / "agy.exe"
    assert base.unwrap_shim(exe) == [str(exe)]
    shim = tmp_path / "odd.cmd"
    shim.write_text("echo hello\n")
    assert base.unwrap_shim(shim) is None


def test_chunker_coalesces_deltas():
    now = [0.0]
    c = base.Chunker(clock=lambda: now[0])
    out = [x for _ in range(100) if (x := c.add("word "))]
    assert out and all(80 <= len(x) <= 200 for x in out)
    assert c.add("tail") is None
    now[0] = 5.0
    assert c.add(" late").endswith("tail late")
    assert c.flush() is None


@pytest.mark.parametrize(
    "raw",
    ['{"a": 1}', 'Here you go:\n```json\n{"a": 1}\n```\nDone.', 'note {not json} then {"a": 1} bye'],
)
def test_parse_answer_recovers_wrapped_json(raw):
    from pydantic import BaseModel

    class M(BaseModel):
        a: int

    assert base.parse_answer(raw, M).a == 1


# ---- CLI providers, driven through a fake CLI that replays fixtures ----

from pydantic import BaseModel  # noqa: E402

from crucible.contracts import AgentId, AgentVisualState, ProviderError  # noqa: E402
from crucible.providers import (  # noqa: E402
    ClaudeProvider,
    GeminiProvider,
    GptProvider,
    build_providers,
    run_doctor,
)


class Repo(BaseModel):
    tool_name: str
    repo_url: str
    one_line: str


GOOD = {"tool_name": "t", "repo_url": "u", "one_line": "o"}

FAKE_CLI = r"""
import json, os, sys
log, spec, *argv = sys.argv[1:]
seen = sum(1 for _ in open(log, encoding="utf-8")) if os.path.exists(log) else 0
turns = json.load(open(spec, encoding="utf-8"))
turn = turns[min(seen, len(turns) - 1)]
def after(flag):
    if flag in argv:
        path = argv[argv.index(flag) + 1]
        if os.path.isfile(path):
            return open(path, encoding="utf-8").read()
record = {"argv": argv, "stdin": sys.stdin.buffer.read().decode("utf-8"), "cwd": os.getcwd(),
          "cwd_files": os.listdir("."), "env": {k: os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "CLAUDECODE", "PYTHONUTF8")},
          "schema": after("--json-schema") or after("--output-schema"), "settings": after("--settings")}
open(log, "a", encoding="utf-8").write(json.dumps(record) + "\n")
sys.stdout.reconfigure(encoding="utf-8")
for line in turn["stdout"]:
    print(line)
if "-o" in argv and turn.get("out") is not None:
    open(argv[argv.index("-o") + 1], "w", encoding="utf-8").write(turn["out"])
sys.stderr.write(turn.get("stderr", ""))
sys.exit(turn.get("rc", 0))
"""


class Fake:
    def __init__(self, provider, tmp_path, *turns):
        self.log = tmp_path / "calls.ndjson"
        script, spec = tmp_path / "fake_cli.py", tmp_path / "spec.json"
        script.write_text(FAKE_CLI, encoding="utf-8")
        spec.write_text(json.dumps(turns), encoding="utf-8")
        provider.locate = lambda: [sys.executable, str(script), str(self.log), str(spec)]
        self.provider, self.events = provider, []

    async def on_event(self, event):
        self.events.append(event)

    async def invoke(self, prompt="find one", model=Repo, **kw):
        args = dict(web_research=True, effort="high", timeout_seconds=30) | kw
        return await self.provider.invoke_structured(
            prompt=prompt, response_model=model, on_event=self.on_event, **args
        )

    @property
    def calls(self):
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def of(self, kind):
        return [e for e in self.events if e.event_type == kind]


def codex_answer(name):
    items = [json.loads(line) for line in lines(name)]
    return [i["item"]["text"] for i in items if i.get("item", {}).get("type") == "agent_message"][-1]


def replay(name, **kw):
    out = codex_answer(name) if name.startswith("codex") else None
    return {"stdout": lines(name), "out": out} | kw


def answering(provider_cls, obj, **kw):
    """A minimal successful turn for each CLI whose final answer is `obj` (dict or raw text)."""
    text = obj if isinstance(obj, str) else json.dumps(obj)
    if provider_cls is ClaudeProvider:
        final = {"type": "result", "subtype": "success", "is_error": False, "result": text}
        if not isinstance(obj, str):
            final["structured_output"] = obj
        return {"stdout": [json.dumps(final)]} | kw
    if provider_cls is GeminiProvider:
        result = {"status": "SUCCESS", "response": text}
        return {"stdout": [json.dumps({"event": "result", "result": result})]} | kw
    return {"stdout": [json.dumps({"type": "turn.completed"})], "out": text} | kw


ALL = [ClaudeProvider, GeminiProvider, GptProvider]
KANBAN = "open source terminal kanban tool github"
TUI_URL = "https://github.com/Zaloog/kanban-tui"
CODEX_QUERY = next(
    json.loads(line)["item"]["query"]
    for line in lines("codex_search_success.ndjson")
    if '"item.completed"' in line and '"web_search"' in line
)


@pytest.mark.parametrize(
    "cls,fixture,searches,tool",
    [
        (ClaudeProvider, "claude_search_success.ndjson", [("search", KANBAN)], "kanban-tui"),
        (ClaudeProvider, "claude_fetch_success.ndjson", [("fetch", TUI_URL)], "kanban-tui"),
        (GeminiProvider, "agy_search_success.ndjson",
         [("search", KANBAN), ("search", '"smallhadroncollider/taskell"')], "Taskell"),
        (GeminiProvider, "agy_write_denied.ndjson", [], "no"),
        (GptProvider, "codex_search_success.ndjson", [("search", CODEX_QUERY)], "Taskell"),
        (GptProvider, "codex_open_page.ndjson", [("fetch", TUI_URL), ("fetch", TUI_URL)], "kanban-tui"),
    ],
)
async def test_fixture_stream_becomes_events(tmp_path, cls, fixture, searches, tool):
    fake = Fake(cls(), tmp_path, replay(fixture))
    answer = await fake.invoke()
    assert answer.tool_name == tool
    assert [(e.payload["kind"], e.url_or_query) for e in fake.of("web_search")] == searches
    states = [e.visual_state for e in fake.of("agent_state")]
    assert states[0] is AgentVisualState.THINKING and states[-1] is AgentVisualState.DONE
    assert AgentVisualState.DRAFTING in states
    assert (AgentVisualState.SEARCHING_WEB in states) == bool(searches)
    assert {(e.agent, e.timestamp_ms) for e in fake.events} == {(fake.provider.agent_id, 0)}
    assert not any('{"' in e.detail for e in fake.of("agent_stream_chunk"))


async def test_claude_text_reaches_the_screen(tmp_path):
    fake = Fake(ClaudeProvider(), tmp_path, replay("claude_search_success.ndjson"))
    await fake.invoke()
    chunks = [e.detail for e in fake.of("agent_stream_chunk")]
    assert any("search for an open source terminal kanban" in c for c in chunks)


async def test_drafting_shows_readable_text_from_the_json(tmp_path):
    def delta(part):
        return json.dumps({"type": "stream_event", "event": {
            "type": "content_block_delta", "delta": {"type": "input_json_delta", "partial_json": part}}})

    start = json.dumps({"type": "stream_event", "event": {
        "type": "content_block_start", "content_block": {"type": "tool_use", "name": "StructuredOutput"}}})
    answer = {"tool_name": "t", "repo_url": "u", "one_line": "a \"board\" that lives in your shell " * 2}
    text = json.dumps(answer)
    turn = answering(ClaudeProvider, answer)
    turn["stdout"] = [start, *(delta(text[i:i + 7]) for i in range(0, len(text), 7)), *turn["stdout"]]
    fake = Fake(ClaudeProvider(), tmp_path, turn)
    await fake.invoke()
    assert [e.detail for e in fake.of("agent_stream_chunk")] == [answer["one_line"].strip()]


async def test_claude_not_logged_in_is_an_error_despite_success_subtype(tmp_path):
    fake = Fake(ClaudeProvider(), tmp_path, replay("claude_not_logged_in.ndjson", rc=1))
    with pytest.raises(ProviderError, match="Not logged in") as e:
        await fake.invoke()
    assert "claude auth login" in str(e.value)
    assert len(fake.calls) == 1
    assert fake.events[-1].visual_state is AgentVisualState.ERROR


async def test_agy_error_raises(tmp_path):
    fake = Fake(GeminiProvider(), tmp_path, replay("agy_error.ndjson", rc=1))
    with pytest.raises(ProviderError, match="empty prompt"):
        await fake.invoke()
    assert len(fake.calls) == 1


@pytest.mark.parametrize(
    "turn,message",
    [
        ({"stdout": [json.dumps({"type": "turn.failed", "error": {"message": "quota exhausted"}})], "rc": 1},
         "quota exhausted"),
        ({"stdout": [], "rc": 2, "stderr": "boom: unexpected argument"}, "unexpected argument"),
        ({"stdout": [], "rc": 0}, "no answer"),
    ],
)
async def test_codex_failures(tmp_path, turn, message):
    fake = Fake(GptProvider(), tmp_path, turn)
    with pytest.raises(ProviderError, match=message):
        await fake.invoke()


@pytest.mark.parametrize("cls", ALL)
async def test_bad_answer_gets_one_retry_that_quotes_the_error(tmp_path, cls):
    fake = Fake(cls(), tmp_path, answering(cls, {"tool_name": "t"}), answering(cls, f"```json\n{json.dumps(GOOD)}\n```"))
    assert (await fake.invoke(prompt="the prompt")).repo_url == "u"
    first, second = (c["stdin"] for c in fake.calls)
    assert "repo_url" in second and "the prompt" in second and "repo_url" not in first


async def test_second_bad_answer_raises(tmp_path):
    fake = Fake(ClaudeProvider(), tmp_path, answering(ClaudeProvider, "no json here"))
    with pytest.raises(ProviderError, match="JSON"):
        await fake.invoke()
    assert len(fake.calls) == 2


async def test_timeout_is_a_provider_error(tmp_path):
    fake = Fake(ClaudeProvider(), tmp_path, answering(ClaudeProvider, GOOD))
    fake.provider.locate = lambda: [sys.executable, "-c", "import time; time.sleep(60)"]
    with pytest.raises(ProviderError, match="timed out after 1s"):
        await fake.invoke(timeout_seconds=1)


CLAUDE_HEAD = ["-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages"]
CLAUDE_TAIL = ["--permission-mode", "dontAsk", "--safe-mode", "--strict-mcp-config", "--no-session-persistence",
               "--model", "opus", "--effort", "high", "--json-schema"]


def check_common(call, prompt):
    assert "--bare" not in call["argv"]
    assert not any(prompt in a for a in call["argv"])
    assert call["env"] == {"ANTHROPIC_API_KEY": None, "CLAUDECODE": None, "PYTHONUTF8": "1"}
    assert call["cwd_files"] == [] and not Path(call["cwd"]).exists()


@pytest.fixture
def dirty_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    monkeypatch.setenv("CLAUDECODE", "1")
    for name in ("CLAUDE", "GEMINI", "GPT"):
        monkeypatch.delenv(f"CRUCIBLE_{name}_MODEL", raising=False)


@pytest.mark.parametrize("web", [True, False])
async def test_claude_command(tmp_path, dirty_env, web):
    fake = Fake(ClaudeProvider(), tmp_path, answering(ClaudeProvider, GOOD))
    await fake.invoke(prompt="PROMPT-TEXT", web_research=web)
    (call,) = fake.calls
    tools = ["--tools", "WebSearch,WebFetch", "--allowedTools", "WebSearch,WebFetch"] if web else ["--tools", ""]
    assert call["argv"][:-1] == CLAUDE_HEAD + tools + CLAUDE_TAIL
    assert json.loads(call["argv"][-1])["required"] == ["tool_name", "repo_url", "one_line"]
    assert call["stdin"] == "PROMPT-TEXT"
    check_common(call, "PROMPT-TEXT")


@pytest.mark.parametrize("web", [True, False])
async def test_gemini_command(tmp_path, dirty_env, monkeypatch, web):
    monkeypatch.setenv("CRUCIBLE_GEMINI_MODEL", "gem-x")
    fake = Fake(GeminiProvider(), tmp_path, answering(GeminiProvider, GOOD))
    await fake.invoke(prompt="PROMPT-TEXT", web_research=web, effort="max")
    (call,) = fake.calls
    argv = call["argv"]
    schema, settings = argv[5], argv[9]
    assert argv == [
        "--input-format", "stream-json", "--output-format", "stream-json", "--json-schema", schema,
        "--sandbox", "--disable-slash-commands", "--settings", settings, "--model", "gem-x", "--effort", "max",
    ]
    assert not Path(schema).exists() and not Path(settings).exists()
    assert json.loads(call["schema"])["additionalProperties"] is False
    rules = json.loads(call["settings"])["permissions"]
    for blocked in ("write_file(*)", "command(*)", "mcp(*)", "execute_url(*)", "download_url(*)"):
        assert blocked in rules["deny"]
    assert rules["allow"] == (["read_url(*)"] if web else [])
    assert ("read_url(*)" in rules["deny"]) == (not web)
    (message,) = call["stdin"].splitlines()
    content = json.loads(message)["message"]["content"]
    assert json.loads(message)["event"] == "user" and content.startswith("PROMPT-TEXT")
    assert ("Do not search the web" in content) == (not web)
    check_common(call, "PROMPT-TEXT")


@pytest.mark.parametrize("web,effort,sent", [(True, "max", "xhigh"), (False, "standard", "medium")])
async def test_gpt_command(tmp_path, dirty_env, web, effort, sent):
    fake = Fake(GptProvider(), tmp_path, answering(GptProvider, GOOD))
    await fake.invoke(prompt="PROMPT-TEXT", web_research=web, effort=effort)
    (call,) = fake.calls
    argv = call["argv"]
    schema, out = argv[-3], argv[-1]
    assert argv == [
        "exec", "-", "--json", "--skip-git-repo-check", "--sandbox", "read-only", "--ephemeral",
        "--ignore-user-config", "--disable", "apps", "--disable", "plugins", "--disable", "shell_tool",
        "-c", f'web_search="{"live" if web else "disabled"}"', "-c", f'model_reasoning_effort="{sent}"',
        "--output-schema", schema, "-o", out,
    ]
    assert not Path(schema).exists() and not Path(out).exists()
    assert call["stdin"] == "PROMPT-TEXT"
    check_common(call, "PROMPT-TEXT")


@pytest.mark.parametrize(
    "cls,words",
    [
        (ClaudeProvider, ("npm install -g @anthropic-ai/claude-code", "claude auth login")),
        (GeminiProvider, ("antigravity.google", "agy login")),
        (GptProvider, ("npm install -g @openai/codex", "codex login")),
    ],
)
async def test_missing_binary_names_the_fix(monkeypatch, cls, words):
    monkeypatch.setattr(base.shutil, "which", lambda _name: None)
    events = []

    async def on_event(e):
        events.append(e)

    with pytest.raises(ProviderError) as e:
        await cls().invoke_structured(prompt="p", response_model=Repo, web_research=False,
                                      effort="high", timeout_seconds=5, on_event=on_event)
    assert all(w in str(e.value) for w in words)
    health = await cls().health_check()
    assert not health.ok and health.binary_found is None
    assert all(w in health.fix for w in words)


async def test_doctor_reports_success_and_failure(tmp_path):
    good, bad = tmp_path / "good", tmp_path / "bad"
    good.mkdir()
    bad.mkdir()
    claude = Fake(ClaudeProvider(), bad, replay("claude_not_logged_in.ndjson", rc=1)).provider
    gpt = Fake(GptProvider(), good, answering(GptProvider, {"reply": "ready"})).provider
    first, second = await run_doctor({AgentId.CLAUDE: claude, AgentId.GPT: gpt})
    assert (first.agent, first.ok, first.fix) == (AgentId.CLAUDE, False, "claude auth login")
    assert "Not logged in" in first.error and first.binary_found
    assert (second.agent, second.ok, second.error, second.fix) == (AgentId.GPT, True, None, None)
    assert second.binary_found and second.latency_ms > 0 and "ready" in second.raw_preview


async def test_doctor_runs_in_parallel():
    barrier = asyncio.Barrier(3)

    class Stub:
        async def health_check(self):
            await barrier.wait()  # never returns unless all three are in flight
            return "ok"

    async with asyncio.timeout(5):
        assert await run_doctor({i: Stub() for i in AgentId}) == ["ok"] * 3


def test_build_providers():
    real = build_providers()
    assert [type(p) for p in real.values()] == ALL
    assert [p.agent_id for p in real.values()] == list(real) == list(AgentId)


# ---- mock provider ----

import random  # noqa: E402
import re  # noqa: E402

from crucible.contracts import (  # noqa: E402
    GREEK_SLOTS,
    ChampionSynthesisResponse,
    CrossExamResponse,
    DivergeResponse,
    FinalsVoteResponse,
    MutateKillResponse,
    RedTeamResponse,
    attack_marker,
    concept_marker,
    doomed_marker,
)
from crucible.providers import MockProvider  # noqa: E402


def section(slot, c):
    return f"{concept_marker(slot)}\ncodename: {c.codename}\n{c.one_liner}\n\n"


async def turn(mocks, agent, model, prompt, log=None, web=True):
    async def on_event(e):
        if log is not None:
            log.append(e)

    return await mocks[agent].invoke_structured(
        prompt=prompt, response_model=model, web_research=web, effort="high", timeout_seconds=1,
        on_event=on_event,
    )


async def tournament(mocks, *, doom=None, finalists=3, log=None):
    """A stand-in engine: just enough to make the prompts the mock has to read."""
    out = {}
    drafts = {a: (await turn(mocks, a, DivergeResponse, "topic\nUSER DIRECTIVE #1: keep it offline", log))
              for a in AgentId}
    slots = list(GREEK_SLOTS)
    random.Random(1).shuffle(slots)
    concepts = {}
    for agent, resp in drafts.items():
        for c in resp.concepts:
            concepts[slots.pop()] = (agent, c)
    attacks = {}
    for agent in AgentId:
        rival = [s for s, (a, _) in concepts.items() if a != agent]
        resp = await turn(mocks, agent, RedTeamResponse, "".join(section(s, concepts[s][1]) for s in rival), log)
        assert sorted(a.target_slot for a in resp.attacks) == sorted(rival)
        for a in resp.attacks:
            attacks[f"A{len(attacks) + 1}"] = (agent, a)

    def attack_text(ids):
        return "".join(f"{attack_marker(i, attacks[i][1].target_slot)}\n{attacks[i][1].killing_argument}\n\n"
                       for i in ids)

    verdicts = {}
    for agent in AgentId:
        own = [s for s, (a, _) in concepts.items() if a == agent]
        against = [i for i, (_, a) in attacks.items() if a.target_slot in own]
        prompt = "".join(section(s, concepts[s][1]) for s in own) + attack_text(against)
        if doom == agent:
            default = await turn(mocks, agent, MutateKillResponse, prompt)
            prompt += doomed_marker(default.survivor_slot) + "\n"
        v = verdicts[agent] = await turn(mocks, agent, MutateKillResponse, prompt, log)
        assert {v.killed_slot, v.survivor_slot} == set(own)
        if doom == agent:
            assert v.killed_slot == default.survivor_slot
        mine = [i for i in against if attacks[i][1].target_slot == v.survivor_slot]
        assert [m.attack_id for m in v.mutations] == mine and v.most_useful_attack_id in mine
        assert v.survivor.codename == concepts[v.survivor_slot][1].codename
        assert v.survivor != concepts[v.survivor_slot][1]
    alive = {f"FINALIST-{n}": verdicts[a].survivor for n, a in enumerate(list(AgentId)[:finalists], 1)}
    exam_prompt = "".join(section(s, concepts[s][1]) for s in concepts) + attack_text(attacks)
    exam = await turn(mocks, AgentId.GPT, CrossExamResponse, exam_prompt, log)
    assert [r.attack_id for r in exam.rulings] == list(attacks)
    assert {r.ruling for r in exam.rulings} == {"SUSTAINED", "OVERRULED"}
    finals_prompt = "".join(section(label, c) for label, c in alive.items())
    for agent in AgentId:
        ballot = await turn(mocks, agent, FinalsVoteResponse, finals_prompt, log)
        picks = [ballot.first_place_slot, ballot.second_place_slot, ballot.third_place_slot]
        assert sorted(filter(None, picks)) == sorted(alive)
        assert (ballot.third_place_slot == "") == (finalists == 2)
        assert [s.slot for s in ballot.scores] == list(alive)
        out[agent] = ballot
    winner = alive[out[AgentId.CLAUDE].first_place_slot]
    synth = await turn(mocks, AgentId.CLAUDE, ChampionSynthesisResponse,
                       section("α", winner) + "USER DIRECTIVE #1: keep it offline", log)
    return dict(drafts=drafts, attacks=attacks, verdicts=verdicts, ballots=out, winner=winner, synth=synth,
                concepts=concepts, exam=exam)


@pytest.mark.parametrize("doom,finalists", [(None, 3), (AgentId.GEMINI, 3), (None, 2),
                                            (AgentId.CLAUDE, 3), (AgentId.GPT, 3)])
async def test_mock_plays_a_whole_tournament(doom, finalists):
    r = await tournament(build_providers(mock=True, speed=0), doom=doom, finalists=finalists)
    names = [c.codename for d in r["drafts"].values() for c in d.concepts]
    assert len(set(names)) == 6
    assert len(r["attacks"]) == 12 and len({a.killing_argument for _, a in r["attacks"].values()}) == 12
    assert r["synth"].codename == r["winner"].codename
    assert r["synth"].directives_honored and "keep it offline" in r["synth"].directives_honored[0]
    assert all(d.directive_compliance for d in r["drafts"].values())
    assert len(r["synth"].architecture_markdown) > 2500 and len(r["synth"].build_prompt_markdown) > 3000


async def test_mock_concepts_are_specific_and_cited():
    mocks = build_providers(mock=True, speed=0)
    for agent in AgentId:
        for c in (await turn(mocks, agent, DivergeResponse, "t")).concepts:
            assert len(c.cited_existing_tools) >= 2
            assert all(re.fullmatch(r".+ - https://\S+", t) for t in c.cited_existing_tools)
            assert min(map(len, [c.hard_technical_spine, c.demo_moment, c.why_existing_tools_fail])) > 150


async def test_mock_stream_is_believable():
    log = []
    r = await tournament(build_providers(mock=True, speed=0), log=log)
    searches = [e for e in log if e.event_type == "web_search"]
    assert len({e.url_or_query for e in searches}) >= 12
    assert {e.payload["kind"] for e in searches} == {"search", "fetch"}
    chunks = [e.detail for e in log if e.event_type == "agent_stream_chunk"]
    assert min(map(len, chunks)) < 60 and max(map(len, chunks)) > 140 and max(map(len, chunks)) <= 220
    states = {e.visual_state.value for e in log if e.event_type == "agent_state"}
    assert states >= {"THINKING", "SEARCHING_WEB", "DRAFTING", "ATTACKING", "DEFENDING", "VOTING", "DONE"}
    assert all(e.agent and e.timestamp_ms == 0 for e in log)
    # the engine drops chunks that name a concept in rounds 1 and 3, so the mock does not write any
    names = [c.codename for d in r["drafts"].values() for c in d.concepts]
    early = []
    await turn(build_providers(mock=True, speed=0), AgentId.GEMINI, DivergeResponse, "t", early)
    assert not any(n in e.detail for n in names for e in early)


async def test_mock_without_web_research_never_searches():
    log = []
    await turn(build_providers(mock=True, speed=0), AgentId.GPT, DivergeResponse, "t", log, web=False)
    assert log and not [e for e in log if e.event_type == "web_search"]


async def test_mock_copes_with_slots_it_has_never_seen():
    mocks = build_providers(mock=True, speed=0)
    stranger = "".join(f"{concept_marker(s)}\nsomething else {s}\n" for s in "αβγδ")
    red = await turn(mocks, AgentId.CLAUDE, RedTeamResponse, stranger)
    assert [a.target_slot for a in red.attacks] == list("αβγδ")
    kill = await turn(mocks, AgentId.GPT, MutateKillResponse,
                      stranger[: stranger.index(concept_marker("γ"))] + doomed_marker("α") + "\n")
    assert (kill.killed_slot, kill.survivor_slot) == ("α", "β")
    ballot = await turn(mocks, AgentId.GEMINI, FinalsVoteResponse,
                        "".join(f"{concept_marker(f'FINALIST-{n}')}\nx\n" for n in (1, 2)))
    assert (ballot.first_place_slot, ballot.third_place_slot) == ("FINALIST-1", "")


PROMPT = f"{concept_marker('α')}\nx\n{concept_marker('β')}\ny\n"


async def record(seed, speed=1.0):
    mock = MockProvider(AgentId.CLAUDE, speed=speed, seed=seed)
    slept, log = [], []

    async def sleep(seconds):
        slept.append(seconds)

    mock._sleep = sleep
    for model in (DivergeResponse, FinalsVoteResponse):
        await turn({AgentId.CLAUDE: mock}, AgentId.CLAUDE, model, PROMPT, log)
    return [e.model_dump() for e in log], slept


async def test_mock_is_deterministic_per_seed():
    assert await record(7) == await record(7)
    assert await record(7) != await record(8)


async def test_mock_speed_scales_pauses():
    assert sum((await record(7, speed=2))[1]) == pytest.approx(sum((await record(7))[1]) / 2)
    assert sum((await record(7, speed=0))[1]) == 0


@pytest.mark.parametrize("cross", [False, True])
async def test_mock_run_takes_a_minute_or_so_at_normal_speed(cross):
    mocks = build_providers(mock=True, speed=1)
    total = 0.0
    models = [DivergeResponse, RedTeamResponse, MutateKillResponse, FinalsVoteResponse,
              ChampionSynthesisResponse] + [CrossExamResponse] * cross
    for model in models:
        per_agent = []
        for agent in list(AgentId)[: 1 if model is ChampionSynthesisResponse else 3]:
            slept = []

            async def sleep(seconds, slept=slept):
                slept.append(seconds)

            mocks[agent]._sleep = sleep
            await turn(mocks, agent, model, PROMPT)
            per_agent.append(sum(slept))
        total += max(per_agent)
        assert len(set(per_agent)) == len(per_agent)  # staggered
    assert 60 <= total <= 90


async def test_mock_health():
    health = await run_doctor(build_providers(mock=True, speed=0))
    assert [h.ok for h in health] == [True] * 3 and all(h.binary_found == "mock" for h in health)
