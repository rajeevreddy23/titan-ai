"use server";

import { redirect } from "next/navigation";
import { api, ApiError } from "@/lib/api";

type Result = { ok: false; error: string };

async function go(path: string, body: unknown): Promise<Result> {
  let url: string;
  try {
    ({ url } = await api<{ url: string }>(path, { method: "POST", body: JSON.stringify(body) }));
  } catch (e) {
    return { ok: false, error: e instanceof ApiError ? e.message : "Something went wrong." };
  }
  if (!url.startsWith("https://checkout.stripe.com/") && !url.startsWith("https://billing.stripe.com/"))
    return { ok: false, error: "Unexpected payment page address." };
  redirect(url);
}

export async function startCheckout(slug: string, planId: string): Promise<Result> {
  return go(`/organizations/${encodeURIComponent(slug)}/billing/checkout`, { plan_id: planId });
}

export async function openPortal(slug: string): Promise<Result> {
  return go(`/organizations/${encodeURIComponent(slug)}/billing/portal`, {});
}
