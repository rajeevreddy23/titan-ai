import type { Metadata } from "next";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { ApprovalButtons } from "@/components/titan/approval-buttons";
import { EmptyState } from "@/components/titan/status";
import { api } from "@/lib/api";
import { getOrg } from "@/lib/org";
import { ACCESS_LABELS, relativeTime, type Approval } from "@/lib/titan";
import { atLeast } from "@/lib/types";

export const metadata: Metadata = { title: "Approvals" };

export default async function ApprovalsPage({ params }: PageProps<"/o/[slug]/approvals">) {
  const { slug } = await params;
  const [org, approvals] = await Promise.all([
    getOrg(slug),
    api<Approval[]>(`/organizations/${encodeURIComponent(slug)}/approvals?status=all`),
  ]);
  const canDecide = atLeast(org.organization.role, "manager");
  const pending = approvals.filter((a) => a.status === "pending");
  const decided = approvals.filter((a) => a.status !== "pending");

  return (
    <>
      <PageHeader title="Approvals" description="High-impact and permission-gated actions wait here until a manager, admin or owner decides." />
      <Card className="mb-6">
        {pending.length === 0 ? (
          <EmptyState icon={ShieldCheck} title="Nothing waiting">
            When an AI employee needs permission, the request shows here with exactly what it wants to do.
          </EmptyState>
        ) : (
          <ul className="divide-y divide-line">
            {pending.map((a) => (
              <li key={a.id} className="grid gap-4 px-5 py-4 md:grid-cols-[1fr_300px]">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={a.access === "high_impact" ? "danger" : "warning"}>{ACCESS_LABELS[a.access]}</Badge>
                    <span className="text-[12px] text-subtle">{relativeTime(a.created_at)}</span>
                  </div>
                  <p className="mt-2 text-[14px]">
                    <span className="font-medium">{a.agent_name}</span> wants to {a.summary}
                  </p>
                  {a.root_id ? (
                    <Link href={`/o/${slug}/command-center/${a.root_id}`} className="text-[12px] text-accent hover:underline">
                      {a.task_title}
                    </Link>
                  ) : null}
                  <pre className="mt-2 max-h-48 overflow-auto rounded-md bg-canvas p-2 font-mono text-[11.5px] text-muted">
                    {JSON.stringify(a.tool_input, null, 2)}
                  </pre>
                </div>
                <ApprovalButtons slug={slug} id={a.id} canDecide={canDecide} />
              </li>
            ))}
          </ul>
        )}
      </Card>
      {decided.length > 0 ? (
        <Card>
          <div className="border-b border-line px-5 py-3 text-sm font-semibold">History</div>
          <ul className="divide-y divide-line">
            {decided.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-[13px]">
                <Badge tone={a.status === "approved" ? "success" : "danger"}>{a.status}</Badge>
                <span className="min-w-0 flex-1 truncate">
                  {a.agent_name}: {a.summary}
                </span>
                <span className="text-[12px] text-subtle">
                  {a.decided_by_email} · {relativeTime(a.decided_at)}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </>
  );
}
