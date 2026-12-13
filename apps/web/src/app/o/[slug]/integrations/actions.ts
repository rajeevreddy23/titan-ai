"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, runAction, type ActionResult } from "@/lib/api";
import type { IntegrationProvider } from "./types";

const base = (slug: string) => `/organizations/${encodeURIComponent(slug)}/integrations`;
const page = (slug: string) => `/o/${slug}/integrations`;

export async function connectIntegration(
  slug: string,
  provider: IntegrationProvider,
  _: ActionResult | null,
  form: FormData,
): Promise<ActionResult> {
  const values: Record<string, string> = {};
  for (const f of provider.fields) values[f.name] = String(form.get(f.name) ?? "");
  const label = String(form.get("label") ?? "") || null;
  const result = await runAction(
    () => api(`${base(slug)}/${provider.slug}`, { method: "POST", body: JSON.stringify({ label, values }) }),
    `${provider.name} connected.`,
  );
  if (result.ok) revalidatePath(page(slug));
  return result;
}

export async function startOAuth(slug: string, provider: string): Promise<ActionResult> {
  let url: string;
  try {
    ({ url } = await api<{ url: string }>(`${base(slug)}/${provider}/oauth/start`, { method: "POST", body: "{}" }));
  } catch (e) {
    return { ok: false, error: e instanceof Error ? e.message : "Could not start sign-in." };
  }
  redirect(url);
}

export async function testIntegration(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api<{ ok: boolean; detail: string }>(`${base(slug)}/connections/${id}/test`, { method: "POST" }),
  );
  revalidatePath(page(slug));
  if (!result.ok) return result;
  const data = result.data as { ok: boolean; detail: string };
  return data.ok ? { ok: true, message: `Working: ${data.detail}` } : { ok: false, error: data.detail };
}

export async function disconnectIntegration(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api(`${base(slug)}/connections/${id}`, { method: "DELETE" }));
  revalidatePath(page(slug));
  return result;
}
