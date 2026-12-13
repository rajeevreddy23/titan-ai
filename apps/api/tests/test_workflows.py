"""Workflow Studio: graph validation, templates, branching, approval gates, schedules."""

from datetime import UTC, datetime

from app.db import get_pool
from app.engine import workflows
from app.worker import drain
from tests.test_engine import setup_org


def node(key, type_, label=None, **config):
    return {"key": key, "type": type_, "label": label or key, "config": config}


async def detail(client, owner, slug, root_id):
    return (await client.get(f"/organizations/{slug}/objectives/{root_id}", headers=owner.headers)).json()


async def test_validation_rejects_bad_graphs(client, make_user):
    owner, slug = await setup_org(client, make_user)
    base = f"/organizations/{slug}/workflows"
    cyclic = {
        "name": "Loop",
        "nodes": [node("a", "trigger"), node("b", "notification"), node("c", "notification")],
        "edges": [
            {"source_key": "a", "target_key": "b"},
            {"source_key": "b", "target_key": "c"},
            {"source_key": "c", "target_key": "b"},
        ],
    }
    resp = await client.post(base, json=cyclic, headers=owner.headers)
    assert resp.status_code == 422 and "cycles" in resp.text
    unlabeled = {
        "name": "Cond",
        "nodes": [
            node("a", "trigger"),
            node("c", "condition", operator="contains", value="x"),
            node("d", "output"),
        ],
        "edges": [{"source_key": "a", "target_key": "c"}, {"source_key": "c", "target_key": "d"}],
    }
    assert (await client.post(base, json=unlabeled, headers=owner.headers)).status_code == 422
    bad_cron = {"name": "S", "schedule_cron": "every day", "nodes": [node("a", "trigger")]}
    assert (await client.post(base, json=bad_cron, headers=owner.headers)).status_code == 422


async def test_branching_run_skips_untaken_path(client, make_user):
    owner, slug = await setup_org(client, make_user)
    body = {
        "name": "Branchy",
        "nodes": [
            node("start", "trigger"),
            node("check", "condition", operator="contains", value="urgent"),
            node("yes", "notification", "Escalate", title="Urgent: {{input}}"),
            node("no", "notification", "Log only", title="Routine"),
            node("done", "output", "Result"),
        ],
        "edges": [
            {"source_key": "start", "target_key": "check"},
            {"source_key": "check", "target_key": "yes", "branch": "true"},
            {"source_key": "check", "target_key": "no", "branch": "false"},
            {"source_key": "yes", "target_key": "done"},
            {"source_key": "no", "target_key": "done"},
        ],
    }
    wf = (await client.post(f"/organizations/{slug}/workflows", json=body, headers=owner.headers)).json()
    resp = await client.post(
        f"/organizations/{slug}/workflows/{wf['id']}/run",
        json={"input": "an URGENT outage"},
        headers=owner.headers,
    )
    assert resp.status_code == 201, resp.text
    await drain(get_pool())
    d = await detail(client, owner, slug, resp.json()["root_id"])
    assert d["status"] == "completed", d
    by_key = {t["plan_key"]: t for t in d["tasks"]}
    assert by_key["yes"]["status"] == "completed"
    assert by_key["no"]["status"] == "cancelled" and "branch" in by_key["no"]["error"]
    assert by_key["done"]["status"] == "completed"
    assert len(d["files"]) == 1
    notes = (await client.get(f"/organizations/{slug}/notifications", headers=owner.headers)).json()["items"]
    assert any(n["title"] == "Urgent: an URGENT outage" for n in notes)

    # The workflow lists its run history.
    wf_detail = (
        await client.get(f"/organizations/{slug}/workflows/{wf['id']}", headers=owner.headers)
    ).json()
    assert wf_detail["run_count"] == 1 and wf_detail["runs"][0]["status"] == "completed"


async def test_template_with_agents_and_approval_gate(client, make_user):
    owner, slug = await setup_org(client, make_user)
    templates = (await client.get("/workflow-templates")).json()
    assert {"competitor-brief", "content-pipeline", "weekly-report"} <= {t["slug"] for t in templates}
    wf = (
        await client.post(
            f"/organizations/{slug}/workflows/from-template",
            json={"template": "competitor-brief"},
            headers=owner.headers,
        )
    ).json()
    run = (
        await client.post(
            f"/organizations/{slug}/workflows/{wf['id']}/run",
            json={"input": "project management tools"},
            headers=owner.headers,
        )
    ).json()
    await drain(get_pool())
    d = await detail(client, owner, slug, run["root_id"])
    by_key = {t["plan_key"]: t for t in d["tasks"]}
    assert by_key["market"]["status"] == "completed" and by_key["pricing"]["status"] == "completed"
    assert by_key["compare"]["status"] == "completed"
    assert by_key["review"]["status"] == "waiting_for_approval"
    assert by_key["report"]["status"] == "pending"
    assert d["status"] == "running"

    approvals = (await client.get(f"/organizations/{slug}/approvals", headers=owner.headers)).json()
    gate = next(a for a in approvals if a["task_id"] == by_key["review"]["id"])
    resp = await client.post(
        f"/organizations/{slug}/approvals/{gate['id']}/decision",
        json={"decision": "approved"},
        headers=owner.headers,
    )
    assert resp.status_code == 200
    await drain(get_pool())
    d = await detail(client, owner, slug, run["root_id"])
    assert d["status"] == "completed", d
    assert all(t["status"] == "completed" for t in d["tasks"])
    # Parallel nodes finished concurrently without deadlocks or retries.
    async with get_pool().acquire() as conn:
        retries = await conn.fetchval(
            """select coalesce(max(j.attempts), 0) from public.jobs j join public.organizations o on o.id = j.organization_id
               where o.slug = $1""",
            slug,
        )
    assert retries == 1
    # The final deliverable is the written brief, not the notification text.
    assert "Notification sent" not in (d["output_text"] or "")


