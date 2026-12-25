"""Claude Code CLI. Flags: docs/cli-flags-verified.md."""

from __future__ import annotations

import json
from pathlib import Path

from crucible.contracts import AgentId, AgentVisualState

from .base import CliProvider, Turn
from .catalog import model_label

_WEB_TOOLS = {"WebSearch": ("search", "query"), "WebFetch": ("fetch", "url")}


class ClaudeTurn(Turn):
    writing_answer = False

    def feed(self, obj: dict) -> None:
        match obj.get("type"):
            case "system" if obj.get("subtype") == "init" and obj.get("model"):
                self.emit("model_reported", payload={"model": model_label(obj["model"])})
            case "stream_event":
                self._stream(obj.get("event", {}))
            case "assistant":
                for block in obj.get("message", {}).get("content", []):
                    if block.get("type") == "tool_use" and block.get("name") in _WEB_TOOLS:
                        kind, key = _WEB_TOOLS[block["name"]]
                        self.search(kind, block.get("input", {}).get(key, ""))
            case "result":
                # A failed run still says subtype "success"; only is_error tells the truth.
                if obj.get("is_error"):
                    errors = "; ".join(map(str, obj.get("errors") or []))
                    self.error = str(obj.get("result") or errors or obj.get("subtype") or "the run failed")
                else:
                    structured = obj.get("structured_output")
                    self.answer_value = obj.get("result") if structured is None else structured

    def _stream(self, event: dict) -> None:
        match event.get("type"):
            case "content_block_start":
                self.new_block()
                block = event.get("content_block", {})
                name = block.get("name")
                self.writing_answer = name == "StructuredOutput"
                if self.writing_answer:
                    self.state(AgentVisualState.DRAFTING)
                elif name in _WEB_TOOLS:
                    self.state(AgentVisualState.SEARCHING_WEB)
                elif block.get("type") == "thinking":
                    self.state(AgentVisualState.THINKING)
            case "content_block_delta":
                delta = event.get("delta", {})
                if delta.get("type") == "input_json_delta":
                    if self.writing_answer:
                        self.draft(delta.get("partial_json", ""))
                else:
                    self.say(delta.get("text") or delta.get("thinking") or "")
            case "content_block_stop":
                self.flush()


class ClaudeProvider(CliProvider):
    agent_id = AgentId.CLAUDE
    binary = "claude"
    install = "npm install -g @anthropic-ai/claude-code"
    login = "claude auth login"
    model_env = "CRUCIBLE_CLAUDE_MODEL"
    default_model = "opus"
    turn_class = ClaudeTurn

    def build_command(self, files: Path, schema: dict, *, web_research: bool, effort: str) -> list[str]:
        tools = "WebSearch,WebFetch"
        web = ["--tools", tools, "--allowedTools", tools] if web_research else ["--tools", ""]
        return [
            "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            *web,
            "--permission-mode", "dontAsk", "--safe-mode", "--strict-mcp-config", "--no-session-persistence",
            "--model", self.model, "--effort", {"standard": "medium"}.get(effort, effort),
            "--json-schema", json.dumps(schema, separators=(",", ":")),
        ]
