import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { AgentAvatar, StatusBadge } from "@/components/titan/status";
import { api, apiOrNotFound } from "@/lib/api";
import { getOrg } from "@/lib/org";
import { departmentLabel, formatTokens, relativeTime, type Agent, type AiModel, type TaskRow, type ToolInfo } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { StudioForm } from "../studio-form";
import { AgentActions } from "./agent-actions";

export const metadata: Metadata = { title: "AI employee" };

export default async function EmployeePage({ params }: PageProps<"/o/[slug]/employees/[id]">) {
  const { slug, id } = await params;
  const base = `/organizations/${encodeURIComponent(slug)}`;
  const [org, agent, models, tools, tasks] = await Promise.all([
    getOrg(slug),
    apiOrNotFound<Agent>(`${base}/agents/${encodeURIComponent(id)}`),
    api<AiModel[]>("/models"),
    api<ToolInfo[]>("/tools"),
    api<TaskRow[]>(`${base}/tasks?agent_id=${encodeURIComponent(id)}&limit=10`),
  ]);
  const canManage = atLeast(org.organization.role, "manager") && !agent.is_system;

  return (
    <>
      <Link href={`/o/${slug}/employees`} className="mb-4 inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-fg">
        <ArrowLeft className="size-3.5" /> AI Employees
      </Link>
      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-4">
          <AgentAvatar department={agent.department} size="lg" />
          <div>
            <h1 className="flex items-center gap-2 text-xl font-semibold tracking-tight">
              {agent.name}
              {agent.is_system ? <Badge tone="violet">System</Badge> : null}
              {!agent.is_active ? <Badge>Inactive</Badge> : null}
            </h1>
            <p className="text-[13px] text-muted">
              {agent.designation || "No designation"} · {departmentLabel(agent.department)}
            </p>
          </div>
        </div>
        {canManage ? <AgentActions slug={slug} id={agent.id} /> : null}
      </div>
      <div className="grid gap-6 xl:grid-cols-[1fr_320px]">
        <Card className="px-6">
          {agent.is_system ? (
            <p className="border-b border-line py-4 text-[13px] text-muted">
              System employees are managed by TITAN so every objective can be planned and verified.
            </p>
          ) : null}
          <StudioForm slug={slug} agent={agent} models={models} tools={tools} disabled={!canManage} />
        </Card>
        <Card className="h-fit">
          <div className="border-b border-line px-5 py-4">
            <h2 className="text-sm font-semibold">Recent tasks</h2>
            <p className="text-[12.5px] text-muted">
              {agent.completed_count} of {agent.task_count} completed
            </p>
          </div>
          {tasks.length === 0 ? (
            <p className="px-5 py-6 text-[13px] text-muted">No tasks yet.</p>
          ) : (
            <ul className="divide-y divide-line">
              {tasks.map((t) => (
                <li key={t.id} className="px-5 py-3">
                  <Link href={t.root_id ? `/o/${slug}/command-center/${t.root_id}` : "#"} className="block text-[13px] font-medium hover:text-accent">
                    {t.title}
                  </Link>
                  <div className="mt-1.5 flex items-center justify-between">
                    <StatusBadge status={t.status} />
                    <span className="text-[11px] text-subtle">
                      {formatTokens(t.tokens_used)} tok · {relativeTime(t.created_at)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
