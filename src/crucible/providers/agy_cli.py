"""Gemini through the Antigravity CLI. Flags: docs/cli-flags-verified.md."""

from __future__ import annotations

import json
from pathlib import Path

from crucible.contracts import AgentId, AgentVisualState

from .base import CliProvider, Turn

# --sandbox does not stop file writes; these rules are what make a turn read-only.
_DENY = ["write_file(*)", "command(*)", "mcp(*)", "execute_url(*)", "download_url(*)"]
_WEB_TOOLS = {"search_web": "search", "read_url_content": "fetch"}


class AgyTurn(Turn):
    step = None

    def __init__(self, agent: AgentId):
        super().__init__(agent)
        self.reported: set[int] = set()

    def feed(self, obj: dict) -> None:
        if obj.get("event") == "result":
            result = obj.get("result", {})
            if result.get("status") != "SUCCESS":
                self.error = str(result.get("error") or result.get("response") or result.get("status"))
            else:
                structured = result.get("structured_output")
                self.answer_value = result.get("response") if structured is None else structured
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
        elif (kind := _WEB_TOOLS.get(step.get("tool_name"))) and index not in self.reported:
            # Other tool steps are denied ones, which is normal and not worth showing.
            params = {k.lower(): v for k, v in step.get("tool_info", {}).get("parameters", {}).items()}
            if query := params.get("query" if kind == "search" else "url"):
                self.reported.add(index)
                self.search(kind, str(query))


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
        level = {"standard": "medium"}.get(effort, effort)
        # Listed models carry the effort in their id, and its highest is called xhigh there.
        model = (self.model or "").replace("*", {"max": "xhigh"}.get(level, level))
        return [
            "--input-format", "stream-json", "--output-format", "stream-json",
            "--json-schema", str(schema_file),
            "--sandbox", "--disable-slash-commands", "--settings", str(settings_file),
            *(["--model", model] if model else []),
            *([] if "*" in (self.model or "") else ["--effort", level]),
        ]

    def encode_stdin(self, prompt: str, *, web_research: bool) -> str:
        if not web_research:  # no agy permission rule can block search_web, so asking is all there is
            prompt += "\n\nDo not search the web or open any URL."
        return json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
