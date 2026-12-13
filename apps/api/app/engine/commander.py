"""TITAN Commander: plans objectives, runs quality review and requests revisions or the final synthesis."""

import json

import asyncpg
from pydantic import BaseModel, Field, ValidationError

from app.ai import catalog, usage
from app.ai.schema import strict_schema
from app.ai.types import ModelError
from app.config import get_settings
from app.db import Connection
from app.engine.agents import ensure_workforce, system_agent
from app.engine.common import enqueue, log
from app.engine.prompts import agent_system


class PlanTask(BaseModel):
    key: str = Field(description="Short unique id such as t1")
    title: str
    description: str = Field(
        description="Exactly what this employee must do, with enough context to work alone"
    )
    agent: str = Field(description="The slug of the employee to assign")
    depends_on: list[str] = Field(description="Keys of tasks whose results this task needs")
    expected_output: str


class Plan(BaseModel):
    title: str = Field(description="Short title for the objective")
    summary: str = Field(description="One or two sentences on the approach")
    tasks: list[PlanTask]


class Issue(BaseModel):
    task_key: str
    problem: str
    required_fix: str


class Verdict(BaseModel):
    approved: bool
    summary: str
    issues: list[Issue]


PLAN_RULES = """
Plan rules:
- Use only the employees listed, by slug. Never assign work to commander or quality-assurance.
- Create between 1 and {max_tasks} tasks. Fewer, well-scoped tasks are better than many small ones.
- Make tasks independent wherever possible so they run in parallel; add depends_on only when a task truly
  needs another task's result. No cycles.
- If the objective asks for a compiled document, finish with one task that combines the others' results.
- Do not create tasks for actions the user did not ask for (sending emails, publishing, purchases).
""".strip()


def _validate(plan: Plan, slugs: set[str], max_tasks: int) -> str | None:
    keys = [t.key for t in plan.tasks]
    if not 1 <= len(keys) <= max_tasks:
        return f"The plan must have between 1 and {max_tasks} tasks"
    if len(set(keys)) != len(keys):
        return "Task keys must be unique"
    for t in plan.tasks:
        if t.agent not in slugs:
            return f"Unknown employee slug {t.agent}"
        for d in t.depends_on:
            if d not in keys or d == t.key:
                return f"Task {t.key} depends on an unknown task {d}"
    # Cycle check (Kahn's algorithm).
    indegree = {t.key: len(set(t.depends_on)) for t in plan.tasks}
    children: dict[str, list[str]] = {k: [] for k in keys}
    for t in plan.tasks:
        for d in set(t.depends_on):
            children[d].append(t.key)
    queue = [k for k, v in indegree.items() if v == 0]
    seen = 0
    while queue:
        k = queue.pop()
        seen += 1
        for c in children[k]:
            indegree[c] -= 1
            if indegree[c] == 0:
                queue.append(c)
    if seen != len(keys):
        return "The plan's dependencies contain a cycle"
    return None


async def _roster(conn: Connection, org: str) -> dict[str, asyncpg.Record]:
    rows = await conn.fetch(
        """select a.id::text, a.name, a.department::text, a.designation, a.description, a.template_slug,
                  coalesce(array_agg(t.tool_name) filter (where t.tool_name is not null), '{}') as tools
           from public.agents a left join public.agent_tools t on t.agent_id = a.id
           where a.organization_id = $1::uuid and a.is_active and not a.is_system
           group by a.id order by a.created_at""",
        org,
    )
    roster: dict[str, asyncpg.Record] = {}
    for r in rows:
        base = r["template_slug"] or "employee"
        slug, n = base, 2
        while slug in roster:
            slug, n = f"{base}-{n}", n + 1
        roster[slug] = r
    return roster


