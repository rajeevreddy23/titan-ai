import type { Metadata } from "next";
import { CheckCircle2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { PlanGrid } from "@/components/plan-grid";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { getOrg } from "@/lib/org";
import type { Plan } from "@/lib/types";
import { CheckoutButton, PortalButton } from "./buttons";

export const metadata: Metadata = { title: "Billing" };

type BillingInfo = {
  enabled: boolean;
  plan_id: string;
  status: string;
  current_period_end: string | null;
  managed_by_stripe: boolean;
  has_customer: boolean;
  can_manage: boolean;
  purchasable: string[];
};

export default async function BillingPage({ params, searchParams }: PageProps<"/o/[slug]/billing">) {
  const { slug } = await params;
  const { checkout } = await searchParams;
  const [org, plans, info] = await Promise.all([
    getOrg(slug),
    api<Plan[]>("/plans"),
    api<BillingInfo>(`/organizations/${encodeURIComponent(slug)}/billing`),
  ]);
  const sub = org.subscription;
  const canBuy = info.enabled && info.can_manage && !info.managed_by_stripe;

  let note: string;
  if (!info.enabled) note = "Online payments are not set up on this server yet. Contact the platform admin to change plans.";
  else if (!info.can_manage) note = "Only owners and admins can change the plan.";
  else if (info.managed_by_stripe) note = "Change or cancel your plan, update the card and download invoices in the billing portal.";
  else note = "Pick a plan below. Payment is handled securely by Stripe.";

  return (
    <>
      <PageHeader title="Billing" description="Your plan, its limits and the available upgrades." />
      {checkout === "success" ? (
        <p className="mb-4 flex items-center gap-2 rounded-lg border border-success/25 bg-success/10 px-4 py-2.5 text-[13px] text-success">
          <CheckCircle2 className="size-4" /> Payment received. Your plan updates as soon as Stripe confirms it (usually a few seconds).
        </p>
      ) : null}
      <Card className="mb-8 flex flex-wrap items-center gap-6 p-5">
        <div>
          <p className="text-[12px] uppercase tracking-[0.1em] text-subtle">Current plan</p>
          <p className="mt-1 text-lg font-semibold">{sub.plan.name}</p>
        </div>
        <div>
          <p className="text-[12px] uppercase tracking-[0.1em] text-subtle">Status</p>
          <div className="mt-1.5">
            <Badge tone={info.status === "active" || info.status === "trialing" ? "success" : "warning"}>
              {info.status.replace("_", " ")}
            </Badge>
          </div>
        </div>
        <div>
          <p className="text-[12px] uppercase tracking-[0.1em] text-subtle">
            {info.managed_by_stripe && info.current_period_end ? "Renews" : "Since"}
          </p>
          <p className="mt-1 text-sm">
            {formatDate(info.managed_by_stripe && info.current_period_end ? info.current_period_end : sub.current_period_start)}
          </p>
        </div>
        <div className="w-full space-y-2 sm:ml-auto sm:w-auto sm:max-w-sm">
          <p className="text-[13px] text-muted">{note}</p>
          {info.enabled && info.can_manage && info.has_customer ? <PortalButton slug={slug} /> : null}
        </div>
      </Card>
      <PlanGrid
        plans={plans}
        currentId={sub.plan.id}
        action={
          canBuy
            ? (plan) =>
                plan.id !== sub.plan.id && info.purchasable.includes(plan.id) ? (
                  <CheckoutButton slug={slug} planId={plan.id} label={`Upgrade to ${plan.name}`} />
                ) : null
            : undefined
        }
      />
    </>
  );
}
