import type { Metadata } from "next";
import Link from "next/link";
import { Plus, Store, Users } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { buttonClass } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { AgentAvatar, EmptyState } from "@/components/titan/status";
import { api } from "@/lib/api";
import { getOrg } from "@/lib/org";
import { departmentLabel, type Agent, type AiModel } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { BootstrapButton } from "./bootstrap-button";

export const metadata: Metadata = { title: "AI Employees" };

export default async function EmployeesPage({ params }: PageProps<"/o/[slug]/employees">) {
  const { slug } = await params;
  const [org, agents, models] = await Promise.all([
    getOrg(slug),
    api<Agent[]>(`/organizations/${encodeURIComponent(slug)}/agents`),
    api<AiModel[]>("/models"),
  ]);
  const canManage = atLeast(org.organization.role, "manager");
  const modelLabel = (id: string) => models.find((m) => m.id === id)?.label ?? id;

  return (
    <>
      <PageHeader
        title="AI Employees"
        description="Each employee has a role, instructions, a model, allowed tools and limits. Tools beyond read-only need explicit permission."
        actions={
          canManage ? (
            <>
              <Link href={`/o/${slug}/marketplace`} className={buttonClass("secondary", "sm")}>
                <Store className="size-3.5" /> Marketplace
              </Link>
              <Link href={`/o/${slug}/employees/new`} className={buttonClass("primary", "sm")}>
                <Plus className="size-3.5" /> New employee
              </Link>
            </>
          ) : null
        }
      />
      {agents.length === 0 ? (
        <Card>
          <EmptyState icon={Users} title="Your workforce is empty">
            Hire from the marketplace, build a custom employee, or start with TITAN&apos;s starter team.
            {canManage ? (
              <div className="mt-4">
                <BootstrapButton slug={slug} />
              </div>
            ) : null}
          </EmptyState>
        </Card>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {agents.map((a) => (
            <Link key={a.id} href={`/o/${slug}/employees/${a.id}`} className="group">
              <Card className="h-full p-5 transition-colors group-hover:border-line-strong">
                <div className="flex items-start gap-3">
                  <AgentAvatar department={a.department} size="lg" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{a.name}</p>
                    <p className="truncate text-[12.5px] text-muted">{a.designation || departmentLabel(a.department)}</p>
                  </div>
                  {a.is_system ? <Badge tone="violet">System</Badge> : !a.is_active ? <Badge>Inactive</Badge> : null}
                </div>
                <p className="mt-3 line-clamp-2 min-h-[2.5rem] text-[13px] text-muted">{a.description}</p>
                <div className="mt-4 flex items-center justify-between border-t border-line pt-3 text-[12px] text-subtle">
                  <span>{modelLabel(a.model)}</span>
                  <span>
                    {a.completed_count}/{a.task_count} tasks done
                  </span>
                </div>
                {a.current_task ? (
                  <p className="mt-2 truncate text-[12px] text-accent">Working on: {a.current_task}</p>
                ) : null}
              </Card>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}
