"""End-to-end tests of the orchestration engine using the offline demo model and a scripted model."""

import json
import uuid
from typing import Any

import pytest

from app.ai import catalog
from app.ai.types import StepResult, ToolCall, Usage
from app.db import get_pool
from app.worker import drain
from tests.conftest import unique_slug


async def setup_org(client, make_user):
    owner = await make_user()
    slug = unique_slug()
    resp = await client.post(
        "/organizations", json={"name": "Engine Co", "slug": slug}, headers=owner.headers
    )
    assert resp.status_code == 201
    return owner, slug


async def test_templates_and_models(client):
    templates = (await client.get("/agent-templates")).json()
    assert len(templates) == 20
    assert {"commander", "quality-assurance", "research-agent"} <= {t["slug"] for t in templates}
    models = (await client.get("/models")).json()
    demo = next(m for m in models if m["id"] == "titan-demo")
    assert demo["available"] is True
    tools = {t["name"] for t in (await client.get("/tools")).json()}
    assert {"web_search", "create_deliverable", "analyze_dataset", "http_request"} <= tools


async def test_employee_crud_and_limits(client, make_user):
    owner, slug = await setup_org(client, make_user)
    base = f"/organizations/{slug}/agents"
    resp = await client.post(f"{base}/hire", json={"template": "research-agent"}, headers=owner.headers)
    assert resp.status_code == 201, resp.text
    hired = resp.json()
    assert "web_search" in hired["tools"] and hired["permissions"] == []

    body = {
        "name": "Ops Bot",
        "department": "operations",
        "designation": "Ops",
        "description": "d",
        "system_instructions": "You handle operations work carefully.",
        "model": "claude-sonnet-5-5",
        "tools": ["create_deliverable", "http_request"],
        "permissions": [{"access": "external", "requires_approval": False}],
    }
    resp = await client.post(base, json=body, headers=owner.headers)
    assert resp.status_code == 201, resp.text
    agent = resp.json()
    assert agent["permissions"] == [{"access": "external", "requires_approval": False}]

    dup = (await client.post(f"{base}/{agent['id']}/duplicate", headers=owner.headers)).json()
    assert dup["name"] == "Ops Bot (copy)" and set(dup["tools"]) == {"create_deliverable", "http_request"}

    # Free plan allows 3 employees.
    resp = await client.post(f"{base}/hire", json={"template": "seo-agent"}, headers=owner.headers)
    assert resp.status_code == 402

    body["is_active"] = False
    resp = await client.put(f"{base}/{agent['id']}", json=body, headers=owner.headers)
    assert resp.json()["is_active"] is False
    assert (await client.delete(f"{base}/{dup['id']}", headers=owner.headers)).status_code == 204

    bad = {**body, "tools": ["delete_everything"]}
    assert (await client.post(base, json=bad, headers=owner.headers)).status_code == 422


