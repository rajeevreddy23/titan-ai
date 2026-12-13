"use server";

import { revalidatePath } from "next/cache";
import { api, runAction, type ActionResult } from "@/lib/api";

export async function savePlan(slug: string, planId: string, keys: string[], _: ActionResult | null, form: FormData): Promise<ActionResult> {
  const limits: Record<string, number> = {};
  for (const k of keys) {
    const raw = String(form.get(`limit_${k}`) ?? "").trim();
    if (raw === "") continue;
    const n = Number(raw);
    if (!Number.isInteger(n) || n < -1) return { ok: false, error: `${k} must be a whole number, or -1 for unlimited.` };
    limits[k] = n;
  }
  const price = String(form.get("price") ?? "").trim();
  const body = {
    name: String(form.get("name") ?? ""),
    description: String(form.get("description") ?? ""),
    price_monthly_cents: price === "" ? null : Math.round(Number(price) * 100),
    limits,
    features: String(form.get("features") ?? "")
      .split("\n")
      .map((f) => f.trim())
      .filter(Boolean),
    is_active: form.get("is_active") === "on",
    stripe_price_id: String(form.get("stripe_price_id") ?? "").trim() || null,
  };
  if (body.price_monthly_cents !== null && (!Number.isFinite(body.price_monthly_cents) || body.price_monthly_cents < 0))
    return { ok: false, error: "Price must be a positive number, or empty for contact sales." };
  const result = await runAction(
    () => api(`/admin/plans/${encodeURIComponent(planId)}`, { method: "PUT", body: JSON.stringify(body) }),
    "Plan saved. New limits apply immediately.",
  );
  if (result.ok) revalidatePath(`/o/${slug}/admin`);
  return result;
}

export async function setOrgPlan(slug: string, orgId: string, planId: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api(`/admin/organizations/${orgId}/plan`, { method: "PUT", body: JSON.stringify({ plan_id: planId }) }),
  );
  revalidatePath(`/o/${slug}/admin`);
  return result;
}
