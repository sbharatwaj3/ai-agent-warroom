"""Running a project's own commands: what the exit code was, and how many tests that means."""

from __future__ import annotations

import os
import re
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from crucible.contracts import RepoProfile, WorkshopError
from crucible.providers.base import (
    SpawnError,
    StreamTimeout,
    child_env,
    resolve_command,
    run_streaming,
    unwrap_shim,
)

TIMED_OUT = 124  # what `timeout` answers too
KEPT_LINES = 20_000

_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSW|PASSPHRASE|ASKPASS|_PWD$|_PASS$|CREDENTIAL|AUTH|COOKIE|_DSN$", re.I)
_SECRET_VALUE = re.compile(r"://[^/\s:@]*:[^/\s@]+@")  # a password inside an address
_OURS = re.compile(r"PYTEST_|VIRTUAL_ENV|NODE_TEST_CONTEXT", re.I)  # about our own process, not the project

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_PYTEST = re.compile(r"^(?:=+ )?((?:\d+ [a-z]+(?:, )?)+) in [\d.]+s", re.M)
_CARGO = re.compile(r"^test result: \w+\. (\d+) passed; (\d+) failed", re.M)
_NODE = re.compile(r"^(?:#|ℹ) (pass|fail) (\d+)\s*$", re.M)
_MOCHA = re.compile(r"^\s+(\d+) (pass|fail)ing\b", re.M)
_JEST = re.compile(r"^\s*Tests:?\s+(\d+ \w+.*)$", re.M)
_GO_TEST = re.compile(r"^--- (PASS|FAIL): ", re.M)
_GO_PACKAGE = re.compile(r"^(ok|FAIL)\s+\S+\s+(?:[\d.]+s|\(cached\))", re.M)
_UNITTEST = re.compile(r"^Ran (\d+) tests? in .*\n\s*\n(?:OK|FAILED)(.*)$", re.M)


@dataclass(frozen=True)
class Ran:
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int

    @property
    def output(self) -> str:
        return f"{self.stdout}\n{self.stderr}"


def clean_env() -> dict[str, str]:
    """For code a model wrote: nothing that looks like a secret."""
    env = {
        name: value for name, value in child_env().items()
        if not (_SECRET_NAME.search(name) or _SECRET_VALUE.search(value) or _OURS.match(name))
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"  # a fix of the same size in the same second would run the old bytecode
    return env


def _resolve(cmd: list[str], cwd: Path) -> list[str]:
    program = cmd[0]
    if "/" in program or "\\" in program:
        # Not left to the system: Windows looks for it from our folder, not from `cwd`.
        endings = (".exe", ".cmd", "") if os.name == "nt" else ("",)  # node_modules/.bin has all three
        there = next((p for e in endings if (p := cwd / f"{program}{e}").is_file()), None)
        found = unwrap_shim(there) if there else None
        problem = f"{program} is missing in {cwd.name}. Setting it up did not finish."
    else:
        found = resolve_command(program)
        problem = f"`{program}` was not found. Install it, then resume the build."
    if not found:
        raise WorkshopError(problem)
    return [*found, *cmd[1:]]


def relative_command(profile: RepoProfile, path: Path) -> list[str]:
    """The project's test command, ready to run in the checkout at `path`."""
    return _resolve(profile.test_command, path)


async def run_command(cmd: list[str], cwd: Path, timeout: float) -> Ran:  # noqa: ASYNC109
    """Never raises for what the program did. A timeout is exit code 124. The whole process tree dies with it."""
    command = _resolve(cmd, cwd)
    lines: deque[str] = deque(maxlen=KEPT_LINES)

    async def on_line(line: str) -> None:
        lines.append(line)

    start = time.perf_counter()
    try:
        done = await run_streaming(command, stdin="", env=clean_env(), cwd=cwd, timeout=timeout, on_line=on_line)
        code, stderr = done.returncode, done.stderr_tail
    except StreamTimeout as e:
        code, stderr = TIMED_OUT, f"{e.stderr_tail}\nIt did not finish in {timeout:g} seconds and was stopped."
    except SpawnError as e:
        raise WorkshopError(f"`{cmd[0]}` could not be started: {e}") from e
    return Ran(code, "\n".join(lines), stderr, max(1, round((time.perf_counter() - start) * 1000)))


def _words(text: str) -> tuple[int, int]:
    """From "1 failed, 2 passed"."""
    found = {word: int(n) for n, word in re.findall(r"(\d+) (\w+)", text)}
    return found.get("passed", 0), found.get("failed", 0) + found.get("error", 0) + found.get("errors", 0)


def count_tests(output: str) -> tuple[int, int]:
    """(passed, failed) as pytest, unittest, node, jest, vitest, mocha, cargo or go print it. Errors are failures."""
    text = _ANSI.sub("", output).replace("\r", "")
    pairs = [_words(m) for m in _PYTEST.findall(text) + _JEST.findall(text)]
    pairs += [(int(p), int(f)) for p, f in _CARGO.findall(text)]
    pairs += [(int(n), 0) if word == "pass" else (0, int(n))
              for word, n in _NODE.findall(text) + [(w, n) for n, w in _MOCHA.findall(text)]]
    for total, how in _UNITTEST.findall(text):
        broken = sum(int(n) for n in re.findall(r"(?:failures|errors)=(\d+)", how))
        pairs.append((int(total) - broken, broken))
    go = _GO_TEST.findall(text) or _GO_PACKAGE.findall(text)
    pairs += [(0, 1) if word == "FAIL" else (1, 0) for word in go]
    return sum(p for p, _ in pairs), sum(f for _, f in pairs)
