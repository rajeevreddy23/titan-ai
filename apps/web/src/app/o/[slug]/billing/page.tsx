import type { Metadata } from "next";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { PlanGrid } from "@/components/plan-grid";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { getOrg } from "@/lib/org";
import type { Plan } from "@/lib/types";

export const metadata: Metadata = { title: "Billing" };

export default async function BillingPage({ params }: PageProps<"/o/[slug]/billing">) {
  const { slug } = await params;
  const [org, plans] = await Promise.all([getOrg(slug), api<Plan[]>("/plans")]);
  const sub = org.subscription;

  return (
    <>
      <PageHeader title="Billing" description="Your plan, its limits and the available upgrades." />
      <Card className="mb-8 flex flex-wrap items-center gap-6 p-5">
        <div>
          <p className="text-[12px] uppercase tracking-[0.1em] text-subtle">Current plan</p>
          <p className="mt-1 text-lg font-semibold">{sub.plan.name}</p>
        </div>
        <div>
          <p className="text-[12px] uppercase tracking-[0.1em] text-subtle">Status</p>
          <div className="mt-1.5">
            <Badge tone={sub.status === "active" ? "success" : "warning"}>{sub.status}</Badge>
          </div>
        </div>
        <div>
          <p className="text-[12px] uppercase tracking-[0.1em] text-subtle">Since</p>
          <p className="mt-1 text-sm">{formatDate(sub.current_period_start)}</p>
        </div>
        <p className="w-full text-[13px] text-muted sm:ml-auto sm:w-auto sm:max-w-xs">
          Online payments are not connected yet. Plan changes will be available once a payment provider is set up.
        </p>
      </Card>
      <PlanGrid plans={plans} currentId={sub.plan.id} />
    </>
  );
}
