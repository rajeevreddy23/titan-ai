"""Runs one AI employee on one task: the tool-use loop with permissions, approvals, limits and retries."""

import asyncio
import json
import time
from typing import Any

import asyncpg

from app.ai import catalog, usage
from app.ai.types import ModelError, ServerToolSpec, ToolCall, ToolResult, ToolSpec
from app.db import Connection
from app.engine import scheduler
from app.engine.common import TERMINAL, enqueue, log, notify
from app.engine.prompts import agent_system
from app.tools.base import ToolContext, ToolError
from app.tools.builtin import effective_access
from app.tools.registry import get_tool

MAX_DEPENDENCY_CHARS = 12_000


class TaskAborted(Exception):
    pass


async def _load(conn: Connection, task_id: str) -> asyncpg.Record | None:
    return await conn.fetchrow(
        """
        select t.*, t.id::text as tid, t.organization_id::text as org, t.parent_id::text as root,
               t.project_id::text as project, t.agent_id::text as aid,
               a.name as agent_name, a.designation, a.system_instructions, a.model, a.effort,
               a.max_execution_seconds, a.max_steps, a.max_tokens_per_task, a.knowledge_scopes, a.is_active,
               r.status as root_status, r.description as objective
        from public.tasks t
        left join public.agents a on a.id = t.agent_id
        left join public.tasks r on r.id = t.parent_id
        where t.id = $1::uuid
        """,
        task_id,
    )


async def _dependency_context(conn: Connection, task_id: str) -> str:
    rows = await conn.fetch(
        """
        select d.title, d.output_text, a.name as agent_name,
               (select string_agg(f.name || ' (file id ' || f.id || ')', ', ')
                  from public.generated_files f where f.task_id = d.id) as files
        from public.task_dependencies td
        join public.tasks d on d.id = td.depends_on_id
        left join public.agents a on a.id = d.agent_id
        where td.task_id = $1::uuid and d.status = 'completed'
        order by d.created_at
        """,
        task_id,
    )
    parts = []
    for r in rows:
        text = (r["output_text"] or "")[:MAX_DEPENDENCY_CHARS]
        files = f"\nFiles: {r['files']}" if r["files"] else ""
        parts.append(f"### {r['title']} (by {r['agent_name'] or 'an employee'})\n{text}{files}")
    return "\n\n".join(parts)


async def _permissions(conn: Connection, agent_id: str) -> tuple[set[str], dict[str, bool]]:
    tools = {
        r[0]
        for r in await conn.fetch(
            "select tool_name from public.agent_tools where agent_id = $1::uuid", agent_id
        )
    }
    perms = {
        r[0]: r[1]
        for r in await conn.fetch(
            "select access::text, requires_approval from public.agent_permissions where agent_id = $1::uuid",
            agent_id,
        )
    }
    return tools, perms


def _task_prompt(task: asyncpg.Record, deps: str) -> str:
    sections = [f"## Task\n{task['title']}"]
    if task["description"]:
        sections.append(f"## Details\n{task['description']}")
    if task["expected_output"]:
        sections.append(f"## Expected output\n{task['expected_output']}")
    if task["objective"] and task["kind"] != "objective":
        sections.append(f"## Overall objective (for context)\n{task['objective']}")
    extra = task["input"] if isinstance(task["input"], dict) else json.loads(task["input"] or "{}")
    if extra.get("revision"):
        sections.append(f"## Revision requested by quality review\n{extra['revision']}")
    if extra.get("context"):
        sections.append(f"## Additional context\n{extra['context']}")
    if deps:
        sections.append(f"## Inputs from other employees\n{deps}")
    sections.append(
        "## How to finish\nDo the work using your tools where they help. If the result is a document, data or "
        "code that the user would want to download, save it with create_deliverable. End with a concise summary "
        "of what you produced and any caveats."
    )
    return "\n\n".join(sections)


