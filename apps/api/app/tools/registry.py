from app.tools.base import Tool
from app.tools.builtin import BUILTIN_TOOLS

_TOOLS: dict[str, Tool] = {t.name: t for t in BUILTIN_TOOLS}


def register(tool: Tool) -> None:
    _TOOLS[tool.name] = tool


def get_tool(name: str) -> Tool | None:
    return _TOOLS.get(name)


def all_tools() -> list[Tool]:
    return list(_TOOLS.values())
