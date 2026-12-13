"""Provider-neutral types for model calls."""

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Effort = Literal["low", "medium", "high", "xhigh", "max"]


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ServerToolSpec:
    """A tool the model provider runs itself (for example Anthropic web search)."""

    kind: Literal["web_search", "web_fetch"]
    max_uses: int = 5


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class ToolResult:
    call: ToolCall
    content: str
    is_error: bool = False


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    web_searches: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.web_searches += other.web_searches

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class StepResult:
    """One model turn. `assistant_message` is provider-native and is appended to history."""

    assistant_message: dict[str, Any]
    text: str
    tool_calls: list[ToolCall]
    usage: Usage
    stop: Literal["end", "tool_use", "pause", "max_tokens", "refusal"]
    served_model: str
    citations: list[dict[str, str]] = field(default_factory=list)


class ModelError(Exception):
    """A provider call failed in a way the task should report."""


class Provider(Protocol):
    name: str

    def user_message(self, text: str) -> dict[str, Any]: ...

    def tool_results_message(self, results: list[ToolResult]) -> dict[str, Any]: ...

    async def step(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[ToolSpec],
        server_tools: list[ServerToolSpec],
        effort: Effort,
        max_tokens: int = 16000,
    ) -> StepResult: ...

    async def generate_json(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        effort: Effort,
    ) -> tuple[dict[str, Any], Usage, str]: ...
