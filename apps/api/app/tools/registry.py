from app.tools.base import Tool
from app.tools.builtin import BUILTIN_TOOLS

_TOOLS: dict[str, Tool] = {t.name: t for t in BUILTIN_TOOLS}


def _load_extensions() -> None:
    from app.integrations.tools import INTEGRATION_TOOLS
    from app.knowledge.tools import KNOWLEDGE_TOOLS

    for tool in [*KNOWLEDGE_TOOLS, *INTEGRATION_TOOLS]:
        _TOOLS[tool.name] = tool


_load_extensions()


def register(tool: Tool) -> None:
    _TOOLS[tool.name] = tool


def get_tool(name: str) -> Tool | None:
    return _TOOLS.get(name)


def all_tools() -> list[Tool]:
    return list(_TOOLS.values())
