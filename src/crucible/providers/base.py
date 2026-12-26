"""Shared plumbing for the three CLI providers: processes, streaming, answer parsing."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import shutil
import signal
import tempfile
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from crucible.contracts import (
    AgentId,
    AgentVisualState,
    ArenaEvent,
    EventCallback,
    ProviderError,
    ProviderHealth,
    WorkspaceTurnResult,
    strict_json_schema,
)

from .limits import read_refusal

T = TypeVar("T", bound=BaseModel)

STDERR_TAIL = 4000
PIPE_GRACE = 1.0  # seconds for the pipes to drain once the CLI has exited
MIN_RETRY_SECONDS = 20
_JSON_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
_AUTH_PROBLEM = re.compile(
    r"\b(?:log ?in|logged[ -]?in|auth|authenticat\w*|authori[sz]ation|unauthori[sz]ed|credentials?|401)\b", re.I
)


_SHELL = re.compile(r"""^"?[^"']*?(?:(?:powershell|pwsh)(?:\.exe)?"?(?:\s+-\w+)*?\s+-Command|(?:ba|z|da)?sh"?\s+-l?c)\s+""", re.I)
_ACTIVITY = {"edit": "changed", "run": "ran", "read": "read", "search": "looked for"}


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stderr_tail: str


class SpawnError(OSError):
    """The process could not be started."""


class StreamTimeout(TimeoutError):
    """Our own deadline passed; `stderr_tail` is what the CLI had said by then."""

    def __init__(self, stderr_tail: str):
        super().__init__("timed out")
        self.stderr_tail = stderr_tail


def child_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # would bill the API instead of the subscription login
    env.pop("CLAUDECODE", None)  # trips claude's nested-session check
    env["PYTHONUTF8"] = "1"
    return env


def unwrap_shim(path: Path) -> list[str] | None:
    """What an npm .cmd shim really runs. cmd.exe would mangle the quotes in an inline JSON schema."""
    if path.suffix.lower() not in (".cmd", ".bat"):
        return [str(path)]
    text = path.read_text(encoding="utf-8", errors="replace")
    for rel in reversed(re.findall(r'"%(?:~dp0|dp0%)\\?([^"%]+)"', text)):
        target = path.parent.joinpath(*rel.split("\\"))
        if target.name.lower() == "node.exe" or not target.is_file():
            continue
        if target.suffix.lower() == ".exe":
            return [str(target)]
        if target.suffix.lower() in (".js", ".cjs", ".mjs"):
            local = path.parent / "node.exe"
            node = str(local) if local.is_file() else shutil.which("node")
            return [node, str(target)] if node else None
    return None


def resolve_command(name: str) -> list[str] | None:
    found = shutil.which(name)
    return unwrap_shim(Path(found)) if found else None


def _assign_to_job(kernel32, job, process) -> bool:
    return bool(job and kernel32.AssignProcessToJobObject(job, process))


def _attach(proc: asyncio.subprocess.Process) -> Callable[[], None]:
    """Returns a function that kills `proc` and everything it spawned, even after `proc` has exited.

    On Windows `proc` arrives suspended, so nothing can escape before it is in the job.
    """

    def kill_one() -> None:
        with contextlib.suppress(OSError):
            proc.kill()

    if os.name != "nt":
        def kill_group() -> None:
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, signal.SIGKILL)  # it leads its own session

        return kill_group

    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [
            ("times", ctypes.c_int64 * 2),
            ("LimitFlags", wintypes.DWORD),
            ("sizes", ctypes.c_size_t * 2),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("classes", wintypes.DWORD * 2),
            ("IoCounters", ctypes.c_uint64 * 6),
            ("memory", ctypes.c_size_t * 4),
        ]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.OpenProcess.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]

    handle = k.OpenProcess(0x0901, False, proc.pid)  # TERMINATE | SET_QUOTA | SUSPEND_RESUME
    if not handle:
        kill_one()  # it cannot be resumed either
        raise SpawnError(f"could not open the new process (Windows error {ctypes.get_last_error()})")
    job = k.CreateJobObjectW(None, None)
    if job:
        limits = Limits(LimitFlags=0x2000)  # KILL_ON_JOB_CLOSE: also covers crucible itself dying
        k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
    assigned = _assign_to_job(k, job, handle)
    ntdll.NtResumeProcess(handle)
    k.CloseHandle(handle)
    if not assigned:
        if job:
            k.CloseHandle(job)
        return kill_one

    def kill_job() -> None:
        nonlocal job
        if job:
            k.TerminateJobObject(job, 1)
            k.CloseHandle(job)
            job = None

    return kill_job