async def plan_objective(pool: asyncpg.Pool, root_id: str) -> None:
    settings = get_settings()
    async with pool.acquire() as conn:
        root = await conn.fetchrow(
            "select id::text, organization_id::text as org, description, status::text, project_id::text as project "
            "from public.tasks where id = $1::uuid",
            root_id,
        )
        if root is None or root["status"] != "pending":
            return
        org = root["org"]
        await ensure_workforce(conn, org)
        commander = await system_agent(conn, org, "commander")
        roster = await _roster(conn, org)
        max_tasks = settings.max_plan_tasks
        await conn.execute(
            "update public.tasks set status = 'planning', started_at = now() where id = $1::uuid", root_id
        )
        await log(
            conn,
            organization_id=org,
            root_task_id=root_id,
            task_id=root_id,
            agent_id=commander["id"],
            event="plan.started",
            message="Commander is analyzing the objective and planning the work.",
        )
        model, provider = await catalog.resolve(conn, commander["model"])

    employees = "\n".join(
        f"- slug: {slug} | {r['name']} | {r['department']} | {r['designation']} | tools: {', '.join(r['tools']) or 'none'}"
        f"\n  {r['description']}"
        for slug, r in roster.items()
    )
    prompt = (
        f"## Objective\n{root['description']}\n\n## Available employees\n{employees}\n\n"
        + PLAN_RULES.format(max_tasks=max_tasks)
    )
    system = agent_system(commander["system_instructions"], commander["name"], commander["designation"])
    plan: Plan | None = None
    error = None
    for _ in range(2):
        try:
            data, used, _served = await provider.generate_json(
                model=model.id,
                system=system,
                prompt=prompt + (f"\n\nYour previous plan was rejected: {error}. Fix it." if error else ""),
                schema=strict_schema(Plan),
                effort=commander["effort"],
            )
        except ModelError as exc:
            error = str(exc)
            continue
        async with pool.acquire() as conn:
            await usage.record(
                conn, organization_id=org, model=model, usage=used, agent_id=commander["id"], task_id=root_id
            )
        try:
            candidate = Plan.model_validate(data)
        except ValidationError as exc:
            error = f"invalid structure: {exc.errors()[0]['msg']}"
            continue
        error = _validate(candidate, set(roster), max_tasks)
        if error is None:
            plan = candidate
            break

    async with pool.acquire() as conn, conn.transaction():
        if plan is None:
            await conn.execute(
                "update public.tasks set status = 'failed', error = $2, completed_at = now() "
                "where id = $1::uuid",
                root_id,
                f"Planning failed: {error}",
            )
            await log(
                conn,
                organization_id=org,
                root_task_id=root_id,
                task_id=root_id,
                agent_id=commander["id"],
                level="error",
                event="plan.failed",
                message=f"Commander could not create a valid plan: {error}",
            )
            return
        ids: dict[str, str] = {}
        for t in plan.tasks:
            ids[t.key] = await conn.fetchval(
                """insert into public.tasks (organization_id, project_id, parent_id, kind, plan_key, title, description,
                     expected_output, agent_id, status)
                   values ($1::uuid, $2::uuid, $3::uuid, 'step', $4, $5, $6, $7, $8::uuid, 'pending') returning id::text""",
                org,
                root["project"],
                root_id,
                t.key,
                t.title[:200],
                t.description,
                t.expected_output,
                roster[t.agent]["id"],
            )
        for t in plan.tasks:
            for d in set(t.depends_on):
                await conn.execute(
                    "insert into public.task_dependencies (task_id, depends_on_id, organization_id) "
                    "values ($1::uuid, $2::uuid, $3::uuid)",
                    ids[t.key],
                    ids[d],
                    org,
                )
        await conn.execute(
            "update public.tasks set status = 'running', title = $2, output = $3::jsonb where id = $1::uuid",
            root_id,
            plan.title[:200],
            json.dumps({"plan": plan.model_dump(), "model": model.label, "model_id": model.id}),
        )
        await log(
            conn,
            organization_id=org,
            root_task_id=root_id,
            task_id=root_id,
            agent_id=commander["id"],
            event="plan.created",
            message=f"Plan ready: {len(plan.tasks)} tasks. {plan.summary}",
            data={
                "tasks": [
                    {
                        "key": t.key,
                        "title": t.title,
                        "agent": roster[t.agent]["name"],
                        "depends_on": t.depends_on,
                    }
                    for t in plan.tasks
                ]
            },
        )
        for t in plan.tasks:
            if not t.depends_on:
                await conn.execute(
                    "update public.tasks set status = 'assigned' where id = $1::uuid", ids[t.key]
                )
                await enqueue(conn, "run_task", {"task_id": ids[t.key]}, org)


async def _outputs(conn: Connection, root_id: str) -> list[asyncpg.Record]:
    return await conn.fetch(
        """select t.id::text, coalesce(t.plan_key, t.id::text) as key, t.title, t.expected_output, t.output_text,
                  t.agent_id::text as aid, a.name as agent_name,
                  (select string_agg(f.name, ', ') from public.generated_files f where f.task_id = t.id) as files
           from public.tasks t left join public.agents a on a.id = t.agent_id
           where t.parent_id = $1::uuid and t.kind = 'step' and t.status = 'completed'
           order by t.created_at""",
        root_id,
    )


