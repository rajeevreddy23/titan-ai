import type { Metadata } from "next";
import { ShieldAlert } from "lucide-react";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { PlanGrid } from "@/components/plan-grid";
import { api } from "@/lib/api";
import { getProfile } from "@/lib/org";
import type { Plan } from "@/lib/types";

export const metadata: Metadata = { title: "Admin Center" };

export default async function AdminPage() {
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
  const plans = await api<Plan[]>("/plans");
  return (
    <>
      <PageHeader
        title="Admin Center"
        description="Platform administration. Plan limits are stored as data in the plans table and enforced from there."
      />
      <Card className="mb-6">
        <CardHeader
          title="Subscription plans"
          description="Edit limits in the plans table (supabase/migrations). An editor here arrives with billing."
        />
      </Card>
      <PlanGrid plans={plans} />
    </>
  );
}