async def _close(proc: asyncio.subprocess.Process) -> None:
    """Drop the pipes, even ones an escaped process still holds, and collect the exit status."""
    proc._transport.close()  # no public way to do this; also kills the child if it still runs
    with contextlib.suppress(TimeoutError):
        async with asyncio.timeout(2):
            await proc.wait()


async def _spawn(cmd: list[str], **options: Any) -> tuple[asyncio.subprocess.Process, Callable[[], None]]:
    creation = asyncio.ensure_future(asyncio.create_subprocess_exec(*cmd, **options))
    try:
        proc = await asyncio.shield(creation)
    except asyncio.CancelledError:
        # Let creation finish so there is something to kill. On Windows it is still suspended and must stay so:
        # resumed even for an instant, a launcher can spawn a child that gets away.
        with contextlib.suppress(OSError):
            proc = await creation
            if os.name != "nt":
                _attach(proc)()
            await _close(proc)
        raise
    except OSError as e:
        raise SpawnError(str(e)) from e
    try:
        return proc, _attach(proc)
    except BaseException:
        await _close(proc)
        raise


async def run_streaming(
    cmd: list[str],
    *,
    stdin: str,
    env: dict[str, str],
    cwd: Path,
    timeout: float,  # noqa: ASYNC109
    on_line: Callable[[str], Awaitable[None]],
) -> ProcessResult:
    """Run `cmd`, feed `stdin`, hand each stdout line to `on_line`. Kills the tree on any way out."""
    proc, kill_tree = await _spawn(
        cmd,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        cwd=cwd,
        start_new_session=os.name != "nt",
        creationflags=0x08000004 if os.name == "nt" else 0,  # CREATE_NO_WINDOW | CREATE_SUSPENDED
    )
    err = bytearray()

    async def feed() -> None:
        try:
            proc.stdin.write(stdin.encode("utf-8", errors="replace"))
            await proc.stdin.drain()
            proc.stdin.close()
        except OSError:
            pass  # the child quit early; its exit status says why

    async def read_out() -> None:
        # Not readline(): it gives up on lines over 64 KB.
        parts: list[bytes] = []
        while chunk := await proc.stdout.read(65536):
            first, *rest = chunk.split(b"\n")
            parts.append(first)
            for piece in rest:
                await on_line(b"".join(parts).decode("utf-8", errors="replace").rstrip("\r"))
                parts = [piece]
        if tail := b"".join(parts):
            await on_line(tail.decode("utf-8", errors="replace").rstrip("\r"))

    async def read_err() -> None:
        while chunk := await proc.stderr.read(65536):
            err.extend(chunk)
            del err[:-STDERR_TAIL]

    tasks = [asyncio.ensure_future(c) for c in (feed(), read_out(), read_err())]
    pipes = asyncio.gather(*tasks)

    async def drained() -> bool:
        return bool((await asyncio.wait([pipes], timeout=PIPE_GRACE))[0])

    try:
        async with asyncio.timeout(timeout) as deadline:
            # Watch returncode: proc.wait() also waits for the pipes, which a grandchild may hold open.
            while proc.returncode is None:
                if pipes.done():
                    pipes.result()  # surfaces an on_line error
                    await asyncio.sleep(0.02)
                else:
                    await asyncio.wait([pipes], timeout=0.05)
            if not await drained():
                kill_tree()
                if not await drained():  # the holder escaped the tree
                    for fd in (1, 2):
                        proc._transport.get_pipe_transport(fd).close()
            await pipes
    except TimeoutError:
        if not deadline.expired():
            raise  # on_line's own
        raise StreamTimeout(err.decode("utf-8", errors="replace")) from None
    finally:
        kill_tree()
        for task in tasks:
            task.cancel()
        await asyncio.gather(pipes, *tasks, return_exceptions=True)
        await _close(proc)
    return ProcessResult(proc.returncode, err.decode("utf-8", errors="replace"))


