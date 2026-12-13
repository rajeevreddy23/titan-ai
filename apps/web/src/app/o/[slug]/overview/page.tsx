import type { Metadata } from "next";
import Link from "next/link";
import { ArrowUpRight, Lock } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { formatDate, formatLimit } from "@/lib/format";
import { NAV } from "@/lib/nav";
import { getOrg, getProfile } from "@/lib/org";
import { ROLE_LABEL, type OrgRole } from "@/lib/types";

export const metadata: Metadata = { title: "Overview" };

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <Card className="p-5">
      <p className="text-[12px] font-medium uppercase tracking-[0.1em] text-subtle">{label}</p>
      <p className="mt-3 text-3xl font-semibold tabular-nums tracking-tight text-fg">{value}</p>
      {hint ? <p className="mt-1.5 text-[12px] text-muted">{hint}</p> : null}
    </Card>
  );
}

export default async function OverviewPage({ params }: PageProps<"/o/[slug]/overview">) {
  const { slug } = await params;
  const [org, profile] = await Promise.all([getOrg(slug), getProfile()]);
  const { plan } = org.subscription;
  const firstName = profile.full_name?.split(" ")[0];
  const upcoming = NAV.filter((s) => s.phase > 1).sort((a, b) => a.phase - b.phase);

  return (
    <>
      <PageHeader
        eyebrow={<Badge tone="accent">{plan.name} plan</Badge>}
        title={firstName ? `Welcome, ${firstName}` : "Overview"}
        description={`${org.organization.name} · You are ${ROLE_LABEL[org.organization.role].toLowerCase()} of this organization.`}
      />

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="Members"
          value={String(org.member_count)}
          hint={`of ${formatLimit(plan.limits.members)} on ${plan.name}`}
        />
        <Stat
          label="Pending invites"
          value={org.pending_invitations === null ? "—" : String(org.pending_invitations)}
          hint={org.pending_invitations === null ? "Visible to admins" : undefined}
        />
        <Stat label="AI employees" value="0" hint={`Limit ${formatLimit(plan.limits.ai_employees)} · builder in Phase 3`} />
        <Stat label="Tasks this month" value="0" hint={`Limit ${formatLimit(plan.limits.monthly_tasks)} · execution in Phase 4`} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader title="Workforce roadmap" description="What unlocks next in this workspace." />
          <ul className="divide-y divide-line">
            {upcoming.slice(0, 7).map((section) => {
              const Icon = section.icon;
              return (
                <li key={section.slug}>
                  <Link
                    href={`/o/${slug}/${section.slug}`}
                    className="flex items-center gap-4 px-5 py-3.5 transition-colors hover:bg-surface-2"
                  >
                    <span className="flex size-9 items-center justify-center rounded-lg border border-line bg-surface-2">
                      <Icon className="size-4 text-muted" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium text-fg">{section.label}</span>
                      <span className="block truncate text-[13px] text-muted">{section.summary}</span>
                    </span>
                    <Badge>Phase {section.phase}</Badge>
                  </Link>
                </li>
              );
            })}
          </ul>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader title="Team" description="Members by role" />
            <ul className="space-y-2.5 px-5 py-4">
              {(Object.keys(ROLE_LABEL) as OrgRole[]).map((role) => (
                <li key={role} className="flex items-center justify-between text-sm">
                  <span className="text-muted">{ROLE_LABEL[role]}</span>
                  <span className="tabular-nums text-fg">{org.role_counts[role] ?? 0}</span>
                </li>
              ))}
            </ul>
            <div className="border-t border-line px-5 py-3">
              <Link href={`/o/${slug}/settings`} className="inline-flex items-center gap-1 text-[13px] text-accent hover:underline">
                Manage members <ArrowUpRight className="size-3.5" />
              </Link>
            </div>
          </Card>

          <Card className="p-5">
            <div className="flex items-start gap-3">
              <Lock className="mt-0.5 size-4 text-success" />
              <div>
                <p className="text-sm font-medium text-fg">Isolated workspace</p>
                <p className="mt-1 text-[13px] leading-relaxed text-muted">
                  Data in {org.organization.name} is protected by row-level security and only visible to its members.
                  Created {formatDate(org.organization.created_at)}.
                </p>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </>
  );
}
