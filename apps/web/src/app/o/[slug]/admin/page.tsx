import type { Metadata } from "next";
import { ShieldAlert } from "lucide-react";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { Stat } from "@/components/titan/status";
import { api } from "@/lib/api";
import { getProfile } from "@/lib/org";
import { relativeTime } from "@/lib/titan";
import { OrgPlanSelect, PlanEditor, type AdminPlan } from "./components";

export const metadata: Metadata = { title: "Admin Center" };

type Overview = {
  totals: {
    organizations: number;
    users: number;
    ai_employees: number;
    objectives_month: number;
    tokens_month: number;
    estimated_cost_month: string | null;
  };
  organizations: {
    id: string;
    name: string;
    slug: string;
    created_at: string;
    plan_id: string | null;
    members: number;
    objectives_month: number;
    tokens_month: number;
  }[];
  plans: AdminPlan[];
  limit_keys: string[];
};

const nf = new Intl.NumberFormat("en-US");

export default async function AdminPage({ params }: PageProps<"/o/[slug]/admin">) {
  const { slug } = await params;
  const profile = await getProfile();
  if (!profile.is_super_admin) {
    return (
      <Card className="flex flex-col items-center px-6 py-16 text-center">
        <ShieldAlert className="size-6 text-warning" />
        <h1 className="mt-4 text-base font-semibold">Restricted</h1>
        <p className="mt-2 max-w-sm text-sm text-muted">The Admin Center is only available to platform super admins.</p>
      </Card>
    );
  }
  const data = await api<Overview>("/admin/overview");
  const t = data.totals;
  const cost = t.estimated_cost_month === null ? "No priced usage" : `≈ $${Number(t.estimated_cost_month).toFixed(2)}`;

  return (
    <>
      <PageHeader
        title="Admin Center"
        description="Platform administration across every organization. Plans and limits are data: changes apply immediately."
      />
      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Stat label="Organizations" value={nf.format(t.organizations)} />
        <Stat label="Users" value={nf.format(t.users)} />
        <Stat label="Active AI employees" value={nf.format(t.ai_employees)} />
        <Stat label="Objectives this month" value={nf.format(t.objectives_month)} />
        <Stat label="Tokens this month" value={nf.format(t.tokens_month)} hint={`${cost} (estimate)`} />
      </div>

      <Card className="mb-6">
        <CardHeader title="Organizations" description="Usage this calendar month. Changing a plan takes effect at once." />
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-[13px]">
            <thead className="text-[11.5px] uppercase tracking-wide text-subtle">
              <tr className="border-b border-line">
                <th className="px-5 py-2 font-medium">Organization</th>
                <th className="px-3 py-2 font-medium">Created</th>
                <th className="px-3 py-2 text-right font-medium">Members</th>
                <th className="px-3 py-2 text-right font-medium">Objectives</th>
                <th className="px-3 py-2 text-right font-medium">Tokens</th>
                <th className="px-5 py-2 text-right font-medium">Plan</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {data.organizations.map((o) => (
                <tr key={o.id}>
                  <td className="px-5 py-2.5">
                    <p className="font-medium">{o.name}</p>
                    <p className="text-[11.5px] text-subtle">{o.slug}</p>
                  </td>
                  <td className="px-3 py-2.5 text-muted">{relativeTime(o.created_at)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{nf.format(o.members)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{nf.format(o.objectives_month)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{nf.format(o.tokens_month)}</td>
                  <td className="px-5 py-2">
                    <OrgPlanSelect slug={slug} orgId={o.id} current={o.plan_id} plans={data.plans} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <h2 className="mb-3 text-sm font-semibold">Subscription plans</h2>
      <div className="space-y-4">
        {data.plans.map((p) => (
          <Card key={p.id}>
            <CardHeader title={p.name} description={`Plan id: ${p.id}. Use -1 for unlimited.`} />
            <div className="px-5 py-4">
              <PlanEditor slug={slug} plan={p} keys={data.limit_keys} />
            </div>
          </Card>
        ))}
      </div>
    </>
  );
}
