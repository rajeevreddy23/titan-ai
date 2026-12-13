import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, ArrowRight, Download, FileText, ShieldAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { AgentAvatar, ProgressBar, StatusBadge } from "@/components/titan/status";
import { ApprovalButtons } from "@/components/titan/approval-buttons";
import { Markdown } from "@/components/titan/markdown";
import { ReadAloud } from "@/components/titan/read-aloud";
import { apiOrNotFound } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { getOrg } from "@/lib/org";
import {
  ACCESS_LABELS,
  TERMINAL_STATUSES,
  formatBytes,
  formatDuration,
  formatTokens,
  type ObjectiveDetail,
  type ObjectiveTask,
} from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { CancelButton } from "./cancel-button";
import { LiveLog } from "./live";

export const metadata: Metadata = { title: "Objective" };

/** Group tasks into columns by dependency depth so parallel work sits side by side. */
function layers(tasks: ObjectiveTask[]): ObjectiveTask[][] {
  const byId = new Map(tasks.map((t) => [t.id, t]));
  const depth = new Map<string, number>();
  const visit = (t: ObjectiveTask, seen: Set<string>): number => {
    if (depth.has(t.id)) return depth.get(t.id)!;
    if (seen.has(t.id)) return 0;
    seen.add(t.id);
    const d = Math.max(-1, ...t.depends_on.map((id) => (byId.get(id) ? visit(byId.get(id)!, seen) : -1))) + 1;
    depth.set(t.id, d);
    return d;
  };
  tasks.forEach((t) => visit(t, new Set()));
  const out: ObjectiveTask[][] = [];
  for (const t of tasks) (out[depth.get(t.id) ?? 0] ??= []).push(t);
  return out.filter(Boolean);
}

function seconds(t: ObjectiveTask) {
  if (!t.started_at) return null;
  const end = t.completed_at ? new Date(t.completed_at) : new Date();
  return (end.getTime() - new Date(t.started_at).getTime()) / 1000;
}