async def _execute(tool_name: str, ctx: ToolContext, call: ToolCall) -> ToolResult:
    tool = get_tool(tool_name)
    if tool is None or tool.handler is None:
        return ToolResult(call, f"Unknown tool {tool_name}", is_error=True)
    try:
        content = await asyncio.wait_for(tool.handler(ctx, call.input), timeout=120)
        return ToolResult(call, content)
    except ToolError as exc:
        return ToolResult(call, str(exc), is_error=True)
    except TimeoutError:
        return ToolResult(call, "The tool timed out", is_error=True)
    except Exception as exc:  # noqa: BLE001 - report tool crashes to the model, not the worker
        return ToolResult(call, f"Tool failed: {type(exc).__name__}", is_error=True)


async def run_task(pool: asyncpg.Pool, task_id: str, resume: bool = False) -> None:
    async with pool.acquire() as conn:
        task = await _load(conn, task_id)
        if task is None or task["status"] in TERMINAL:
            return
        org, root = task["org"], task["root"]
        if task["root_status"] in ("cancelled", "failed"):
            await conn.execute("update public.tasks set status = 'cancelled' where id = $1::uuid", task_id)
            return
        if not task["aid"] or not task["is_active"]:
            await _fail(pool, task_id, "The assigned employee is missing or deactivated", retryable=False)
            return
        limit = await usage.plan_limit(conn, org, "monthly_tokens")
        if limit >= 0 and await usage.monthly_tokens(conn, org) >= limit:
            await _fail(
                pool, task_id, "The organization's monthly token limit has been reached", retryable=False
            )
            return

        model, provider = await catalog.resolve(conn, task["model"])
        enabled, perms = await _permissions(conn, task["aid"])

        if resume:
            execution = await conn.fetchrow(
                """select id::text, state, steps, input_tokens, output_tokens, started_at from public.agent_executions
                   where task_id = $1::uuid and status = 'paused' order by started_at desc limit 1""",
                task_id,
            )
            if execution is None:
                return
            state = (
                json.loads(execution["state"]) if isinstance(execution["state"], str) else execution["state"]
            )
            execution_id = execution["id"]
            await conn.execute(
                "update public.agent_executions set status = 'running' where id = $1::uuid", execution_id
            )
        else:
            deps = await _dependency_context(conn, task_id)
            prompt = _task_prompt(task, deps)
            state = {
                "messages": [provider.user_message(prompt)],
                "provider": provider.name,
                "model": model.id,
            }
            execution_id = await conn.fetchval(
                """insert into public.agent_executions (organization_id, task_id, agent_id, model, attempt, state)
                   values ($1::uuid, $2::uuid, $3::uuid, $4, $5, $6::jsonb) returning id::text""",
                org,
                task_id,
                task["aid"],
                model.id,
                task["attempts"] + 1,
                json.dumps(state),
            )
        await conn.execute(
            """update public.tasks set status = 'running', started_at = coalesce(started_at, now()),
                 attempts = attempts + $2 where id = $1::uuid""",
            task_id,
            0 if resume else 1,
        )
        await log(
            conn,
            organization_id=org,
            root_task_id=root,
            task_id=task_id,
            agent_id=task["aid"],
            event="task.resumed" if resume else "task.started",
            message=f"{task['agent_name']} {'resumed' if resume else 'started'}: {task['title']}",
            data={"model": model.label},
        )

    system = agent_system(task["system_instructions"], task["agent_name"], task["designation"])
    tool_specs = [
        ToolSpec(t.name, t.description, t.input_schema)
        for name in sorted(enabled)
        if (t := get_tool(name)) is not None and not t.server and t.handler is not None
    ]
    server_tools = []
    if provider.name in ("anthropic", "gemini"):
        for name in ("web_search", "web_fetch"):
            if name in enabled and (
                model.supports_web_search or (provider.name == "gemini" and name == "web_search")
            ):
                server_tools.append(ServerToolSpec(kind=name, max_uses=5))  # type: ignore[arg-type]
    ctx = ToolContext(
        pool=pool,
        organization_id=org,
        task_id=task_id,
        root_task_id=root,
        project_id=task["project"],
        agent_id=task["aid"],
        agent_name=task["agent_name"],
        knowledge_scopes=list(task["knowledge_scopes"] or []),
    )
    messages: list[dict[str, Any]] = state["messages"]
    steps = int(state.get("steps", 0))
    tokens = int(state.get("tokens", 0))
    citations: list[dict[str, str]] = state.get("citations", [])
    deadline = time.monotonic() + task["max_execution_seconds"]

    try:
        # Finish tool calls that were waiting on a human decision.
        if resume and state.get("pending"):
            results = await _resolve_pending(pool, ctx, state)
            messages.append(provider.tool_results_message(results))
            state.pop("pending", None)

        final_text = ""
        while True:
            async with pool.acquire() as conn:
                status = await conn.fetchval("select status from public.tasks where id = $1::uuid", task_id)
            if status == "cancelled":
                raise TaskAborted("Cancelled")
            if steps >= task["max_steps"]:
                raise ModelError(f"Stopped after the step limit ({task['max_steps']}) without finishing")
            if tokens >= task["max_tokens_per_task"]:
                raise ModelError("Stopped at the per-task token budget")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ModelError("Stopped at the execution time limit")

            step = await asyncio.wait_for(
                provider.step(
                    model=model.id,
                    system=system,
                    messages=messages,
                    tools=tool_specs,
                    server_tools=server_tools,
                    effort=task["effort"],
                ),
                timeout=remaining,
            )
            steps += 1
            tokens += step.usage.total
            citations.extend(step.citations)
            messages.append(step.assistant_message)
            async with pool.acquire() as conn:
                await usage.record(
                    conn,
                    organization_id=org,
                    model=model,
                    usage=step.usage,
                    agent_id=task["aid"],
                    task_id=task_id,
                )
                await conn.execute(
                    """update public.agent_executions set steps = $2, input_tokens = input_tokens + $3,
                         output_tokens = output_tokens + $4 where id = $1::uuid""",
                    execution_id,
                    steps,
                    step.usage.input_tokens,
                    step.usage.output_tokens,
                )
                await conn.execute(
                    "update public.tasks set tokens_used = tokens_used + $2 where id = $1::uuid",
                    task_id,
                    step.usage.total,
                )

            if step.stop == "refusal":
                raise ModelError("The model declined this task")
            if step.stop == "pause":
                continue
            if not step.tool_calls:
                final_text = step.text
                break

            # Classify tool calls: run, block, or hold for approval.
            ready: list[ToolCall] = []
            blocked: list[ToolResult] = []
            needs_approval: list[tuple[ToolCall, str]] = []
            for call in step.tool_calls:
                tool = get_tool(call.name)
                if tool is None or call.name not in enabled:
                    blocked.append(ToolResult(call, f"{call.name} is not enabled for this employee", True))
                    continue
                access = effective_access(tool, call.input)
                if (
                    access != "read"
                    and access not in perms
                    and not (access == "high_impact" and "external" in perms)
                ):
                    blocked.append(ToolResult(call, f"This employee lacks the {access} permission", True))
                    continue
                if access == "read":
                    ready.append(call)
                elif access == "high_impact" or perms.get(access, True):
                    needs_approval.append((call, access))
                else:
                    ready.append(call)

            done = list(blocked) + list(await asyncio.gather(*[_execute(c.name, ctx, c) for c in ready]))
            async with pool.acquire() as conn:
                for r in done:
                    await log(
                        conn,
                        organization_id=org,
                        root_task_id=root,
                        task_id=task_id,
                        agent_id=task["aid"],
                        event="tool.error" if r.is_error else "tool.called",
                        level="warning" if r.is_error else "info",
                        message=(
                            r.content[:200]
                            if r.is_error
                            else (
                                get_tool(r.call.name).describe_call(r.call.input)  # type: ignore[union-attr]
                                if get_tool(r.call.name)
                                else r.call.name
                            )
                        ),
                        data={"tool": r.call.name},
                    )

            if needs_approval:
                state.update(
                    messages=messages,
                    steps=steps,
                    tokens=tokens,
                    citations=citations,
                    pending={
                        "done": [_result_dict(r) for r in done],
                        "calls": [_call_dict(c) | {"access": a} for c, a in needs_approval],
                    },
                )
                await _pause_for_approval(pool, task, execution_id, state, needs_approval)
                return
            messages.append(provider.tool_results_message(done))

        output = {"text": final_text, "files": ctx.created_files, "citations": _dedupe(citations)}
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute(
                """update public.agent_executions set status = 'completed', completed_at = now(),
                     state = $2::jsonb where id = $1::uuid""",
                execution_id,
                json.dumps({"steps": steps, "tokens": tokens}),
            )
            await conn.execute(
                """update public.tasks set status = 'completed', completed_at = now(), output = $2::jsonb,
                     output_text = $3, error = null where id = $1::uuid and status <> 'cancelled'""",
                task_id,
                json.dumps(output),
                final_text,
            )
            await log(
                conn,
                organization_id=org,
                root_task_id=root,
                task_id=task_id,
                agent_id=task["aid"],
                event="task.completed",
                message=f"{task['agent_name']} completed: {task['title']}",
                data={"files": ctx.created_files, "tokens": tokens},
            )
            await scheduler.on_task_finished(conn, task_id)
    except TaskAborted:
        async with pool.acquire() as conn:
            await conn.execute(
                "update public.agent_executions set status = 'cancelled', completed_at = now() "
                "where id = $1::uuid",
                execution_id,
            )
    except (ModelError, TimeoutError) as exc:
        message = str(exc) or "The model call timed out"
        async with pool.acquire() as conn:
            await conn.execute(
                "update public.agent_executions set status = 'failed', error = $2, completed_at = now() where id = $1::uuid",
                execution_id,
                message,
            )
        retryable = not any(s in message for s in ("declined", "limit", "budget"))
        await _fail(pool, task_id, message, retryable=retryable)


