"""Tool framework: definitions, access levels and the execution context."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import asyncpg

Access = Literal["read", "write", "external", "high_impact"]


@dataclass
class ToolContext:
    pool: asyncpg.Pool
    organization_id: str
    task_id: str
    root_task_id: str | None
    project_id: str | None
    agent_id: str | None
    agent_name: str
    knowledge_scopes: list[str] = field(default_factory=list)
    created_files: list[dict[str, str]] = field(default_factory=list)


Handler = Callable[[ToolContext, dict[str, Any]], Awaitable[str]]


@dataclass
class Tool:
    name: str
    label: str
    description: str
    input_schema: dict[str, Any]
    access: Access
    handler: Handler | None = None
    server: bool = False  # executed by the model provider (web search / fetch)
    summarize: Callable[[dict[str, Any]], str] | None = None

    def describe_call(self, args: dict[str, Any]) -> str:
        if self.summarize:
            return self.summarize(args)
        return f"{self.label}"


class ToolError(Exception):
    """Raised by a handler; the message is returned to the model as an error result."""


def schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required if required is not None else list(properties),
        "additionalProperties": False,
    }
