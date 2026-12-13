"""Workflow execution (Phase 6).

A run creates a root task (kind 'objective', linked through workflow_run_id) and one
task per node, with task_dependencies from the edges. Agent-type nodes run through the
normal runner, so they get tools, permissions, approvals, limits and retries. The
other node types are deterministic and run here.

Readiness rule: a node is evaluated once every upstream node is terminal. It runs if
at least one incoming edge is active (source completed, and for a condition source
the edge's branch matches the result); otherwise it is skipped. Skips propagate.
"""

import json
import re
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
import httpx
from croniter import croniter

from app.db import Connection
from app.engine.common import TERMINAL, enqueue, log, notify
from app.storage import save_generated_file
from app.tools.base import ToolError
from app.tools.builtin import _public_host

AGENT_TYPES = {"agent", "research", "data", "document"}

# Default employee for typed nodes when the node does not name one.
TYPE_TEMPLATES = {
    "agent": "business-manager",
    "research": "research-agent",
    "data": "data-analyst",
    "document": "document-specialist",
}

TYPE_HINTS = {
    "research": "Research the topic using web search where available. Cite sources with URLs.",
    "data": "Analyze the relevant data. Use the dataset tools when a file is referenced.",
    "document": "Produce a polished document. Save it with create_deliverable.",
}


def next_run(cron: str, tz: str, after: datetime | None = None) -> datetime:
    zone = ZoneInfo(tz)
    base = (after or datetime.now(UTC)).astimezone(zone)
    nxt: datetime = croniter(cron, base).get_next(datetime)
    return nxt.astimezone(UTC)


def validate_cron(cron: str) -> bool:
    return bool(croniter.is_valid(cron)) and len(cron.split()) == 5