async def test_objective_runs_end_to_end_with_demo_model(client, make_user):
    owner, slug = await setup_org(client, make_user)
    resp = await client.post(
        f"/organizations/{slug}/objectives",
        json={"prompt": "Research five competitors and create a marketing campaign"},
        headers=owner.headers,
    )
    assert resp.status_code == 201, resp.text
    root_id = resp.json()["id"]

    await drain(get_pool())

    detail = (await client.get(f"/organizations/{slug}/objectives/{root_id}", headers=owner.headers)).json()
    assert detail["status"] == "completed", detail
    assert detail["plan"] and detail["plan"]["tasks"], "plan must survive objective completion"
    assert detail["model_id"] == "titan-demo"
    kinds = [t["kind"] for t in detail["tasks"]]
    assert kinds.count("step") >= 2 and "verification" in kinds and "synthesis" in kinds
    assert all(t["status"] == "completed" for t in detail["tasks"])
    events = [entry["event"] for entry in detail["logs"]]
    for e in (
        "objective.received",
        "plan.created",
        "task.started",
        "task.completed",
        "verification.approved",
        "synthesis.started",
        "objective.completed",
    ):
        assert e in events, e
    # Independent steps were planned without dependencies, so they could run in parallel.
    steps = [t for t in detail["tasks"] if t["kind"] == "step"]
    assert sum(1 for s in steps if not s["depends_on"]) >= 2
    assert detail["files"], "deliverables are linked to the objective"
    assert "Demo output" in detail["output_text"]

    files = (await client.get(f"/organizations/{slug}/files", headers=owner.headers)).json()
    resp = await client.get(f"/organizations/{slug}/files/{files[0]['id']}/download", headers=owner.headers)
    assert resp.status_code == 200 and b"Demo output" in resp.content

    stats = (await client.get(f"/organizations/{slug}/analytics", headers=owner.headers)).json()
    assert stats["tasks"]["completed"] >= 3 and stats["usage"]["cost_is_estimate"] is True
    notes = (await client.get(f"/organizations/{slug}/notifications", headers=owner.headers)).json()
    assert any("Completed" in n["title"] for n in notes["items"])


class ScriptedProvider:
    """Calls http_request with POST once (high impact), then finishes."""

    name = "demo"

    def user_message(self, text: str) -> dict[str, Any]:
        return {"role": "user", "content": text}

    def tool_results_message(self, results):
        return {"role": "tool", "content": [{"content": r.content, "is_error": r.is_error} for r in results]}

    async def step(self, *, model, system, messages, tools, server_tools, effort, max_tokens=16000):
        results = [m for m in messages if m.get("role") == "tool"]
        if not results:
            call = ToolCall(
                id=str(uuid.uuid4()),
                name="http_request",
                input={"method": "POST", "url": "https://example.com/publish", "body": "x"},
            )
            return StepResult(
                {"role": "assistant", "content": "call"}, "", [call], Usage(10, 5), "tool_use", model
            )
        text = "Finished. Tool said: " + results[-1]["content"][0]["content"]
        return StepResult({"role": "assistant", "content": text}, text, [], Usage(10, 5), "end", model)

    async def generate_json(self, *, model, system, prompt, schema, effort):
        if "tasks" in schema.get("properties", {}):
            return (
                {
                    "title": "Publish",
                    "summary": "s",
                    "tasks": [
                        {
                            "key": "t1",
                            "title": "Publish the post",
                            "description": "Publish",
                            "agent": "custom-publisher",
                            "depends_on": [],
                            "expected_output": "Confirmation",
                        }
                    ],
                },
                Usage(),
                model,
            )
        return {"approved": True, "summary": "ok", "issues": []}, Usage(), model


@pytest.fixture
def scripted(monkeypatch):
    async def resolve(conn, model_id):
        info = await catalog.get_model(conn, "titan-demo")
        return info, ScriptedProvider()

    monkeypatch.setattr(catalog, "resolve", resolve)