export default async function ObjectivePage({ params }: PageProps<"/o/[slug]/command-center/[id]">) {
  const { slug, id } = await params;
  const [org, o] = await Promise.all([
    getOrg(slug),
    apiOrNotFound<ObjectiveDetail>(`/organizations/${encodeURIComponent(slug)}/objectives/${encodeURIComponent(id)}`),
  ]);
  const role = org.organization.role;
  const active = !TERMINAL_STATUSES.includes(o.status);
  const steps = o.tasks.filter((t) => t.kind === "step" || t.kind === "workflow_node");
  const review = o.tasks.filter((t) => t.kind === "verification" || t.kind === "synthesis");
  const finished = o.tasks.filter((t) => TERMINAL_STATUSES.includes(t.status)).length;
  const pending = o.approvals.filter((a) => a.status === "pending");

  return (
    <>
      <Link href={`/o/${slug}/command-center`} className="mb-4 inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-fg">
        <ArrowLeft className="size-3.5" /> Command Center
      </Link>
      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <StatusBadge status={o.status} />
            {o.project_name ? <Badge>{o.project_name}</Badge> : null}
            {o.model_id === "titan-demo" ? <Badge tone="warning">Demo mode: no AI provider key configured</Badge> : null}
          </div>
          <h1 className="text-xl font-semibold tracking-tight">{o.title}</h1>
          <p className="mt-1 text-[13px] text-muted">
            Started by {o.created_by_email ?? "a deleted user"} · {formatDateTime(o.created_at)} · {formatTokens(o.tokens)} tokens
          </p>
        </div>
        {active && atLeast(role, "employee") ? <CancelButton slug={slug} id={o.id} /> : null}
      </div>

      {o.prompt !== o.title ? (
        <Card className="mb-6 px-5 py-4 text-[13.5px] whitespace-pre-wrap text-muted">{o.prompt}</Card>
      ) : null}

      {pending.length > 0 ? (
        <Card className="mb-6 border-warning/30">
          <CardHeader title="Waiting for your approval" description="These actions will not run until a manager approves them." />
          <ul className="divide-y divide-line">
            {pending.map((a) => (
              <li key={a.id} className="grid gap-3 px-5 py-4 md:grid-cols-[1fr_280px]">
                <div className="flex gap-3">
                  <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warning" />
                  <div className="min-w-0">
                    <p className="text-[13.5px]">
                      <span className="font-medium">{a.agent_name}</span> wants to {a.summary}
                    </p>
                    <p className="mt-1 text-[12px] text-subtle">
                      Tool <code>{a.tool_name}</code> · {ACCESS_LABELS[a.access]}
                    </p>
                    <pre className="mt-2 max-h-40 overflow-auto rounded-md bg-canvas p-2 font-mono text-[11.5px] text-muted">
                      {JSON.stringify(a.tool_input, null, 2)}
                    </pre>
                  </div>
                </div>
                <ApprovalButtons slug={slug} id={a.id} canDecide={atLeast(role, "manager")} />
              </li>
            ))}
          </ul>
        </Card>
      ) : null}

      <Card className="mb-6">
        <CardHeader
          title="Execution plan"
          description={o.plan?.summary ?? (o.status === "planning" || o.status === "pending" ? "Commander is planning…" : undefined)}
        />
        <div className="px-5 pt-4">
          <ProgressBar done={finished} total={o.tasks.length} />
        </div>
        {steps.length === 0 ? (
          <p className="px-5 py-6 text-[13px] text-muted">
            {o.status === "failed" ? o.error : "Tasks appear here as soon as the plan is ready."}
          </p>
        ) : (
          <div className="flex gap-3 overflow-x-auto p-5">
            {[...layers(steps), ...(review.length ? [review] : [])].map((column, ci, all) => (
              <div key={ci} className="flex items-center gap-3">
                <div className="flex w-64 shrink-0 flex-col gap-3">
                  {column.map((t) => (
                    <details key={t.id} className="group rounded-lg border border-line bg-surface-2 open:border-line-strong">
                      <summary className="cursor-pointer list-none p-3">
                        <div className="flex items-center gap-2">
                          <AgentAvatar department={t.department} size="sm" />
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-[12.5px] font-medium">{t.title}</p>
                            <p className="truncate text-[11px] text-subtle">{t.agent_name ?? "Unassigned"}</p>
                          </div>
                        </div>
                        <div className="mt-2.5 flex items-center justify-between">
                          <StatusBadge status={t.status} />
                          <span className="text-[11px] tabular-nums text-subtle">
                            {formatDuration(seconds(t))} · {formatTokens(t.tokens_used)} tok
                            {t.attempts > 1 ? ` · try ${t.attempts}` : ""}
                          </span>
                        </div>
                      </summary>
                      <div className="space-y-2 border-t border-line p-3 text-[12px]">
                        <p className="text-muted">{t.description}</p>
                        {t.error ? <p className="text-danger">{t.error}</p> : null}
                        {t.output_text ? (
                          <div className="max-h-64 overflow-auto rounded-md bg-canvas p-2">
                            <Markdown text={t.output_text} className="space-y-2 text-[12px] leading-relaxed" />
                          </div>
                        ) : null}
                      </div>
                    </details>
                  ))}
                </div>
                {ci < all.length - 1 ? <ArrowRight className="size-4 shrink-0 text-subtle" /> : null}
              </div>
            ))}
          </div>
        )}
      </Card>

      <div className="grid gap-6 lg:grid-cols-5">
        <div className="space-y-6 lg:col-span-3">
          <Card>
            <CardHeader
              title="Final deliverable"
              action={o.status === "completed" && o.output_text ? <ReadAloud text={o.output_text} /> : null}
            />
            <div className="px-5 py-4">
              {o.status === "completed" && o.output_text ? (
                <Markdown text={o.output_text} />
              ) : o.status === "failed" ? (
                <p className="text-[13px] text-danger">{o.error ?? "The objective failed."}</p>
              ) : o.status === "cancelled" ? (
                <p className="text-[13px] text-muted">This objective was cancelled.</p>
              ) : (
                <p className="text-[13px] text-muted">Commander writes the final result after QA verifies the work.</p>
              )}
            </div>
          </Card>
          {o.files.length > 0 ? (
            <Card>
              <CardHeader title="Files" />
              <ul className="divide-y divide-line">
                {o.files.map((f) => (
                  <li key={f.id} className="flex items-center gap-3 px-5 py-3">
                    <FileText className="size-4 shrink-0 text-subtle" />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13px] font-medium">{f.name}</p>
                      <p className="text-[11px] text-subtle">
                        {f.agent_name} · {formatBytes(f.size_bytes)}
                      </p>
                    </div>
                    <a
                      href={`/api/titan/organizations/${slug}/files/${f.id}/download`}
                      className="rounded-md p-1.5 text-muted hover:bg-surface-3 hover:text-fg"
                      aria-label={`Download ${f.name}`}
                    >
                      <Download className="size-4" />
                    </a>
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}
        </div>
        <Card className="lg:col-span-2">
          <LiveLog slug={slug} id={o.id} initial={o.logs} active={active} />
        </Card>
      </div>
    </>
  );
}
