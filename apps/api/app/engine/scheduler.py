"""Decides what runs next when a task finishes: dependents, verification, synthesis, completion."""

from app.db import Connection
from app.engine.common import TERMINAL, enqueue, log, notify


async def on_task_finished(conn: Connection, task_id: str) -> None:
    task = await conn.fetchrow(
        """select id::text, organization_id::text as org, parent_id::text as root, kind::text, status::text,
                  workflow_run_id::text as run from public.tasks where id = $1::uuid""",
        task_id,
    )
    if task is None or task["root"] is None:
        return
    org, root = task["org"], task["root"]
    # Serialize completions within one objective: parallel tasks finishing at the same
    # moment would otherwise each miss the other's uncommitted status and stall the graph.
    # NO KEY UPDATE, not UPDATE: log inserts in this transaction already hold KEY SHARE on
    # the root through their foreign key, and FOR UPDATE would deadlock against a sibling.
    await conn.execute("select 1 from public.tasks where id = $1::uuid for no key update", root)

    if task["run"]:
        from app.engine import workflows  # workflow runs have their own successor logic

        await workflows.on_node_finished(conn, task_id)
        return

    if task["status"] == "completed":
        if task["kind"] == "synthesis":
            await _complete_root(conn, org, root, task_id)
            return
        if task["kind"] == "verification":
            await enqueue(conn, "after_verification", {"task_id": task_id, "root_id": root}, org)
            return
        # Start dependents whose dependencies have all completed.
        ready = await conn.fetch(
            """
            select t.id::text from public.tasks t
            join public.task_dependencies d on d.task_id = t.id
            where d.depends_on_id = $1::uuid and t.status = 'pending'
              and not exists (
                select 1 from public.task_dependencies d2 join public.tasks p on p.id = d2.depends_on_id
                where d2.task_id = t.id and p.status <> 'completed')
            """,
            task_id,
        )
        for r in ready:
            await conn.execute("update public.tasks set status = 'assigned' where id = $1::uuid", r[0])
            await enqueue(conn, "run_task", {"task_id": r[0]}, org)
            await log(
                conn,
                organization_id=org,
                root_task_id=root,
                task_id=r[0],
                event="handoff",
                message="Inputs are ready; work was handed off to the next employee.",
                data={"from_task": task_id},
            )
    elif task["status"] == "failed":
        # Cancel everything downstream of the failure.
        await conn.execute(
            """
            with recursive downstream as (
              select task_id from public.task_dependencies where depends_on_id = $1::uuid
              union select d.task_id from public.task_dependencies d join downstream ds on d.depends_on_id = ds.task_id
            )
            update public.tasks set status = 'cancelled', error = 'A task it depends on failed'
            where id in (select task_id from downstream) and status not in ('completed', 'failed', 'cancelled')
            """,
            task_id,
        )

    await _check_root(conn, org, root)


async def _check_root(conn: Connection, org: str, root: str) -> None:
    root_status = await conn.fetchval(
        "select status::text from public.tasks where id = $1::uuid for update", root
    )
    if root_status in TERMINAL:
        return
    counts = {
        r[0]: r[1]
        for r in await conn.fetch(
            "select status::text, count(*) from public.tasks where parent_id = $1::uuid group by status", root
        )
    }
    open_count = sum(v for k, v in counts.items() if k not in TERMINAL)
    if open_count:
        return
    if counts.get("failed"):
        failed = await conn.fetch(
            "select title, error from public.tasks where parent_id = $1::uuid and status = 'failed'", root
        )
        summary = "; ".join(f"{r['title']}: {r['error']}" for r in failed)
        await conn.execute(
            """update public.tasks set status = 'failed', completed_at = now(), error = $2 where id = $1::uuid""",
            root,
            f"Some tasks failed: {summary}"[:2000],
        )
        await log(
            conn,
            organization_id=org,
            root_task_id=root,
            task_id=root,
            level="error",
            event="objective.failed",
            message="The objective could not be completed. Completed work is kept.",
        )
        await notify(
            conn,
            organization_id=org,
            kind="objective",
            title="An objective failed",
            body=summary[:500],
            link=f"/command-center/{root}",
        )
        return
    state = await conn.fetchrow(
        """select bool_or(kind = 'synthesis') as has_synthesis,
                  max(created_at) filter (where kind = 'verification') as last_review,
                  max(completed_at) filter (where kind = 'step') as last_step
           from public.tasks where parent_id = $1::uuid""",
        root,
    )
    if state["has_synthesis"]:
        return
    if state["last_review"] is None or (state["last_step"] and state["last_step"] > state["last_review"]):
        await enqueue(conn, "start_verification", {"root_id": root}, org)


async def _complete_root(conn: Connection, org: str, root: str, synthesis_id: str) -> None:
    # Keep the plan stored on the objective and add the synthesis result next to it.
    await conn.execute(
        """update public.tasks r set status = 'completed', completed_at = now(),
                  output = coalesce(r.output, '{}'::jsonb) || jsonb_build_object('result', s.output),
                  output_text = s.output_text
           from public.tasks s
           where r.id = $1::uuid and s.id = $2::uuid and r.status not in ('cancelled', 'failed')""",
        root,
        synthesis_id,
    )
    title = await conn.fetchval("select title from public.tasks where id = $1::uuid", root)
    await log(
        conn,
        organization_id=org,
        root_task_id=root,
        task_id=root,
        event="objective.completed",
        message="Commander delivered the verified result.",
    )
    await notify(
        conn,
        organization_id=org,
        kind="objective",
        title=f"Completed: {title}",
        body="Your AI workforce finished this objective.",
        link=f"/command-center/{root}",
    )