def _call_dict(c: ToolCall) -> dict[str, Any]:
    return {"id": c.id, "name": c.name, "input": c.input}


def _result_dict(r: ToolResult) -> dict[str, Any]:
    return {"call": _call_dict(r.call), "content": r.content, "is_error": r.is_error}


def _dedupe(citations: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    for c in citations:
        seen.setdefault(c["url"], c)
    return list(seen.values())[:50]


async def _pause_for_approval(
    pool: asyncpg.Pool,
    task: asyncpg.Record,
    execution_id: str,
    state: dict[str, Any],
    calls: list[tuple[ToolCall, str]],
) -> None:
    org, root, task_id = task["org"], task["root"], task["tid"]
    async with pool.acquire() as conn, conn.transaction():
        ids = []
        for call, access in calls:
            tool = get_tool(call.name)
            summary = tool.describe_call(call.input) if tool else call.name
            ids.append(
                await conn.fetchval(
                    """insert into public.approval_requests
                     (organization_id, task_id, execution_id, agent_id, tool_name, tool_input, access, summary)
                   values ($1::uuid, $2::uuid, $3::uuid, $4::uuid, $5, $6::jsonb, $7::tool_access, $8)
                   returning id::text""",
                    org,
                    task_id,
                    execution_id,
                    task["aid"],
                    call.name,
                    json.dumps(call.input),
                    access,
                    summary,
                )
            )
        for (call, _), rid in zip(calls, ids, strict=True):
            for c in state["pending"]["calls"]:
                if c["id"] == call.id:
                    c["approval_id"] = rid
        await conn.execute(
            "update public.agent_executions set status = 'paused', state = $2::jsonb where id = $1::uuid",
            execution_id,
            json.dumps(state, default=str),
        )
        await conn.execute(
            "update public.tasks set status = 'waiting_for_approval' where id = $1::uuid", task_id
        )
        await log(
            conn,
            organization_id=org,
            root_task_id=root,
            task_id=task_id,
            agent_id=task["aid"],
            event="approval.requested",
            message=f"{task['agent_name']} is waiting for approval: "
            + "; ".join(
                (get_tool(c.name).describe_call(c.input) if get_tool(c.name) else c.name)  # type: ignore[union-attr]
                for c, _ in calls
            ),
        )
        await notify(
            conn,
            organization_id=org,
            kind="approval",
            title=f"Approval needed: {task['title']}",
            body=f"{task['agent_name']} wants to run a high-impact action.",
            link="/approvals",
        )


async def _resolve_pending(pool: asyncpg.Pool, ctx: ToolContext, state: dict[str, Any]) -> list[ToolResult]:
    pending = state["pending"]
    results = [ToolResult(ToolCall(**d["call"]), d["content"], d["is_error"]) for d in pending["done"]]
    for c in pending["calls"]:
        call = ToolCall(id=c["id"], name=c["name"], input=c["input"])
        async with pool.acquire() as conn:
            decision = await conn.fetchrow(
                "select status, decision_note from public.approval_requests where id = $1::uuid",
                c.get("approval_id"),
            )
        if decision and decision["status"] == "approved":
            result = await _execute(call.name, ctx, call)
        else:
            note = (decision["decision_note"] if decision else None) or "no reason given"
            result = ToolResult(
                call,
                f"A human reviewer rejected this action ({note}). Do not retry it; "
                "continue without it and mention it in your summary.",
                True,
            )
        async with pool.acquire() as conn:
            await log(
                conn,
                organization_id=ctx.organization_id,
                root_task_id=ctx.root_task_id,
                task_id=ctx.task_id,
                agent_id=ctx.agent_id,
                event="tool.called" if not result.is_error else "tool.rejected",
                level="info" if not result.is_error else "warning",
                message=f"{'Ran approved' if not result.is_error else 'Skipped rejected'} action: {call.name}",
            )
        results.append(result)
    return results


async def _fail(pool: asyncpg.Pool, task_id: str, message: str, retryable: bool) -> None:
    async with pool.acquire() as conn, conn.transaction():
        task = await conn.fetchrow(
            "select organization_id::text as org, parent_id::text as root, attempts, max_retries, title, "
            "agent_id::text as aid, status from public.tasks where id = $1::uuid for update",
            task_id,
        )
        if task is None or task["status"] in TERMINAL:
            return
        if retryable and task["attempts"] <= task["max_retries"]:
            await conn.execute(
                "update public.tasks set status = 'assigned', error = $2 where id = $1::uuid",
                task_id,
                message,
            )
            delay = 5 * 2 ** max(task["attempts"] - 1, 0)
            await enqueue(conn, "run_task", {"task_id": task_id}, task["org"], delay_seconds=delay)
            await log(
                conn,
                organization_id=task["org"],
                root_task_id=task["root"],
                task_id=task_id,
                agent_id=task["aid"],
                level="warning",
                event="task.retry",
                message=f"Retrying {task['title']} in {delay}s: {message}",
            )
            return
        await conn.execute(
            "update public.tasks set status = 'failed', error = $2, completed_at = now() where id = $1::uuid",
            task_id,
            message,
        )
        await log(
            conn,
            organization_id=task["org"],
            root_task_id=task["root"],
            task_id=task_id,
            agent_id=task["aid"],
            level="error",
            event="task.failed",
            message=f"{task['title']} failed: {message}",
        )
        await scheduler.on_task_finished(conn, task_id)
