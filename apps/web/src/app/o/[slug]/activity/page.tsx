import type { Metadata } from "next";
import Link from "next/link";
import { Activity } from "lucide-react";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { AgentAvatar, EmptyState, StatusBadge } from "@/components/titan/status";
import { AutoRefresh } from "@/components/titan/auto-refresh";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatTokens, relativeTime, type ActivityAgent, type LogEntry } from "@/lib/titan";

export const metadata: Metadata = { title: "Live Activity" };

export default async function ActivityPage({ params }: PageProps<"/o/[slug]/activity">) {
  const { slug } = await params;
  const data = await api<{ agents: ActivityAgent[]; timeline: LogEntry[] }>(
    `/organizations/${encodeURIComponent(slug)}/activity?limit=150`,
  );
  const busy = data.agents.filter((a) => a.task_id).length;

  return (
    <>
      <PageHeader
        title="Live Activity"
        description="What every AI employee is doing right now. Everything here comes from real task states and logs."
        actions={<AutoRefresh seconds={4} />}
      />
      <div className="grid gap-6 xl:grid-cols-[1fr_420px]">
        <Card>
          <CardHeader title="Workforce" description={`${busy} of ${data.agents.length} active employees are working`} />
          {data.agents.length === 0 ? (
            <EmptyState icon={Activity} title="No active employees" />
          ) : (
            <ul className="grid gap-px bg-line sm:grid-cols-2">
              {data.agents.map((a) => (
                <li key={a.id} className="bg-surface p-4">
                  <div className="flex items-center gap-3">
                    <AgentAvatar department={a.department} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13.5px] font-medium">{a.name}</p>
                      <p className="truncate text-[12px] text-subtle">{a.designation}</p>
                    </div>
                    {a.task_status ? <StatusBadge status={a.task_status} /> : <span className="text-[11px] text-subtle">Idle</span>}
                  </div>
                  {a.task_id ? (
                    <div className="mt-3 space-y-1 rounded-lg bg-surface-2 p-3 text-[12px]">
                      <Link href={a.root_id ? `/o/${slug}/command-center/${a.root_id}` : "#"} className="block truncate font-medium text-fg hover:text-accent">
                        {a.task_title}
                      </Link>
                      {a.last_activity ? <p className="line-clamp-2 text-muted">{a.last_activity}</p> : null}
                      <p className="text-subtle">
                        {a.model} · {formatTokens(a.tokens_used)} tokens · {a.tool_calls} tool calls · started {relativeTime(a.started_at)}
                      </p>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card>
          <CardHeader title="Timeline" />
          <ol className="max-h-[70vh] overflow-y-auto px-5 py-3">
            {data.timeline.length === 0 ? <li className="py-4 text-[13px] text-muted">No activity yet.</li> : null}
            {data.timeline.map((e) => (
              <li key={e.id} className="relative border-l border-line py-2 pl-4">
                <span
                  className={cn(
                    "absolute -left-[4.5px] top-3.5 size-2 rounded-full",
                    e.level === "error" ? "bg-danger" : e.level === "warning" ? "bg-warning" : "bg-line-strong",
                  )}
                />
                <p className="text-[12.5px]">
                  {e.agent_name ? <span className="font-medium">{e.agent_name} </span> : null}
                  <span className="text-muted">{e.message}</span>
                </p>
                <p className="text-[11px] text-subtle">
                  {relativeTime(e.created_at)}
                  {e.root_id ? (
                    <>
                      {" · "}
                      <Link href={`/o/${slug}/command-center/${e.root_id}`} className="hover:text-accent">
                        open objective
                      </Link>
                    </>
                  ) : null}
                </p>
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </>
  );
}
