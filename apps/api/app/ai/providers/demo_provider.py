"""Offline demo model.

Used when no model API key is configured so the whole platform (planning,
parallel execution, approvals, verification, deliverables) can be exercised
end to end. Every output it writes says plainly that it is a placeholder.
"""

import re
import uuid
from typing import Any

from app.ai.types import (
    Effort,
    ServerToolSpec,
    StepResult,
    ToolCall,
    ToolResult,
    ToolSpec,
    Usage,
)

NOTICE = (
    "> **Demo output.** No AI model API key is configured, so this placeholder was produced by "
    "TITAN's offline demo model. Add ANTHROPIC_API_KEY (or GEMINI_API_KEY) to get real results."
)

# Keyword -> agent slug, used to build a plausible plan offline.
_ROUTES = [
    (r"research|competitor|market|startup|trend|compare|find|identify", "research-agent"),
    (r"competit|swot|pricing", "competitive-intelligence"),
    (r"strategy|business|operat|analy[sz]e my company", "business-manager"),
    (r"financ|budget|cash|revenue|cost|pricing model", "finance-analyst"),
    (r"marketing|campaign|audience|brand", "marketing-strategist"),
    (r"content|blog|post|copy|social", "content-creator"),
    (r"seo|keyword", "seo-agent"),
    (r"code|api|app|build|develop|implement", "developer-agent"),
    (r"test", "testing-agent"),
    (r"data|csv|excel|dataset|chart", "data-analyst"),
    (r"document|pdf|invoice|extract", "document-specialist"),
    (r"support|customer|ticket", "customer-support"),
    (r"plan|project|timeline|deadline", "project-manager"),
]


def _agents_from_prompt(prompt: str) -> list[str]:
    return re.findall(r"^- slug: ([a-z0-9-]+)", prompt, flags=re.M)


def _demo_usage(text: str) -> Usage:
    # Not real tokens: the demo model is free, so usage is reported as zero.
    return Usage()


class DemoProvider:
    name = "demo"

    def user_message(self, text: str) -> dict[str, Any]:
        return {"role": "user", "content": text}

    def tool_results_message(self, results: list[ToolResult]) -> dict[str, Any]:
        return {"role": "tool", "content": [{"name": r.call.name, "content": r.content} for r in results]}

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
    ) -> StepResult:
        first = str(messages[0].get("content", ""))
        title_match = re.search(r"^## Task\n(.+)$", first, flags=re.M)
        title = title_match.group(1).strip() if title_match else "Assigned task"
        already_called = any(m.get("role") == "tool" for m in messages)
        tool_names = {t.name for t in tools}

        if not already_called and "create_deliverable" in tool_names and "deliverable" in first.lower():
            body = f"# {title}\n\n{NOTICE}\n\n## Summary\n\nPlaceholder result for: {title}.\n"
            call = ToolCall(
                id=str(uuid.uuid4()),
                name="create_deliverable",
                input={
                    "filename": re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] + ".md",
                    "format": "markdown",
                    "content": body,
                },
            )
            return StepResult(
                assistant_message={"role": "assistant", "content": f"calling {call.name}"},
                text="",
                tool_calls=[call],
                usage=_demo_usage(""),
                stop="tool_use",
                served_model=model,
            )

        text = f"{NOTICE}\n\n**{title}**: placeholder findings. Replace the demo model with a real one to get substantive work."
        return StepResult(
            assistant_message={"role": "assistant", "content": text},
            text=text,
            tool_calls=[],
            usage=_demo_usage(text),
            stop="end",
            served_model=model,
        )

    async def generate_json(
        self, *, model: str, system: str, prompt: str, schema: dict[str, Any], effort: Effort
    ) -> tuple[dict[str, Any], Usage, str]:
        props = schema.get("properties", {})
        if "tasks" in props:
            return self._plan(prompt), Usage(), model
        if "approved" in props:
            return (
                {"approved": True, "summary": "Demo verification: not a real review.", "issues": []},
                Usage(),
                model,
            )
        if "next_node" in props:
            return {"next_node": "", "reason": "Demo model: took the default branch."}, Usage(), model
        return {}, Usage(), model

    def _plan(self, prompt: str) -> dict[str, Any]:
        objective = prompt.split("## Objective", 1)[-1].split("##", 1)[0].strip()
        available = _agents_from_prompt(prompt)
        chosen: list[str] = []
        for pattern, slug in _ROUTES:
            if re.search(pattern, objective, flags=re.I) and slug in available and slug not in chosen:
                chosen.append(slug)
        if not chosen:
            chosen = [s for s in available if s not in {"commander", "quality-assurance"}][:1]
        chosen = chosen[:4]
        tasks: list[dict[str, Any]] = []
        for i, slug in enumerate(chosen):
            tasks.append(
                {
                    "key": f"t{i + 1}",
                    "title": f"{slug.replace('-', ' ').title()} contribution",
                    "description": f"Handle the part of the objective that fits the {slug} role: {objective[:200]}",
                    "agent": slug,
                    "depends_on": [],
                    "expected_output": "A concise written result.",
                }
            )
        if "report-writer" in available and len(tasks) > 1:
            tasks.append(
                {
                    "key": f"t{len(tasks) + 1}",
                    "title": "Compile the report",
                    "description": "Combine the results into one deliverable.",
                    "agent": "report-writer",
                    "depends_on": [t["key"] for t in tasks],
                    "expected_output": "A markdown report deliverable.",
                }
            )
        return {
            "title": objective[:80] or "Objective",
            "summary": "Demo plan generated offline from keywords in the objective.",
            "tasks": tasks,
        }
