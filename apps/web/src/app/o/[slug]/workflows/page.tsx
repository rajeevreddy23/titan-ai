import type { Metadata } from "next";
import Link from "next/link";
import { CalendarClock, Workflow } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/titan/status";
import { api } from "@/lib/api";
import { getOrg } from "@/lib/org";
import { relativeTime } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { NewWorkflowButton, TemplateButton } from "./list-actions";
import type { WorkflowSummary, WorkflowTemplate } from "./types";

export const metadata: Metadata = { title: "Workflow Studio" };

export default async function WorkflowsPage({ params }: PageProps<"/o/[slug]/workflows">) {
  const { slug } = await params;
  const [org, workflows, templates] = await Promise.all([
    getOrg(slug),
    api<WorkflowSummary[]>(`/organizations/${encodeURIComponent(slug)}/workflows`),
    api<WorkflowTemplate[]>("/workflow-templates"),
  ]);
  const canEdit = atLeast(org.organization.role, "manager");

  return (
    <>
      <PageHeader
        title="Workflow Studio"
        description="Reusable multi-agent workflows: connect employees, research, data, documents, API calls, conditions and approval gates on a canvas."
        actions={canEdit ? <NewWorkflowButton slug={slug} /> : null}
      />
      <Card className="mb-8">
        {workflows.length === 0 ? (
          <EmptyState icon={Workflow} title="No workflows yet">
            Start from a template below or build one from scratch.
          </EmptyState>
        ) : (
          <ul className="divide-y divide-line">
            {workflows.map((w) => (
              <li key={w.id}>
                <Link href={`/o/${slug}/workflows/${w.id}`} className="flex flex-wrap items-center gap-4 px-5 py-4 hover:bg-surface-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <p className="truncate font-medium">{w.name}</p>
                      <Badge tone={w.status === "active" ? "success" : "neutral"}>{w.status}</Badge>
                    </div>
                    <p className="mt-0.5 truncate text-[12.5px] text-muted">{w.description || "No description"}</p>
                  </div>
                  {w.schedule_cron ? (
                    <span className="flex items-center gap-1.5 text-[12px] text-muted">
                      <CalendarClock className="size-3.5" />
                      <code>{w.schedule_cron}</code> {w.schedule_timezone}
                    </span>
                  ) : null}
                  <span className="text-[12px] text-subtle">
                    {w.node_count} nodes · {w.run_count} runs · last run {relativeTime(w.last_run_at)}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <h2 className="mb-3 text-[12px] font-semibold uppercase tracking-wider text-subtle">Templates</h2>
      <div className="grid gap-4 md:grid-cols-3">
        {templates.map((t) => (
          <Card key={t.slug} className="flex flex-col p-5">
            <p className="font-medium">{t.name}</p>
            <p className="mt-1 flex-1 text-[13px] text-muted">{t.description}</p>
            <p className="mt-3 text-[12px] text-subtle">
              {t.nodes.length} nodes{t.schedule_cron ? ` · scheduled ${t.schedule_cron}` : ""}
            </p>
            {canEdit ? (
              <div className="mt-3">
                <TemplateButton slug={slug} template={t.slug} />
              </div>
            ) : null}
          </Card>
        ))}
      </div>
    </>
  );
}
