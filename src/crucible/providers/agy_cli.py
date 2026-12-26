"""Gemini through the Antigravity CLI. Flags: docs/cli-flags-verified.md."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path

from crucible.contracts import AgentId, AgentVisualState

from .base import CliProvider, Turn

# --sandbox does not stop file writes; these rules are what make a turn read-only.
_DENY = ["write_file(*)", "command(*)", "mcp(*)", "execute_url(*)", "download_url(*)"]
_WEB_TOOLS = {"search_web": "search", "read_url_content": "fetch"}
_WORK_TOOLS = {"write_file": ("edit", "path"), "read_file": ("read", "path"), "run_command": ("run", "commandline")}


class AgyTurn(Turn):
    step = None

    def __init__(self, agent: AgentId, cwd: Path | None = None):
        super().__init__(agent, cwd)
        self.reported: set[int] = set()
        self.started: set[int] = set()

    def feed(self, obj: dict) -> None:
        if obj.get("event") == "result":
            result, self.ended = obj.get("result", {}), True
            if result.get("status") != "SUCCESS":
                self.error = str(result.get("error") or result.get("response") or result.get("status"))
            else:
                structured = result.get("structured_output")
                self.answer_value = result.get("response") if structured is None else structured
                if not str(self.answer_value or "").strip():  # a refusal ends the turn, and it still calls that a success
                    self.refused = [str(d.get("action")) for d in result.get("denied_actions") or []]
        elif obj.get("event") == "step_update":
            self._step(obj.get("step_update", {}))

    def _step(self, step: dict) -> None:
        index = step.get("step_index")
        if index != self.step:
            self.step = index
            self.new_block()
        if step.get("step_type") == "agent_response":
            if step.get("text_delta"):
                self.say(step["text_delta"])
            elif step.get("state") == "ACTIVE":
                self.state(AgentVisualState.THINKING)
            return
        info = step.get("tool_info", {})
        params = {k.lower(): v for k, v in info.get("parameters", {}).items()}
        if (kind := _WEB_TOOLS.get(step.get("tool_name"))) and index not in self.reported:
            # Other tool steps of a debate are denied ones, which is normal and not worth showing.
            if query := params.get("query" if kind == "search" else "url"):
                self.reported.add(index)
                self.search(kind, str(query))
        elif step.get("tool_name") in _WORK_TOOLS and self.cwd and index not in self.reported:
            kind, key = _WORK_TOOLS[step["tool_name"]]
            if step.get("state") in ("DONE", "ERROR"):
                self.reported.add(index)
                self.tool(kind, str(params.get(key, "")), self._worked(kind, step, info, params))
            elif kind == "run" and index not in self.started:
                self.started.add(index)
                self.tool(kind, str(params.get(key, "")))

    def _worked(self, kind: str, step: dict, info: dict, params: dict) -> bool:
        if step["state"] == "ERROR" or info.get("error"):
            return False
        if kind == "edit":  # after a refusal later steps say DONE although nothing happened
            return Path(self.cwd, params["path"]).is_file()
        code = re.match(r"Command exited with code (-?\d+)", str(info.get("output", "")))
        return not code or code[1] == "0"


class GeminiProvider(CliProvider):
    agent_id = AgentId.GEMINI
    binary = "agy"
    install = "install Antigravity from https://antigravity.google"
    login = "agy login"
    model_env = "CRUCIBLE_GEMINI_MODEL"
    turn_class = AgyTurn

    def build_command(self, files: Path, schema: dict, *, web_research: bool, effort: str) -> list[str]:
        permissions = {"allow": ["read_url(*)"], "deny": _DENY}
        if not web_research:
            permissions = {"allow": [], "deny": [*_DENY, "read_url(*)"]}
        schema_file, settings_file = files / "schema.json", files / "settings.json"
        schema_file.write_text(json.dumps(schema), encoding="utf-8")
        settings_file.write_text(json.dumps({"permissions": permissions}), encoding="utf-8")
        return [
            "--input-format", "stream-json", "--output-format", "stream-json",
            "--json-schema", str(schema_file),
            "--sandbox", "--disable-slash-commands", "--settings", str(settings_file),
            *self._model_flags(effort),
        ]

    def build_workspace_command(
        self, files: Path, *, cwd: str, commands: Sequence[list[str]], max_turns: int, effort: str
    ) -> list[str]:
        # The sandbox does confine the terminal, and accept-edits (no other mode) confines the file tools.
        settings_file = files / "settings.json"
        permissions = {"allow": ["command(*)"], "deny": ["mcp(*)", "execute_url(*)", "download_url(*)"]}
        settings_file.write_text(json.dumps({"permissions": permissions}), encoding="utf-8")
        return [
            "--input-format", "stream-json", "--output-format", "stream-json", "--sandbox", "--mode", "accept-edits",
            "--disable-slash-commands", "--settings", str(settings_file), *self._model_flags(effort),
        ]

    def _model_flags(self, effort: str) -> list[str]:
        level = {"standard": "medium"}.get(effort, effort)
        # Listed models carry the effort in their id, and its highest is called xhigh there.
        model = (self.model or "").replace("*", {"max": "xhigh"}.get(level, level))
        return [
            *(["--model", model] if model else []),
            *([] if "*" in (self.model or "") else ["--effort", level]),
        ]

    def encode_stdin(self, prompt: str, *, web_research: bool) -> str:
        if not web_research:  # no agy permission rule can block search_web, so asking is all there is
            prompt += "\n\nDo not search the web or open any URL."
        return json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