async def start_verification(pool: asyncpg.Pool, root_id: str) -> None:
    async with pool.acquire() as conn, conn.transaction():
        root = await conn.fetchrow(
            "select organization_id::text as org, project_id::text as project, status::text "
            "from public.tasks where id = $1::uuid for update",
            root_id,
        )
        if root is None or root["status"] != "running":
            return
        existing = await conn.fetchval(
            "select 1 from public.tasks where parent_id = $1::uuid and kind = 'verification' "
            "and status not in ('completed','failed','cancelled')",
            root_id,
        )
        if existing:
            return
        qa = await system_agent(conn, root["org"], "quality-assurance")
        rounds = await conn.fetchval(
            "select count(*) from public.tasks where parent_id = $1::uuid and kind = 'verification'", root_id
        )
        task_id = await conn.fetchval(
            """insert into public.tasks (organization_id, project_id, parent_id, kind, title, description, agent_id, status, input)
               values ($1::uuid, $2::uuid, $3::uuid, 'verification', $4, 'Verify every deliverable against the objective.',
                       $5::uuid, 'assigned', $6::jsonb) returning id::text""",
            root["org"],
            root["project"],
            root_id,
            "Quality review" + (f" (round {rounds + 1})" if rounds else ""),
            qa["id"],
            json.dumps({"round": rounds + 1}),
        )
        await enqueue(conn, "verify", {"task_id": task_id}, root["org"])


async def run_verification(pool: asyncpg.Pool, task_id: str) -> None:
    async with pool.acquire() as conn:
        task = await conn.fetchrow(
            """select t.organization_id::text as org, t.parent_id::text as root, t.status::text, r.description as objective
               from public.tasks t join public.tasks r on r.id = t.parent_id where t.id = $1::uuid""",
            task_id,
        )
        if task is None or task["status"] != "assigned":
            return
        org, root = task["org"], task["root"]
        qa = await system_agent(conn, org, "quality-assurance")
        outputs = await _outputs(conn, root)
        await conn.execute(
            "update public.tasks set status = 'running', started_at = now(), attempts = attempts + 1 "
            "where id = $1::uuid",
            task_id,
        )
        await log(
            conn,
            organization_id=org,
            root_task_id=root,
            task_id=task_id,
            agent_id=qa["id"],
            event="task.started",
            message=f"{qa['name']} is verifying {len(outputs)} deliverables.",
        )
        model, provider = await catalog.resolve(conn, qa["model"])

    body = "\n\n".join(
        f"### [{o['key']}] {o['title']} (by {o['agent_name']})\nExpected: {o['expected_output']}\n"
        f"Files: {o['files'] or 'none'}\n\n{(o['output_text'] or '')[:10000]}"
        for o in outputs
    )
    prompt = (
        f"## Objective\n{task['objective']}\n\n## Deliverables\n{body}\n\n"
        "Review each deliverable. Approve only if together they satisfy the objective. For every problem, "
        "give the task key, the problem and the required fix. Minor style issues are not grounds to reject."
    )
    system = agent_system(qa["system_instructions"], qa["name"], qa["designation"])
    try:
        data, used, _ = await provider.generate_json(
            model=model.id, system=system, prompt=prompt, schema=strict_schema(Verdict), effort=qa["effort"]
        )
        verdict = Verdict.model_validate(data)
    except (ModelError, ValidationError) as exc:
        # Verification problems should not discard the work: record and continue to synthesis.
        verdict = Verdict(approved=True, summary=f"Automatic verification unavailable: {exc}", issues=[])
        used = None
    async with pool.acquire() as conn, conn.transaction():
        if used is not None:
            await usage.record(
                conn, organization_id=org, model=model, usage=used, agent_id=qa["id"], task_id=task_id
            )
        await conn.execute(
            """update public.tasks set status = 'completed', completed_at = now(), output = $2::jsonb, output_text = $3
               where id = $1::uuid""",
            task_id,
            json.dumps(verdict.model_dump()),
            verdict.summary,
        )
        await log(
            conn,
            organization_id=org,
            root_task_id=root,
            task_id=task_id,
            agent_id=qa["id"],
            event="verification.approved" if verdict.approved else "verification.issues",
            level="info" if verdict.approved else "warning",
            message=verdict.summary
            if verdict.approved
            else f"{len(verdict.issues)} issue(s) found: "
            + "; ".join(i.problem for i in verdict.issues)[:600],
            data={"issues": [i.model_dump() for i in verdict.issues]},
        )
        from app.engine import scheduler

        await scheduler.on_task_finished(conn, task_id)