class Chunker:
    """Turns token deltas into readable pieces: whole words, ~80-200 characters or 1.5 s worth."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock, self._buf, self._since = clock, "", 0.0

    def add(self, delta: str) -> str | None:
        if not self._buf:
            self._since = self._clock()
        self._buf += delta
        n = len(self._buf)
        if n >= 200 or (n >= 80 and self._buf[-1].isspace()) or (delta and self._clock() - self._since >= 1.5):
            words = max(self._buf.rfind(" "), self._buf.rfind("\n")) + 1 or n  # never cut inside a word
            out, self._buf, self._since = self._buf[:words], self._buf[words:], self._clock()
            return out
        return None

    def flush(self) -> str | None:
        out, self._buf = self._buf, ""
        return out or None


def _json_objects(text: str):
    decoder, pos = json.JSONDecoder(), text.find("{")
    while pos != -1:
        try:
            obj, end = decoder.raw_decode(text, pos)
        except json.JSONDecodeError:
            end = pos + 1
        else:
            yield obj
        pos = text.find("{", end)


def parse_answer[M: BaseModel](raw: Any, model: type[M]) -> M:
    """Validate a CLI's answer, digging it out of fences or prose. Raises ValueError."""
    if not isinstance(raw, str):
        return model.model_validate(raw)
    error: ValueError = ValueError("no JSON object found in the answer")
    for obj in _json_objects(raw):
        try:
            return model.model_validate(obj)
        except ValueError as e:
            error = e
    raise error


def short_command(command: str, cwd: Path | None) -> str:
    """What was run, without the shell around it and without the folder it ran in."""
    if wrapper := _SHELL.match(command):
        command = command[wrapper.end():].strip()
        if len(command) > 1 and command[0] == command[-1] and command[0] in "\"'":
            command = command[1:-1].replace('\\"', '"')
    if cwd:
        for folder in (str(cwd), cwd.as_posix()):
            command = re.sub(rf"""^cd ["']?{re.escape(folder)}["']?\s*(?:&&|;)\s*""", "", command, flags=re.I)
            command = re.sub(re.escape(folder) + r"[\\/]", "", command, flags=re.I)
    return " ".join(command.split())


