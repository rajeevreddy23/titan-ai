import type { Metadata } from "next";
import Link from "next/link";
import { FileText, ShieldAlert, Terminal } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState, ProgressBar, StatusBadge } from "@/components/titan/status";
import { api } from "@/lib/api";
import { getOrg } from "@/lib/org";
import { type Approval, type FileInfo, type Objective, type Project, relativeTime } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { Composer } from "./composer";

export const metadata: Metadata = { title: "Command Center" };

export default async function CommandCenter({ params }: PageProps<"/o/[slug]/command-center">) {
  const { slug } = await params;
  const base = `/organizations/${encodeURIComponent(slug)}`;
  const [org, objectives, projects, approvals, files] = await Promise.all([
    getOrg(slug),
    api<Objective[]>(`${base}/objectives?limit=12`),
    api<Project[]>(`${base}/projects`),
    api<Approval[]>(`${base}/approvals?status=pending`),
    api<FileInfo[]>(`${base}/files`),
  ]);
  const role = org.organization.role;

  return (
    <>
      <PageHeader
        eyebrow={<Badge tone="violet">TITAN Commander</Badge>}
        title="Command Center"
        description="Describe an outcome. Commander plans the work, assigns it to your AI employees, runs independent tasks in parallel and asks you before anything high impact."
      />
      <Composer slug={slug} projects={projects} canRun={atLeast(role, "employee")} />

      <div className="mt-8 grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Recent objectives" description="Progress counts finished tasks; nothing is estimated." />
          {objectives.length === 0 ? (
            <EmptyState icon={Terminal} title="No objectives yet">
              Your first objective appears here with its plan, live progress and deliverables.
            </EmptyState>
          ) : (
            <ul className="divide-y divide-line">
              {objectives.map((o) => (
                <li key={o.id}>
                  <Link href={`/o/${slug}/command-center/${o.id}`} className="block px-5 py-3.5 transition-colors hover:bg-surface-2">
                    <div className="flex items-start justify-between gap-3">
                      <p className="line-clamp-1 text-sm font-medium">{o.title}</p>
                      <StatusBadge status={o.status} />
                    </div>
                    <div className="mt-2 flex items-center gap-4">
                      <div className="flex-1">
                        <ProgressBar done={o.done_count} total={o.subtask_count} />
                      </div>
                      <span className="text-[11px] text-subtle">{relativeTime(o.created_at)}</span>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader
              title="Pending approvals"
              action={
                <Link href={`/o/${slug}/approvals`} className="text-[12px] text-accent hover:underline">
                  View all
                </Link>
              }
            />
            {approvals.length === 0 ? (
              <p className="px-5 py-6 text-[13px] text-muted">Nothing is waiting for a decision.</p>
            ) : (
              <ul className="divide-y divide-line">
                {approvals.slice(0, 5).map((a) => (
                  <li key={a.id} className="flex gap-3 px-5 py-3">
                    <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warning" />
                    <Link href={`/o/${slug}/approvals`} className="text-[13px] hover:text-accent">
                      <span className="font-medium">{a.agent_name}</span> wants to {a.summary}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card>
            <CardHeader
              title="Recent deliverables"
              action={
                <Link href={`/o/${slug}/deliverables`} className="text-[12px] text-accent hover:underline">
                  View all
                </Link>
              }
            />
            {files.length === 0 ? (
              <p className="px-5 py-6 text-[13px] text-muted">Files your AI employees produce appear here.</p>
            ) : (
              <ul className="divide-y divide-line">
                {files.slice(0, 5).map((f) => (
                  <li key={f.id}>
                    <a
                      href={`/api/titan/organizations/${slug}/files/${f.id}/download`}
                      className="flex items-center gap-3 px-5 py-2.5 text-[13px] hover:bg-surface-2"
                    >
                      <FileText className="size-4 shrink-0 text-subtle" />
                      <span className="truncate">{f.name}</span>
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