async def test_high_impact_action_waits_for_human_approval(client, make_user, scripted, database):
    owner, slug = await setup_org(client, make_user)
    body = {
        "name": "Publisher",
        "department": "marketing",
        "system_instructions": "You publish approved content.",
        "model": "titan-demo",
        "tools": ["http_request"],
        "permissions": [{"access": "external"}],
    }
    agent = (await client.post(f"/organizations/{slug}/agents", json=body, headers=owner.headers)).json()
    async with get_pool().acquire() as conn:  # give it a predictable roster slug
        await conn.execute("update public.agents set template_slug = null where id = $1::uuid", agent["id"])

    import app.engine.commander as cmd

    original = cmd._roster

    async def roster(conn, org):
        r = await original(conn, org)
        return {("custom-publisher" if v["id"] == agent["id"] else k): v for k, v in r.items()}

    cmd._roster = roster
    try:
        root = (
            await client.post(
                f"/organizations/{slug}/objectives",
                json={"prompt": "Publish our launch post"},
                headers=owner.headers,
            )
        ).json()
        await drain(get_pool())
        approvals = (await client.get(f"/organizations/{slug}/approvals", headers=owner.headers)).json()
        assert len(approvals) == 1 and approvals[0]["access"] == "high_impact"
        detail = (
            await client.get(f"/organizations/{slug}/objectives/{root['id']}", headers=owner.headers)
        ).json()
        step = next(t for t in detail["tasks"] if t["kind"] == "step")
        assert step["status"] == "waiting_for_approval"

        resp = await client.post(
            f"/organizations/{slug}/approvals/{approvals[0]['id']}/decision",
            json={"decision": "rejected", "note": "Not yet"},
            headers=owner.headers,
        )
        assert resp.status_code == 200
        await drain(get_pool())
        detail = (
            await client.get(f"/organizations/{slug}/objectives/{root['id']}", headers=owner.headers)
        ).json()
        step = next(t for t in detail["tasks"] if t["kind"] == "step")
        assert step["status"] == "completed"
        assert "rejected this action (Not yet)" in step["output_text"]
        assert detail["status"] == "completed"
        # Deciding twice is refused.
        resp = await client.post(
            f"/organizations/{slug}/approvals/{approvals[0]['id']}/decision",
            json={"decision": "approved"},
            headers=owner.headers,
        )
        assert resp.status_code == 409
    finally:
        cmd._roster = original


async def test_cancel_objective_and_isolation(client, make_user):
    owner, slug = await setup_org(client, make_user)
    other, other_slug = await setup_org(client, make_user)
    root = (
        await client.post(
            f"/organizations/{slug}/objectives",
            json={"prompt": "Write a blog post about AI"},
            headers=owner.headers,
        )
    ).json()
    assert (
        await client.get(f"/organizations/{other_slug}/objectives/{root['id']}", headers=other.headers)
    ).status_code == 404
    assert (
        await client.post(f"/organizations/{slug}/objectives/{root['id']}/cancel", headers=other.headers)
    ).status_code == 404
    assert (
        await client.post(f"/organizations/{slug}/objectives/{root['id']}/cancel", headers=owner.headers)
    ).status_code == 204
    await drain(get_pool())
    detail = (
        await client.get(f"/organizations/{slug}/objectives/{root['id']}", headers=owner.headers)
    ).json()
    assert detail["status"] == "cancelled"


def test_plan_validation_rejects_cycles():
    from app.engine.commander import Plan, PlanTask, _validate

    def t(key, deps):
        return PlanTask(key=key, title=key, description="d", agent="a", depends_on=deps, expected_output="o")

    assert (
        _validate(Plan(title="x", summary="s", tasks=[t("t1", ["t2"]), t("t2", ["t1"])]), {"a"}, 10)
        is not None
    )
    assert _validate(Plan(title="x", summary="s", tasks=[t("t1", []), t("t2", ["t1"])]), {"a"}, 10) is None
    assert "Unknown employee" in _validate(
        Plan(
            title="x",
            summary="s",
            tasks=[
                PlanTask(
                    key="t1", title="x", description="d", agent="zzz", depends_on=[], expected_output="o"
                )
            ],
        ),
        {"a"},
        10,
    )
    assert (
        _validate(Plan(title="x", summary="s", tasks=[t(f"t{i}", []) for i in range(11)]), {"a"}, 10)
        is not None
    )


def test_exports_render_office_formats():
    from app import exports

    md = "# Report\n\nIntro **bold**.\n\n- one\n- two\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n## Next\n- point"
    assert exports.render("docx", md)[:2] == b"PK"
    assert exports.render("pdf", md)[:4] == b"%PDF"
    assert exports.render("pptx", md)[:2] == b"PK"
    assert exports.render("xlsx", "name,value\nA,1\nB,2.5")[:2] == b"PK"
    assert json.loads(json.dumps({"ok": True}))