class Turn:
    """Parser for one CLI run. Subclasses read their JSON lines in `feed` and report through here."""

    def __init__(self, agent: AgentId, cwd: Path | None = None):
        """`cwd` is set for a turn that may change the files in it."""
        self.agent, self.cwd = agent, cwd
        self.ended = False  # the CLI said that the turn is over
        self.refused: list[str] = []  # what stopped the turn, if a refusal did
        self.outside: list[str] = []  # files it asked for that are not in `cwd`
        self.files_touched: list[str] = []
        self.commands_run: list[str] = []
        self.events: list[ArenaEvent] = []
        self.answer_value: Any = None
        self.error: str | None = None
        self._state: AgentVisualState | None = None
        self._chunker = Chunker()
        self.new_block()
        self.state(AgentVisualState.THINKING)

    def feed(self, obj: dict) -> None:
        raise NotImplementedError

    def raw_answer(self, proc: ProcessResult, files: Path) -> Any:
        return self.answer_value

    def complaint(self) -> str | None:
        """What the CLI itself said went wrong, if anything."""
        return self.error

    def emit(self, event_type: str, **fields: Any) -> None:
        self.events.append(ArenaEvent(timestamp_ms=0, event_type=event_type, agent=self.agent, **fields))

    def state(self, visual: AgentVisualState) -> None:
        if visual != self._state:
            self.flush()
            self._state = visual
            self.emit("agent_state", visual_state=visual, summary=visual.value.replace("_", " ").lower())

    def chunk(self, text: str | None) -> None:
        if text and text.strip():
            self.emit("agent_stream_chunk", detail=text.strip())

    def flush(self) -> None:
        self.chunk(self._chunker.flush())

    def search(self, kind: str, query: str) -> None:
        self.state(AgentVisualState.SEARCHING_WEB)
        self.emit("web_search", url_or_query=query, payload={"kind": kind}, summary=f"{kind}: {query}")

    def tool(self, kind: str, target: str, ok: bool | None = None) -> None:
        """Something done to the worktree. `ok` is None while a command is still running."""
        if self.cwd is None:
            return
        if kind in ("edit", "read"):
            target, inside = self._place(target)
            if not inside:
                self.outside.append(target)
            elif kind == "edit" and ok and target not in self.files_touched:
                self.files_touched.append(target)
        elif kind == "run":
            target = short_command(target, self.cwd)
            if ok is not None:
                self.commands_run.append(target)
        self.state(AgentVisualState.DRAFTING if kind == "edit" else AgentVisualState.THINKING)
        self.flush()
        self.emit("node_tool_activity", summary=f"{_ACTIVITY[kind]} {target}"[:200],
                  payload={"kind": kind, "target": target[:200], "ok": ok})

    def _place(self, path: str) -> tuple[str, bool]:
        """A path as people should read it, and whether it is in the worktree."""
        full = Path(self.cwd, path).resolve()
        try:
            return full.relative_to(self.cwd.resolve()).as_posix(), True
        except ValueError:
            return f"…/{full.name}", False  # the rest is somebody's home folder

    def new_block(self) -> None:
        self.flush()
        self._block, self._json, self._pos = "", "", 0

    def say(self, delta: str) -> None:
        """Model text: prose is shown as is, a JSON answer only as the sentences inside it."""
        first = not self._block.strip()
        self._block += delta
        if self.cwd is None and self._block.lstrip().startswith(("{", "`")):
            self.draft(self._block if first else delta)
        elif delta:
            self.state(AgentVisualState.THINKING)
            self.chunk(self._chunker.add(delta))

    def draft(self, fragment: str) -> None:
        self.state(AgentVisualState.DRAFTING)
        self._json += fragment
        while (start := self._json.find('"', self._pos)) != -1:
            match = _JSON_STRING.match(self._json, start)
            if not match:
                break  # still being written
            self._pos = match.end()
            try:
                value = json.loads(match.group())
            except json.JSONDecodeError:
                continue
            if len(value) >= 30 and " " in value:  # skips keys, slugs and URLs
                self.chunk(value[:200])

    def answer(self, proc: ProcessResult, files: Path) -> Any:
        raw = None if self.error else self.raw_answer(proc, files)
        if raw is None or raw == "":
            detail = self.error or proc.stderr_tail.strip()[-600:] or "the CLI gave no answer"
            raise ProviderError(f"{detail} (exit code {proc.returncode}, no answer)")
        return raw


class _Ping(BaseModel):
    reply: str


