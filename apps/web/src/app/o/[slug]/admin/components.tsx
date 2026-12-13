"use client";

import { useActionState, useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { FormMessage, Input, Label, Select } from "@/components/ui/field";
import type { ActionResult } from "@/lib/api";
import { savePlan, setOrgPlan } from "./actions";

export type AdminPlan = {
  id: string;
  name: string;
  description: string;
  price_monthly_cents: number | null;
  limits: Record<string, number>;
  features: string[];
  is_active: boolean;
  stripe_price_id: string | null;
};

const LIMIT_LABEL: Record<string, string> = {
  members: "Members",
  ai_employees: "AI employees",
  workflows: "Workflows",
  monthly_tasks: "Objectives / month",
  monthly_tokens: "Tokens / month",
  knowledge_storage_mb: "Knowledge storage (MB)",
  integrations: "Integrations",
};

const textarea =
  "w-full rounded-lg border border-line bg-surface-2 px-3 py-2 text-[13px] text-fg placeholder:text-subtle focus:border-accent focus:outline-none";

export function PlanEditor({ slug, plan, keys }: { slug: string; plan: AdminPlan; keys: string[] }) {
  const [state, action, pending] = useActionState<ActionResult | null, FormData>(savePlan.bind(null, slug, plan.id, keys), null);
  const id = (k: string) => `${plan.id}-${k}`;
  return (
    <form action={action} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor={id("name")}>Name</Label>
          <Input id={id("name")} name="name" defaultValue={plan.name} required maxLength={60} />
        </div>
        <div>
          <Label htmlFor={id("price")}>Price per month (USD)</Label>
          <Input
            id={id("price")}
            name="price"
            inputMode="decimal"
            defaultValue={plan.price_monthly_cents === null ? "" : (plan.price_monthly_cents / 100).toString()}
            placeholder="Empty = contact sales"
          />
        </div>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <Label htmlFor={id("description")}>Description</Label>
          <Input id={id("description")} name="description" defaultValue={plan.description} maxLength={300} />
        </div>
        <div>
          <Label htmlFor={id("stripe_price_id")}>Stripe price ID</Label>
          <Input
            id={id("stripe_price_id")}
            name="stripe_price_id"
            defaultValue={plan.stripe_price_id ?? ""}
            placeholder="price_… (empty = not sold online)"
            pattern="price_[A-Za-z0-9]+"
          />
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {keys.map((k) => (
          <div key={k}>
            <Label htmlFor={id(`limit_${k}`)}>{LIMIT_LABEL[k] ?? k}</Label>
            <Input id={id(`limit_${k}`)} name={`limit_${k}`} inputMode="numeric" defaultValue={plan.limits[k] ?? ""} placeholder="-1 = unlimited" />
          </div>
        ))}
      </div>
      <div>
        <Label htmlFor={id("features")}>Features (one per line)</Label>
        <textarea id={id("features")} name="features" rows={3} className={textarea} defaultValue={plan.features.join("\n")} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-[13px] text-muted">
          <input type="checkbox" name="is_active" defaultChecked={plan.is_active} className="accent-accent" /> Offered to customers
        </label>
        <div className="flex items-center gap-3">
          <FormMessage result={state} />
          <Button type="submit" size="sm" disabled={pending}>
            {pending ? "Saving…" : "Save plan"}
          </Button>
        </div>
      </div>
    </form>
  );
}

export function OrgPlanSelect({ slug, orgId, current, plans }: { slug: string; orgId: string; current: string | null; plans: AdminPlan[] }) {
  const [value, setValue] = useState(current ?? "");
  const [pending, start] = useTransition();
  const [result, setResult] = useState<ActionResult | null>(null);
  return (
    <div className="flex items-center justify-end gap-2">
      {result && !result.ok ? <span className="text-[12px] text-danger">{result.error}</span> : null}
      <div className="w-36">
        <Select
          aria-label="Plan"
          value={value}
          disabled={pending}
          onChange={(e) => {
            const next = e.target.value;
            setValue(next);
            start(async () => setResult(await setOrgPlan(slug, orgId, next)));
          }}
        >
          {plans.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select>
      </div>
    </div>
  );
}
