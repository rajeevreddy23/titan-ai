import type { ReactNode } from "react";
import { Check } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";
import { formatLimit, formatPrice } from "@/lib/format";
import type { Plan } from "@/lib/types";

const LIMIT_LABELS: Record<string, string> = {
  members: "Members",
  ai_employees: "AI employees",
  workflows: "Workflows",
  monthly_tasks: "Tasks / month",
  monthly_tokens: "Model tokens / month",
  knowledge_storage_mb: "Knowledge storage (MB)",
  integrations: "Integrations",
};

export function PlanGrid({
  plans,
  currentId,
  action,
}: {
  plans: Plan[];
  currentId?: string;
  action?: (plan: Plan) => ReactNode;
}) {
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
      {plans.map((plan) => {
        const current = plan.id === currentId;
        return (
          <Card key={plan.id} className={cn("flex flex-col p-5", current && "border-accent/50")}>
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-fg">{plan.name}</h3>
              {current ? <Badge tone="accent">Current</Badge> : null}
            </div>
            <p className="mt-3 text-2xl font-semibold tracking-tight">
              {formatPrice(plan.price_monthly_cents)}
              {plan.price_monthly_cents ? <span className="text-sm font-normal text-muted"> / month</span> : null}
            </p>
            <p className="mt-2 min-h-10 text-[13px] text-muted">{plan.description}</p>
            <dl className="mt-4 space-y-1.5 border-t border-line pt-4 text-[13px]">
              {Object.entries(LIMIT_LABELS).map(([key, label]) => (
                <div key={key} className="flex justify-between gap-3">
                  <dt className="text-muted">{label}</dt>
                  <dd className="tabular-nums text-fg">{formatLimit(plan.limits[key])}</dd>
                </div>
              ))}
            </dl>
            <ul className="mt-4 space-y-1.5 border-t border-line pt-4">
              {plan.features.map((f) => (
                <li key={f} className="flex items-start gap-2 text-[13px] text-fg">
                  <Check className="mt-0.5 size-3.5 shrink-0 text-accent" /> {f}
                </li>
              ))}
            </ul>
            {action ? <div className="mt-auto pt-5">{action(plan)}</div> : null}
          </Card>
        );
      })}
    </div>
  );
}