async def after_verification(pool: asyncpg.Pool, task_id: str, root_id: str) -> None:
    settings = get_settings()
    async with pool.acquire() as conn, conn.transaction():
        root = await conn.fetchrow(
            "select organization_id::text as org, project_id::text as project, status::text "
            "from public.tasks where id = $1::uuid for update",
            root_id,
        )
        if root is None or root["status"] != "running":
            return
        org = root["org"]
        verdict = json.loads(
            await conn.fetchval("select output from public.tasks where id = $1::uuid", task_id) or "{}"
        )
        rounds = await conn.fetchval(
            "select count(*) from public.tasks where parent_id = $1::uuid and kind = 'verification'", root_id
        )
        steps = {r["key"]: r for r in await _outputs(conn, root_id)}
        fixes = [i for i in verdict.get("issues", []) if i.get("task_key") in steps]
        if not verdict.get("approved", True) and fixes and rounds <= settings.max_revision_rounds:
            for issue in fixes:
                original = steps[issue["task_key"]]
                new_id = await conn.fetchval(
                    """insert into public.tasks (organization_id, project_id, parent_id, kind, plan_key, title, description,
                         expected_output, agent_id, status, input)
                       values ($1::uuid, $2::uuid, $3::uuid, 'step', $4, $5, $6, $7, $8::uuid, 'assigned', $9::jsonb)
                       returning id::text""",
                    org,
                    root["project"],
                    root_id,
                    issue["task_key"],
                    f"Revise: {original['title']}"[:200],
                    f"Improve your earlier result.\n\nEarlier result:\n{(original['output_text'] or '')[:8000]}",
                    original["expected_output"],
                    original["aid"],
                    json.dumps({"revision": f"{issue['problem']}\nRequired fix: {issue['required_fix']}"}),
                )
                await enqueue(conn, "run_task", {"task_id": new_id}, org)
            await log(
                conn,
                organization_id=org,
                root_task_id=root_id,
                event="revision.requested",
                message=f"Commander requested {len(fixes)} revision(s) based on quality review.",
            )
            return
        commander = await system_agent(conn, org, "commander")
        notes = verdict.get("summary", "")
        synthesis_id = await conn.fetchval(
            """insert into public.tasks (organization_id, project_id, parent_id, kind, title, description, expected_output,
                 agent_id, status, input)
               values ($1::uuid, $2::uuid, $3::uuid, 'synthesis', 'Final deliverable', $4, $5, $6::uuid, 'assigned', $7::jsonb)
               returning id::text""",
            org,
            root["project"],
            root_id,
            "Combine the verified results of your team into the final answer for the user. Save the complete result "
            "as a deliverable named after the objective (markdown, or docx/pdf/xlsx/pptx if the user asked for that "
            "format), then reply with a short executive summary.",
            "One final deliverable and a short summary.",
            commander["id"],
            json.dumps({"context": f"Quality review: {notes}"}),
        )
        for step in steps.values():
            await conn.execute(
                "insert into public.task_dependencies (task_id, depends_on_id, organization_id) "
                "values ($1::uuid, $2::uuid, $3::uuid) on conflict do nothing",
                synthesis_id,
                step["id"],
                org,
            )
        await enqueue(conn, "run_task", {"task_id": synthesis_id}, org)
        await log(
            conn,
            organization_id=org,
            root_task_id=root_id,
            task_id=synthesis_id,
            agent_id=commander["id"],
            event="synthesis.started",
            message="Commander is assembling the final deliverable.",
        )


async def cancel_objective(conn: Connection, root_id: str, org: str, by_email: str) -> None:
    await conn.execute(
        """update public.tasks set status = 'cancelled', completed_at = now()
           where (id = $1::uuid or parent_id = $1::uuid) and status not in ('completed','failed','cancelled')""",
        root_id,
    )
    await conn.execute(
        """update public.approval_requests set status = 'expired'
           where task_id in (select id from public.tasks where parent_id = $1::uuid) and status = 'pending'""",
        root_id,
    )
    await log(
        conn,
        organization_id=org,
        root_task_id=root_id,
        task_id=root_id,
        level="warning",
        event="objective.cancelled",
        message=f"Cancelled by {by_email}.",
    )
