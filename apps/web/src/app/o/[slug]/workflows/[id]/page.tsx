import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { Card, CardHeader } from "@/components/ui/card";
import { StatusBadge } from "@/components/titan/status";
import { api, apiOrNotFound } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { getOrg } from "@/lib/org";
import type { Agent } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import type { WorkflowDetail } from "../types";
import { WorkflowEditor } from "./editor";

export const metadata: Metadata = { title: "Workflow" };

export default async function WorkflowPage({ params }: PageProps<"/o/[slug]/workflows/[id]">) {
  const { slug, id } = await params;
  const base = `/organizations/${encodeURIComponent(slug)}`;
  const [org, workflow, agents] = await Promise.all([
    getOrg(slug),
    apiOrNotFound<WorkflowDetail>(`${base}/workflows/${encodeURIComponent(id)}`),
    api<Agent[]>(`${base}/agents`),
  ]);
  const role = org.organization.role;

  return (
    <>
      <Link href={`/o/${slug}/workflows`} className="mb-4 inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-fg">
        <ArrowLeft className="size-3.5" /> Workflow Studio
      </Link>
      <WorkflowEditor
        key={workflow.updated_at}
        slug={slug}
        workflow={workflow}
        agents={agents.filter((a) => !a.is_system)}
        canEdit={atLeast(role, "manager")}
        canRun={atLeast(role, "employee")}
      />
      <Card className="mt-6">
        <CardHeader title="Run history" description="Each run opens with its live plan, logs, approvals and outputs." />
        {workflow.runs.length === 0 ? (
          <p className="px-5 py-6 text-[13px] text-muted">This workflow has not run yet.</p>
        ) : (
          <ul className="divide-y divide-line">
            {workflow.runs.map((r) => (
              <li key={r.id}>
                <Link href={r.root_id ? `/o/${slug}/command-center/${r.root_id}` : "#"} className="flex flex-wrap items-center gap-3 px-5 py-3 text-[13px] hover:bg-surface-2">
                  {r.status ? <StatusBadge status={r.status} /> : null}
                  <span className="flex-1">
                    {r.trigger === "schedule" ? "Scheduled run" : `Run by ${r.created_by_email ?? "a deleted user"}`}
                    {r.error ? <span className="ml-2 text-danger">{r.error}</span> : null}
                  </span>
                  <span className="text-subtle">{formatDateTime(r.created_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