class CliProvider:
    """One model turn is one short-lived CLI process. Subclasses hold only what differs."""

    agent_id: AgentId
    binary: str
    install: str
    login: str
    model_env: str
    default_model: str | None = None
    turn_class: type[Turn]

    def __init__(self, seat: AgentId | None = None, model: str | None = None, model_label: str = "") -> None:
        """`seat` is who this is at the table; the class only knows its family."""
        self.agent_id = seat or type(self).agent_id
        self.model = model or os.environ.get(self.model_env) or self.default_model
        self.model_label = model_label

    def build_command(
        self, files: Path, schema: dict, *, web_research: bool, effort: str
    ) -> list[str]:
        """Arguments after the executable. `files` is a throwaway directory for schema and output."""
        raise NotImplementedError

    def build_workspace_command(
        self, files: Path, *, cwd: str, commands: Sequence[list[str]], max_turns: int, effort: str
    ) -> list[str]:
        """The same for a turn that may change the files in `cwd` and run `commands`."""
        raise NotImplementedError

    def encode_stdin(self, prompt: str, *, web_research: bool) -> str:
        return prompt

    def locate(self) -> list[str] | None:
        return resolve_command(self.binary)

    def _unavailable(self) -> tuple[str, str]:
        """Why locate() found nothing, and what to do about it."""
        fix = f"{self.install}, then: {self.login}"
        if found := shutil.which(self.binary):
            return f"`{self.binary}` is {Path(found).name}, but what it runs could not be worked out", fix
        return f"`{self.binary}` was not found", fix

    async def invoke_structured(
        self,
        *,
        prompt: str,
        response_model: type[T],
        web_research: bool,
        effort: str,
        timeout_seconds: int,
        on_event: EventCallback,
    ) -> T:
        try:
            command = self.locate()
            if not command:
                why, fix = self._unavailable()
                raise ProviderError(f"{why}. Fix: {fix}")
            schema = strict_json_schema(response_model)
            clock = asyncio.get_running_loop().time
            deadline = clock() + timeout_seconds  # shared by both attempts
            text = prompt
            for attempt in (1, 2):
                raw = await self._run_turn(command, text, schema, web_research, effort, timeout_seconds,
                                           deadline - clock(), on_event)
                try:
                    value = parse_answer(raw, response_model)
                    break
                except ValueError as e:
                    if attempt == 2 or deadline - clock() < MIN_RETRY_SECONDS:
                        raise ProviderError(
                            f"{self.binary}: no valid JSON for {response_model.__name__}"
                            f"{' after a retry' if attempt == 2 else ', and no time left to retry'}: "
                            f"{str(e)[:600]}"
                        ) from e
                    text = (f"{prompt}\n\nYour previous answer did not match the required JSON schema:\n"
                            f"{str(e)[:2000]}\nAnswer again with only the corrected JSON.")
        except ProviderError as e:
            await self._status(on_event, AgentVisualState.ERROR, str(e))
            raise
        await self._status(on_event, AgentVisualState.DONE, "done")
        return value

    async def _status(self, on_event: EventCallback, visual: AgentVisualState, summary: str) -> None:
        await on_event(ArenaEvent(timestamp_ms=0, event_type="agent_state", agent=self.agent_id,
                                  visual_state=visual, summary=summary))

    async def invoke_workspace(
        self,
        *,
        cwd: str,
        prompt: str,
        owned_globs: list[str],
        max_turns: int,
        timeout_seconds: int,
        on_event: EventCallback,
        effort: str = "high",
        commands: Sequence[list[str]] = (),
    ) -> WorkspaceTurnResult:
        """See `AgentProvider`. `max_turns` binds only Claude; the other CLIs have no such flag."""
        clock = time.monotonic
        start = clock()
        result = WorkspaceTurnResult(agent=self.agent_id, ok=False)
        command = self.locate()
        if not command:
            why, fix = self._unavailable()
            result.error_message = f"{why}. Fix: {fix}"
            result.auth_error = True  # waiting would not help here either
        text = prompt
        for attempt in (1, 2) if command else ():
            with tempfile.TemporaryDirectory(prefix="crucible-", ignore_cleanup_errors=True) as tmp:
                files, turn = Path(tmp), self.turn_class(self.agent_id, Path(cwd))
                args = self.build_workspace_command(files, cwd=cwd, commands=commands, max_turns=max_turns,
                                                    effort=effort)
                await self._work(command + args, text, turn, files, result, timeout_seconds,
                                 start + timeout_seconds - clock(), on_event)
            if not turn.refused or attempt == 2 or start + timeout_seconds - clock() < MIN_RETRY_SECONDS:
                break
            what = ", ".join(dict.fromkeys(turn.refused + turn.outside))
            text = (f"{prompt}\n\nYour last attempt stopped early because this was refused: {what}.\n"
                    "Only files inside the current folder can be changed. What you wrote there is still there: "
                    "look at it, then finish the work without the refused step.")
        result.duration_ms = max(1, int((clock() - start) * 1000))
        if result.ok:
            await self._status(on_event, AgentVisualState.DONE, "done")
        else:
            await self._status(on_event, AgentVisualState.ERROR, result.error_message)
        return result

    async def _work(self, command, prompt, turn, files, result, total, remaining, on_event) -> None:
        """One run with write access; how it went goes into `result`."""
        error, stderr = None, ""
        try:
            proc = await self._stream(turn, command, self.encode_stdin(prompt, web_research=False), turn.cwd,
                                      remaining, on_event)
        except StreamTimeout as e:
            error, stderr = f"timed out after {total}s", e.stderr_tail
        except SpawnError as e:
            error = f"could not start: {e}"
        else:
            if turn.error or proc.returncode or not turn.ended:
                stderr = proc.stderr_tail
                error = (turn.complaint() or stderr.strip()[-600:]
                         or f"stopped before it was finished (exit code {proc.returncode})")
        for so_far, new in ((result.files_touched, turn.files_touched), (result.commands_run, turn.commands_run)):
            so_far.extend(x for x in new if new is turn.commands_run or x not in so_far)
        if error:
            turn.refused = []  # a real failure; asking again would not help
            result.rate_limited, result.auth_error, result.retry_at_ms = read_refusal(
                f"{turn.complaint() or ''}\n{stderr}", time.time())
        elif turn.refused:
            error = f"stopped without finishing, because it was refused: {', '.join(dict.fromkeys(turn.refused))}"
        else:
            result.summary = str(turn.raw_answer(proc, files) or "").strip()
        result.ok = not error
        fix = f" Fix: {self.login}" if result.auth_error else ""
        result.error_message = f"{self.binary}: {error}{fix}" if error else None

    def _failure(self, message: str) -> ProviderError:
        fix = f" Fix: {self.login}" if _AUTH_PROBLEM.search(message) else ""
        return ProviderError(f"{self.binary}: {message}{fix}")

    async def _run_turn(self, command, prompt, schema, web_research, effort, total, remaining, on_event) -> Any:
        with tempfile.TemporaryDirectory(prefix="crucible-", ignore_cleanup_errors=True) as tmp:
            files, cwd = Path(tmp), Path(tmp) / "cwd"
            cwd.mkdir()  # empty, so the CLI finds no project files or instructions
            turn = self.turn_class(self.agent_id)
            args = self.build_command(files, schema, web_research=web_research, effort=effort)
            try:
                proc = await self._stream(turn, command + args, self.encode_stdin(prompt, web_research=web_research),
                                          cwd, remaining, on_event)
            except StreamTimeout as e:
                said = [turn.complaint(), e.stderr_tail.strip()[-600:]]
                raise self._failure(". ".join([f"timed out after {total}s", *filter(None, said)])) from e
            except SpawnError as e:
                raise self._failure(f"could not start: {e}") from e
            try:
                return turn.answer(proc, files)
            except ProviderError as e:
                raise self._failure(str(e)) from None

    async def _stream(self, turn, command, stdin, cwd, remaining, on_event) -> ProcessResult:
        """Run the CLI and pass on what it does while it does it."""

        async def drain() -> None:
            while turn.events:
                await on_event(turn.events.pop(0))

        async def on_line(line: str) -> None:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                return  # banners and warnings
            if isinstance(obj, dict):
                with contextlib.suppress(Exception):  # a malformed event must never end a turn
                    turn.feed(obj)
                await drain()

        await drain()
        proc = await run_streaming(command, stdin=stdin, env=child_env(), cwd=cwd, timeout=remaining, on_line=on_line)
        turn.flush()
        await drain()
        return proc

    async def health_check(self) -> ProviderHealth:
        command = self.locate()
        health = ProviderHealth(agent=self.agent_id, ok=False, binary_found=command[-1] if command else None)
        if not command:
            health.error, health.fix = self._unavailable()
            return health

        async def ignore(_event: ArenaEvent) -> None:
            pass

        start = time.monotonic()
        try:
            pong = await self.invoke_structured(
                prompt="Health check. Put the word ready in the reply field.", response_model=_Ping,
                web_research=False, effort="low", timeout_seconds=90, on_event=ignore,
            )
            health.ok, health.raw_preview = True, pong.reply[:80]
        except ProviderError as e:
            health.error = str(e)
            health.fix = self.login if _AUTH_PROBLEM.search(str(e)) else None
        health.latency_ms = max(1, int((time.monotonic() - start) * 1000))
        return health