async def test_rejected_gate_fails_run(client, make_user):
    owner, slug = await setup_org(client, make_user)
    body = {
        "name": "Gate",
        "nodes": [
            node("start", "trigger"),
            node("gate", "approval", message="Ship it?"),
            node("after", "notification"),
        ],
        "edges": [
            {"source_key": "start", "target_key": "gate"},
            {"source_key": "gate", "target_key": "after"},
        ],
    }
    wf = (await client.post(f"/organizations/{slug}/workflows", json=body, headers=owner.headers)).json()
    run = (
        await client.post(f"/organizations/{slug}/workflows/{wf['id']}/run", json={}, headers=owner.headers)
    ).json()
    await drain(get_pool())
    approval = (await client.get(f"/organizations/{slug}/approvals", headers=owner.headers)).json()[0]
    assert approval["summary"] == "Ship it?"
    await client.post(
        f"/organizations/{slug}/approvals/{approval['id']}/decision",
        json={"decision": "rejected"},
        headers=owner.headers,
    )
    await drain(get_pool())
    d = await detail(client, owner, slug, run["root_id"])
    assert d["status"] == "failed"
    by_key = {t["plan_key"]: t for t in d["tasks"]}
    assert by_key["gate"]["status"] == "failed" and by_key["after"]["status"] == "cancelled"


async def test_schedule_tick_starts_due_runs(client, make_user):
    owner, slug = await setup_org(client, make_user)
    body = {
        "name": "Nightly",
        "status": "active",
        "schedule_cron": "0 2 * * *",
        "schedule_timezone": "Asia/Kolkata",
        "nodes": [node("start", "trigger"), node("note", "notification", title="Nightly ran")],
        "edges": [{"source_key": "start", "target_key": "note"}],
    }
    wf = (await client.post(f"/organizations/{slug}/workflows", json=body, headers=owner.headers)).json()
    assert wf["next_run_at"] is not None
    nxt = datetime.fromisoformat(wf["next_run_at"])
    assert nxt > datetime.now(UTC)
    assert nxt.astimezone(UTC).hour == 20 and nxt.minute == 30  # 02:00 IST
    async with get_pool().acquire() as conn:
        await conn.execute(
            "update public.workflows set next_run_at = now() - interval '1 minute' where id = $1::uuid",
            wf["id"],
        )
    await workflows.schedule_tick(get_pool())
    await drain(get_pool())
    detail_ = (await client.get(f"/organizations/{slug}/workflows/{wf['id']}", headers=owner.headers)).json()
    assert detail_["run_count"] == 1 and detail_["runs"][0]["trigger"] == "schedule"
    assert detail_["runs"][0]["status"] == "completed"
    assert datetime.fromisoformat(detail_["next_run_at"]) > datetime.now(UTC)


async def test_viewer_cannot_edit_or_run(client, make_user):
    owner, slug = await setup_org(client, make_user)
    viewer = await make_user()
    invite = (
        await client.post(
            f"/organizations/{slug}/invitations",
            json={"email": viewer.email, "role": "viewer"},
            headers=owner.headers,
        )
    ).json()
    token = invite["accept_url"].rsplit("/", 1)[1]
    await client.post("/invitations/accept", json={"token": token}, headers=viewer.headers)
    body = {"name": "W", "nodes": [node("start", "trigger")]}
    assert (
        await client.post(f"/organizations/{slug}/workflows", json=body, headers=viewer.headers)
    ).status_code == 403
    wf = (await client.post(f"/organizations/{slug}/workflows", json=body, headers=owner.headers)).json()
    assert (await client.get(f"/organizations/{slug}/workflows", headers=viewer.headers)).status_code == 200
    resp = await client.post(
        f"/organizations/{slug}/workflows/{wf['id']}/run", json={}, headers=viewer.headers
    )
    assert resp.status_code == 403
