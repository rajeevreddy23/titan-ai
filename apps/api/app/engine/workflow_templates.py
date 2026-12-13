"""Built-in workflow templates. Agent nodes name a template slug, resolved per organization."""

from typing import Any


def _n(key: str, type_: str, label: str, x: float, y: float, **config: Any) -> dict[str, Any]:
    return {"key": key, "type": type_, "label": label, "config": config, "position_x": x, "position_y": y}


def _e(source: str, target: str, branch: str | None = None) -> dict[str, Any]:
    return {"source_key": source, "target_key": target, "branch": branch}


TEMPLATES: list[dict[str, Any]] = [
    {
        "slug": "competitor-brief",
        "name": "Competitor brief",
        "description": "Research competitors in parallel, compare them and publish a brief after review.",
        "nodes": [
            _n("start", "trigger", "Start", 0, 120),
            _n(
                "market",
                "research",
                "Market research",
                260,
                0,
                instructions="Research the competitive landscape for: {{input}}",
            ),
            _n(
                "pricing",
                "research",
                "Pricing research",
                260,
                240,
                agent_template="competitive-intelligence",
                instructions="Collect competitor pricing and packaging for: {{input}}",
            ),
            _n(
                "compare",
                "agent",
                "Comparison",
                540,
                120,
                agent_template="business-manager",
                instructions="Compare the findings and recommend positioning.",
            ),
            _n(
                "review",
                "approval",
                "Manager review",
                800,
                120,
                message="Review the competitor comparison before it is published.",
            ),
            _n(
                "report",
                "document",
                "Write brief",
                1060,
                120,
                agent_template="report-writer",
                instructions="Write a concise competitor brief with a comparison table.",
            ),
            _n(
                "notify",
                "notification",
                "Notify team",
                1320,
                120,
                title="Competitor brief is ready",
                body="{{previous}}",
            ),
        ],
        "edges": [
            _e("start", "market"),
            _e("start", "pricing"),
            _e("market", "compare"),
            _e("pricing", "compare"),
            _e("compare", "review"),
            _e("review", "report"),
            _e("report", "notify"),
        ],
    },
    {
        "slug": "content-pipeline",
        "name": "Content pipeline",
        "description": "Draft content, check it for SEO, and route it for approval only when it needs changes.",
        "nodes": [
            _n("start", "trigger", "Start", 0, 100),
            _n(
                "draft",
                "agent",
                "Draft content",
                240,
                100,
                agent_template="content-creator",
                instructions="Write the content requested: {{input}}",
            ),
            _n(
                "seo",
                "agent",
                "SEO check",
                480,
                100,
                agent_template="seo-agent",
                instructions="Review the draft for SEO. Start your answer with NEEDS CHANGES or READY.",
            ),
            _n("gate", "condition", "Needs changes?", 720, 100, operator="contains", value="NEEDS CHANGES"),
            _n(
                "revise",
                "agent",
                "Revise draft",
                960,
                0,
                agent_template="content-creator",
                instructions="Apply the SEO feedback and produce the final draft.",
            ),
            _n("final", "output", "Final content", 1200, 100, file_name="content.md"),
        ],
        "edges": [
            _e("start", "draft"),
            _e("draft", "seo"),
            _e("seo", "gate"),
            _e("gate", "revise", "true"),
            _e("gate", "final", "false"),
            _e("revise", "final"),
        ],
    },
    {
        "slug": "weekly-report",
        "name": "Weekly operations report",
        "description": "Every Monday, analyze the week and publish a report to the team.",
        "schedule_cron": "0 8 * * 1",
        "nodes": [
            _n("start", "trigger", "Every Monday 08:00", 0, 80),
            _n(
                "analyze",
                "data",
                "Analyze the week",
                260,
                80,
                instructions="Summarize key operating metrics and changes this week.",
            ),
            _n(
                "report",
                "document",
                "Write report",
                520,
                80,
                agent_template="report-writer",
                instructions="Write the weekly operations report.",
            ),
            _n("notify", "notification", "Notify team", 780, 80, title="Weekly report published"),
        ],
        "edges": [_e("start", "analyze"), _e("analyze", "report"), _e("report", "notify")],
    },
]


def get(slug: str) -> dict[str, Any] | None:
    return next((t for t in TEMPLATES if t["slug"] == slug), None)
