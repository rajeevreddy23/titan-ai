import type { Metadata } from "next";
import Link from "next/link";
import { ListChecks } from "lucide-react";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState, StatusBadge } from "@/components/titan/status";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDuration, formatTokens, relativeTime, type TaskRow, type TaskStatus } from "@/lib/titan";

export const metadata: Metadata = { title: "Task Manager" };

const FILTERS: { value: TaskStatus | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "running", label: "Running" },
  { value: "waiting_for_approval", label: "Needs approval" },
  { value: "pending", label: "Pending" },
  { value: "completed", label: "Completed" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
];

function duration(t: TaskRow) {
  if (!t.started_at) return null;
  return ((t.completed_at ? new Date(t.completed_at) : new Date()).getTime() - new Date(t.started_at).getTime()) / 1000;
}

export default async function TasksPage({ params, searchParams }: PageProps<"/o/[slug]/tasks">) {
  const { slug } = await params;
  const status = (await searchParams).status;
  const filter = typeof status === "string" && FILTERS.some((f) => f.value === status) ? status : "all";
  const tasks = await api<TaskRow[]>(
    `/organizations/${encodeURIComponent(slug)}/tasks?limit=300${filter !== "all" ? `&status=${filter}` : ""}`,
  );

  return (
    <>
      <PageHeader title="Task Manager" description="Every task your AI employees run. Open one to see its plan, output, logs and errors." />
      <div className="mb-4 flex flex-wrap gap-1.5">
        {FILTERS.map((f) => (
          <Link
            key={f.value}
            href={f.value === "all" ? `/o/${slug}/tasks` : `/o/${slug}/tasks?status=${f.value}`}
            className={cn(
              "rounded-full border px-3 py-1 text-[12.5px] transition-colors",
              filter === f.value ? "border-accent/40 bg-accent/10 text-fg" : "border-line text-muted hover:text-fg",
            )}
          >
            {f.label}
          </Link>
        ))}
      </div>
      <Card className="overflow-hidden">
        {tasks.length === 0 ? (
          <EmptyState icon={ListChecks} title="No tasks match">
            Tasks are created when Commander plans an objective or a workflow runs.
          </EmptyState>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead className="border-b border-line text-left text-[11.5px] uppercase tracking-wide text-subtle">
                <tr>
                  <th className="px-5 py-3 font-medium">Task</th>
                  <th className="px-3 py-3 font-medium">Employee</th>
                  <th className="px-3 py-3 font-medium">Status</th>
                  <th className="px-3 py-3 text-right font-medium">Time</th>
                  <th className="px-3 py-3 text-right font-medium">Tokens</th>
                  <th className="px-5 py-3 text-right font-medium">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {tasks.map((t) => (
                  <tr key={t.id} className="hover:bg-surface-2">
                    <td className="max-w-md px-5 py-3">
                      <Link href={t.root_id ? `/o/${slug}/command-center/${t.root_id}` : "#"} className="font-medium hover:text-accent">
                        {t.title}
                      </Link>
                      {t.objective_title ? <p className="truncate text-[12px] text-subtle">{t.objective_title}</p> : null}
                      {t.error ? <p className="truncate text-[12px] text-danger">{t.error}</p> : null}
                    </td>
                    <td className="px-3 py-3 text-muted">{t.agent_name ?? "—"}</td>
                    <td className="px-3 py-3">
                      <StatusBadge status={t.status} />
                      {t.attempts > 1 ? <span className="ml-1.5 text-[11px] text-subtle">×{t.attempts}</span> : null}
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums text-muted">{formatDuration(duration(t))}</td>
                    <td className="px-3 py-3 text-right tabular-nums text-muted">{formatTokens(t.tokens_used)}</td>
                    <td className="px-5 py-3 text-right text-muted">{relativeTime(t.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
