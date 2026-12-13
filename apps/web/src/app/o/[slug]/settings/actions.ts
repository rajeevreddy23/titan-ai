"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, runAction, type ActionResult } from "@/lib/api";
import type { InvitationCreatedResponse } from "./types";

const path = (slug: string) => `/o/${slug}/settings`;
const enc = encodeURIComponent;

export async function renameOrganization(slug: string, _: ActionResult | null, form: FormData) {
  const result = await runAction(
    () => api(`/organizations/${enc(slug)}`, { method: "PATCH", body: JSON.stringify({ name: form.get("name") }) }),
    "Saved",
  );
  revalidatePath(`/o/${slug}`, "layout");
  return result;
}

export async function changeRole(slug: string, userId: string, role: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api(`/organizations/${enc(slug)}/members/${enc(userId)}`, { method: "PATCH", body: JSON.stringify({ role }) }),
  );
  revalidatePath(path(slug));
  return result;
}

export async function removeMember(slug: string, userId: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api(`/organizations/${enc(slug)}/members/${enc(userId)}`, { method: "DELETE" }),
  );
  revalidatePath(path(slug));
  return result;
}

export async function leaveOrganization(slug: string, userId: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api(`/organizations/${enc(slug)}/members/${enc(userId)}`, { method: "DELETE" }),
  );
  if (result.ok) redirect("/app");
  return result;
}

export async function createInvitation(
  slug: string,
  _: ActionResult | null,
  form: FormData,
): Promise<ActionResult> {
  const result = await runAction(() =>
    api<InvitationCreatedResponse>(`/organizations/${enc(slug)}/invitations`, {
      method: "POST",
      body: JSON.stringify({ email: form.get("email"), role: form.get("role") }),
    }),
  );
  revalidatePath(path(slug));
  return result;
}

export async function revokeInvitation(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api(`/organizations/${enc(slug)}/invitations/${enc(id)}`, { method: "DELETE" }),
  );
  revalidatePath(path(slug));
  return result;
}

export async function deleteOrganization(slug: string, _: ActionResult | null, form: FormData) {
  if (form.get("confirm") !== slug) return { ok: false, error: "Type the workspace URL to confirm." } as ActionResult;
  const result = await runAction(() => api(`/organizations/${enc(slug)}`, { method: "DELETE" }));
  if (result.ok) redirect("/app");
  return result;
}