def validate_graph(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str | None:
    """Return an error message for an invalid graph, or None."""
    keys = [n["key"] for n in nodes]
    if len(keys) != len(set(keys)):
        return "Node keys must be unique"
    if not nodes:
        return "Add at least one node"
    known = set(keys)
    types = {n["key"]: n["type"] for n in nodes}
    for e in edges:
        if e["source_key"] not in known or e["target_key"] not in known:
            return "An edge points to a node that does not exist"
        if types[e["source_key"]] == "condition" and e.get("branch") not in ("true", "false"):
            return "Edges leaving a condition must be labelled true or false"
        if types[e["target_key"]] == "trigger":
            return "A trigger cannot have incoming edges"
    incoming: dict[str, int] = dict.fromkeys(keys, 0)
    out: dict[str, list[str]] = {k: [] for k in keys}
    for e in edges:
        incoming[e["target_key"]] += 1
        out[e["source_key"]].append(e["target_key"])
    queue = [k for k, n in incoming.items() if n == 0]
    seen = 0
    while queue:
        k = queue.pop()
        seen += 1
        for t in out[k]:
            incoming[t] -= 1
            if incoming[t] == 0:
                queue.append(t)
    if seen != len(keys):
        return "Workflows cannot contain cycles"
    for n in nodes:
        cfg = n.get("config") or {}
        if n["type"] == "api" and not str(cfg.get("url", "")).startswith(("http://", "https://")):
            return f"API node '{n['label']}' needs an http(s) URL"
        if n["type"] == "condition" and cfg.get("operator") not in (
            "contains",
            "not_contains",
            "equals",
            "regex",
            "is_empty",
            "not_empty",
        ):
            return f"Condition node '{n['label']}' needs an operator"
    return None


async def _agent_for(conn: Connection, org: str, node: asyncpg.Record) -> str | None:
    cfg = json.loads(node["config"]) if isinstance(node["config"], str) else node["config"]
    if cfg.get("agent_id"):
        found = await conn.fetchval(
            "select id::text from public.agents where id = $1::uuid and organization_id = $2::uuid and is_active",
            cfg["agent_id"],
            org,
        )
        if found:
            return str(found)
    slug = cfg.get("agent_template") or TYPE_TEMPLATES.get(node["type"])
    if not slug:
        return None
    existing = await conn.fetchval(
        """select id::text from public.agents where organization_id = $1::uuid and template_slug = $2 and is_active
           order by is_system desc, created_at limit 1""",
        org,
        slug,
    )
    if existing:
        return str(existing)
    from app.engine.agents import create_from_template

    return await create_from_template(conn, org, slug)


async def create_run(
    conn: Connection, workflow_id: str, trigger: str, user_id: str | None, run_input: str = ""
) -> tuple[str, str]:
    """Create the run, its root task and node tasks. Runs as the backend (bypasses RLS)."""
    wf = await conn.fetchrow(
        "select id::text, organization_id::text as org, name, description from public.workflows where id = $1::uuid",
        workflow_id,
    )
    if wf is None:
        raise ValueError("Workflow not found")
    org = wf["org"]
    nodes = await conn.fetch(
        "select * from public.workflow_nodes where workflow_id = $1::uuid order by position_x, position_y",
        workflow_id,
    )
    edges = await conn.fetch("select * from public.workflow_edges where workflow_id = $1::uuid", workflow_id)
    run_id = await conn.fetchval(
        """insert into public.workflow_runs (workflow_id, organization_id, trigger, input, created_by)
           values ($1::uuid, $2::uuid, $3, $4, $5::uuid) returning id::text""",
        workflow_id,
        org,
        trigger,
        run_input,
        user_id,
    )
    from app.engine.agents import system_agent

    commander = await system_agent(conn, org, "commander")
    description = wf["description"] or wf["name"]
    if run_input:
        description += f"\n\nRun input:\n{run_input}"
    root = await conn.fetchval(
        """insert into public.tasks (organization_id, kind, title, description, agent_id, status, created_by,
                                     workflow_run_id, input, started_at)
           values ($1::uuid, 'objective', $2, $3, $4::uuid, 'running', $5::uuid, $6::uuid, $7::jsonb, now())
           returning id::text""",
        org,
        f"Workflow: {wf['name']}"[:120],
        description,
        commander["id"],
        user_id,
        run_id,
        json.dumps({"via": "workflow", "workflow_id": workflow_id, "trigger": trigger}),
    )
    await conn.execute(
        "update public.workflow_runs set root_task_id = $2::uuid where id = $1::uuid", run_id, root
    )
    await conn.execute("update public.workflows set last_run_at = now() where id = $1::uuid", workflow_id)

    task_ids: dict[str, str] = {}
    for n in nodes:
        cfg = json.loads(n["config"]) if isinstance(n["config"], str) else n["config"]
        agent_id = await _agent_for(conn, org, n) if n["type"] in AGENT_TYPES else None
        instructions = _fill(str(cfg.get("instructions") or ""), "", run_input)
        hint = TYPE_HINTS.get(n["type"], "")
        task_ids[n["key"]] = await conn.fetchval(
            """insert into public.tasks (organization_id, parent_id, workflow_run_id, kind, plan_key, title, description,
                                         expected_output, agent_id, status, input, created_by)
               values ($1::uuid, $2::uuid, $3::uuid, 'workflow_node', $4, $5, $6, $7, $8::uuid, 'pending', $9::jsonb, $10::uuid)
               returning id::text""",
            org,
            root,
            run_id,
            n["key"],
            n["label"],
            "\n\n".join(p for p in (instructions, hint) if p) or n["label"],
            str(cfg.get("expected_output") or ""),
            agent_id,
            json.dumps({"node_type": n["type"], "config": cfg, "run_input": run_input}),
            user_id,
        )
    for e in edges:
        await conn.execute(
            """insert into public.task_dependencies (task_id, depends_on_id, organization_id)
               values ($1::uuid, $2::uuid, $3::uuid) on conflict do nothing""",
            task_ids[e["target_key"]],
            task_ids[e["source_key"]],
            org,
        )
    await log(
        conn,
        organization_id=org,
        root_task_id=root,
        task_id=root,
        event="workflow.started",
        message=f"Workflow '{wf['name']}' started ({trigger}) with {len(nodes)} nodes.",
    )
    targets = {e["target_key"] for e in edges}
    for n in nodes:
        if n["key"] not in targets:
            await _start_node(conn, org, task_ids[n["key"]], n["type"])
    return run_id, root


async def start_run(pool: asyncpg.Pool, run_id: str) -> None:
    """Job entry point kept for compatibility: runs are created synchronously by create_run."""
    return None


async def _start_node(conn: Connection, org: str, task_id: str, node_type: str) -> None:
    await conn.execute("update public.tasks set status = 'assigned' where id = $1::uuid", task_id)
    if node_type in AGENT_TYPES:
        await enqueue(conn, "run_task", {"task_id": task_id}, org)
    else:
        await enqueue(conn, "workflow_node", {"task_id": task_id}, org)


async def _upstream_text(conn: Connection, task_id: str) -> str:
    rows = await conn.fetch(
        """select d.title, d.output_text from public.task_dependencies td join public.tasks d on d.id = td.depends_on_id
           where td.task_id = $1::uuid and d.status = 'completed' order by d.completed_at""",
        task_id,
    )
    return "\n\n".join(f"## {r['title']}\n{r['output_text'] or ''}" for r in rows)


def _evaluate(operator: str, value: str, text: str) -> bool:
    if operator == "contains":
        return value.lower() in text.lower()
    if operator == "not_contains":
        return value.lower() not in text.lower()
    if operator == "equals":
        return text.strip().lower() == value.strip().lower()
    if operator == "regex":
        try:
            return re.search(value, text, re.IGNORECASE | re.MULTILINE) is not None
        except re.error as exc:
            raise ToolError(f"Invalid regular expression: {exc}") from exc
    if operator == "is_empty":
        return not text.strip()
    if operator == "not_empty":
        return bool(text.strip())
    raise ToolError(f"Unknown operator {operator}")


def _fill(template: str, upstream: str, run_input: str) -> str:
    return template.replace("{{previous}}", upstream[:4000]).replace("{{input}}", run_input[:4000])


async def _complete(conn: Connection, task_id: str, text: str, output: dict[str, Any]) -> bool:
    result = await conn.execute(
        """update public.tasks set status = 'completed', completed_at = now(), output = $2::jsonb, output_text = $3
           where id = $1::uuid and status not in ('cancelled', 'failed', 'completed')""",
        task_id,
        json.dumps(output),
        text,
    )
    return bool(result == "UPDATE 1")


async def _fail_node(conn: Connection, task: asyncpg.Record, message: str) -> None:
    await conn.execute(
        "update public.tasks set status = 'failed', completed_at = now(), error = $2 where id = $1::uuid",
        task["tid"],
        message,
    )
    await log(
        conn,
        organization_id=task["org"],
        root_task_id=task["root"],
        task_id=task["tid"],
        level="error",
        event="task.failed",
        message=f"{task['title']} failed: {message}",
    )


async def _request_approval(
    conn: Connection, task: asyncpg.Record, tool: str, summary: str, payload: Any
) -> None:
    await conn.execute(
        """insert into public.approval_requests (organization_id, task_id, tool_name, tool_input, access, summary)
           values ($1::uuid, $2::uuid, $3, $4::jsonb, 'high_impact', $5)""",
        task["org"],
        task["tid"],
        tool,
        json.dumps(payload),
        summary[:500],
    )
    await conn.execute(
        "update public.tasks set status = 'waiting_for_approval' where id = $1::uuid", task["tid"]
    )
    await log(
        conn,
        organization_id=task["org"],
        root_task_id=task["root"],
        task_id=task["tid"],
        level="warning",
        event="approval.requested",
        message=f"{task['title']} is waiting for approval: {summary}",
    )
    await notify(
        conn,
        organization_id=task["org"],
        kind="approval",
        title="Workflow approval needed",
        body=summary[:300],
        link="/approvals",
    )


async def _approval_state(conn: Connection, task_id: str) -> asyncpg.Record | None:
    return await conn.fetchrow(
        """select r.status, r.decision_note, u.email from public.approval_requests r
           left join public.users u on u.id = r.decided_by
           where r.task_id = $1::uuid order by r.created_at desc limit 1""",
        task_id,
    )


async def run_node(pool: asyncpg.Pool, task_id: str) -> None:
    async with pool.acquire() as conn, conn.transaction():
        task = await conn.fetchrow(
            """select t.*, t.id::text as tid, t.organization_id::text as org, t.parent_id::text as root,
                      t.project_id::text as project, r.status::text as root_status
               from public.tasks t join public.tasks r on r.id = t.parent_id
               where t.id = $1::uuid for update of t""",
            task_id,
        )
        if task is None or task["status"] in TERMINAL or task["root_status"] in TERMINAL:
            return
        spec = json.loads(task["input"]) if isinstance(task["input"], str) else task["input"]
        node_type = spec.get("node_type")
        cfg: dict[str, Any] = spec.get("config") or {}
        run_input = str(spec.get("run_input") or "")
        upstream = await _upstream_text(conn, task_id)
        await conn.execute(
            "update public.tasks set status = 'running', started_at = coalesce(started_at, now()), attempts = attempts + 1 "
            "where id = $1::uuid",
            task_id,
        )
        await log(
            conn,
            organization_id=task["org"],
            root_task_id=task["root"],
            task_id=task_id,
            event="task.started",
            message=f"Running {node_type} node: {task['title']}",
        )
        try:
            if node_type == "trigger":
                await _complete(conn, task_id, run_input or "Workflow started.", {"input": run_input})
            elif node_type == "condition":
                result = _evaluate(str(cfg.get("operator")), str(cfg.get("value", "")), upstream)
                await _complete(conn, task_id, f"Condition is {str(result).lower()}.", {"result": result})
            elif node_type == "notification":
                title = _fill(str(cfg.get("title") or task["title"]), upstream, run_input)[:200]
                body = _fill(str(cfg.get("body") or "{{previous}}"), upstream, run_input)[:2000]
                await notify(
                    conn,
                    organization_id=task["org"],
                    kind="workflow",
                    title=title,
                    body=body,
                    link=f"/command-center/{task['root']}",
                )
                await _complete(conn, task_id, f"Notification sent: {title}", {"title": title})
            elif node_type == "output":
                name = str(cfg.get("file_name") or f"{task['title']}.md")
                if not name.endswith(".md"):
                    name += ".md"
                content = f"# {task['title']}\n\n{upstream or 'No upstream output.'}\n"
                file_id = await save_generated_file(
                    conn,
                    organization_id=task["org"],
                    name=name,
                    mime="text/markdown",
                    data=content.encode(),
                    task_id=task_id,
                    root_task_id=task["root"],
                    project_id=task["project"],
                )
                await _complete(conn, task_id, upstream or "No upstream output.", {"file_id": file_id})
            elif node_type == "approval":
                state = await _approval_state(conn, task_id)
                if state is None:
                    message = _fill(
                        str(cfg.get("message") or f"Approve '{task['title']}' to continue"),
                        upstream,
                        run_input,
                    )
                    await _request_approval(
                        conn, task, "workflow.approval", message, {"upstream": upstream[:2000]}
                    )
                    return
                if state["status"] == "approved":
                    note = f" Note: {state['decision_note']}" if state["decision_note"] else ""
                    await _complete(conn, task_id, f"Approved by {state['email']}.{note}", {"approved": True})
                elif state["status"] == "rejected":
                    await _fail_node(conn, task, f"Rejected by {state['email']}")
                else:
                    return
            elif node_type == "api":
                method = str(cfg.get("method") or "GET").upper()
                url = _fill(str(cfg.get("url")), "", run_input)
                body = _fill(str(cfg.get("body") or ""), upstream, run_input) if method != "GET" else ""
                if method != "GET":
                    state = await _approval_state(conn, task_id)
                    if state is None:
                        await _request_approval(
                            conn,
                            task,
                            "http_request",
                            f"send a {method} request to {url}",
                            {"method": method, "url": url, "body": body[:2000]},
                        )
                        return
                    if state["status"] == "rejected":
                        raise ToolError(f"Request rejected by {state['email']}")
                    if state["status"] != "approved":
                        return
                _public_host(url)
                async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
                    resp = await client.request(
                        method,
                        url,
                        content=body.encode() if body else None,
                        headers={"User-Agent": "TITAN-AI/1.0"},
                    )
                text = resp.text[:20_000]
                if resp.status_code >= 400:
                    raise ToolError(f"{method} {url} returned HTTP {resp.status_code}")
                await _complete(conn, task_id, text, {"status": resp.status_code})
            else:
                raise ToolError(f"Unsupported node type {node_type}")
        except (ToolError, httpx.HTTPError) as exc:
            await _fail_node(conn, task, str(exc) or exc.__class__.__name__)
        status = await conn.fetchval("select status::text from public.tasks where id = $1::uuid", task_id)
        if status == "completed":
            await log(
                conn,
                organization_id=task["org"],
                root_task_id=task["root"],
                task_id=task_id,
                event="task.completed",
                message=f"{task['title']} completed.",
            )
        await on_node_finished(conn, task_id)


async def on_node_finished(conn: Connection, task_id: str) -> None:
    node = await conn.fetchrow(
        "select organization_id::text as org, parent_id::text as root from public.tasks where id = $1::uuid",
        task_id,
    )
    if node is None:
        return
    org, root = node["org"], node["root"]
    # Serialize with sibling nodes finishing in parallel (see scheduler.on_task_finished).
    await conn.execute("select 1 from public.tasks where id = $1::uuid for no key update", root)
    successors = await conn.fetch(
        """select t.id::text, t.status::text, t.input from public.task_dependencies d
           join public.tasks t on t.id = d.task_id where d.depends_on_id = $1::uuid""",
        task_id,
    )
    for s in successors:
        if s["status"] != "pending":
            continue
        incoming = await conn.fetch(
            """select p.id::text, p.status::text, p.output, p.plan_key, p.input,
                      (select e.branch from public.workflow_edges e join public.workflow_runs wr on wr.workflow_id = e.workflow_id
                        where wr.id = p.workflow_run_id and e.source_key = p.plan_key and e.target_key = t.plan_key) as branch
               from public.task_dependencies d join public.tasks p on p.id = d.depends_on_id
               join public.tasks t on t.id = d.task_id
               where d.task_id = $1::uuid""",
            s["id"],
        )
        if any(p["status"] not in TERMINAL for p in incoming):
            continue
        active = False
        for p in incoming:
            if p["status"] != "completed":
                continue
            if p["branch"] is None:
                active = True
                break
            out = json.loads(p["output"]) if isinstance(p["output"], str) else (p["output"] or {})
            if str(bool(out.get("result"))).lower() == p["branch"]:
                active = True
                break
        spec = json.loads(s["input"]) if isinstance(s["input"], str) else s["input"]
        if active:
            await _start_node(conn, org, s["id"], spec.get("node_type", "agent"))
        else:
            await conn.execute(
                """update public.tasks set status = 'cancelled', completed_at = now(), error = 'Skipped: branch not taken'
                   where id = $1::uuid""",
                s["id"],
            )
            await on_node_finished(conn, s["id"])
    await _maybe_finish(conn, org, root)


async def _maybe_finish(conn: Connection, org: str, root: str) -> None:
    states = await conn.fetch(
        "select status::text, kind::text, output_text, title, completed_at, input from public.tasks where parent_id = $1::uuid",
        root,
    )
    if not states or any(s["status"] not in TERMINAL for s in states):
        return
    failed = [s for s in states if s["status"] == "failed"]
    done = sorted((s for s in states if s["status"] == "completed"), key=lambda s: s["completed_at"])

    def node_type(s: asyncpg.Record) -> str:
        spec = json.loads(s["input"]) if isinstance(s["input"], str) else s["input"]
        return str(spec.get("node_type", ""))

    outputs = [s for s in done if node_type(s) == "output"]
    work = [s for s in done if node_type(s) in AGENT_TYPES | {"api"}]
    finals = outputs or work or done
    final = finals[-1] if finals else None
    status = "failed" if failed else "completed"
    result = await conn.execute(
        """update public.tasks set status = $2::public.task_status, completed_at = now(), output_text = $3, error = $4
           where id = $1::uuid and status not in ('completed', 'failed', 'cancelled')""",
        root,
        status,
        final["output_text"] if final else None,
        f"{len(failed)} node(s) failed: " + ", ".join(s["title"] for s in failed) if failed else None,
    )
    if result != "UPDATE 1":
        return
    title = await conn.fetchval("select title from public.tasks where id = $1::uuid", root)
    await log(
        conn,
        organization_id=org,
        root_task_id=root,
        task_id=root,
        level="error" if failed else "info",
        event=f"workflow.{status}",
        message=f"Workflow run {status}.",
    )
    await notify(
        conn,
        organization_id=org,
        kind="workflow",
        title=f"{title} {status}",
        body="" if not failed else f"{len(failed)} node(s) failed.",
        link=f"/command-center/{root}",
    )


async def schedule_tick(pool: asyncpg.Pool) -> None:
    """Start runs for active workflows whose schedule is due."""
    async with pool.acquire() as conn, conn.transaction():
        due = await conn.fetch(
            """select id::text, schedule_cron, schedule_timezone from public.workflows
               where status = 'active' and schedule_cron is not null and next_run_at <= now()
               for update skip locked limit 20"""
        )
        for wf in due:
            await conn.execute(
                "update public.workflows set next_run_at = $2 where id = $1::uuid",
                wf["id"],
                next_run(wf["schedule_cron"], wf["schedule_timezone"]),
            )
            await create_run(conn, wf["id"], "schedule", None)
