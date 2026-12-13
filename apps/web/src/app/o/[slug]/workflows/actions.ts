"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, runAction, type ActionResult } from "@/lib/api";
import type { WorkflowDetail, WorkflowPayload } from "./types";

const enc = encodeURIComponent;
const base = (slug: string) => `/organizations/${enc(slug)}/workflows`;

export async function createBlankWorkflow(slug: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api<WorkflowDetail>(base(slug), {
      method: "POST",
      body: JSON.stringify({
        name: "Untitled workflow",
        nodes: [{ key: "start", type: "trigger", label: "Start", config: {}, position_x: 0, position_y: 0 }],
        edges: [],
      }),
    }),
  );
  if (!result.ok) return result;
  redirect(`/o/${slug}/workflows/${(result.data as WorkflowDetail).id}`);
}

export async function createFromTemplate(slug: string, template: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api<WorkflowDetail>(`${base(slug)}/from-template`, { method: "POST", body: JSON.stringify({ template }) }),
  );
  if (!result.ok) return result;
  redirect(`/o/${slug}/workflows/${(result.data as WorkflowDetail).id}`);
}

export async function saveWorkflow(slug: string, id: string, payload: WorkflowPayload): Promise<ActionResult> {
  const result = await runAction(
    () => api<WorkflowDetail>(`${base(slug)}/${enc(id)}`, { method: "PUT", body: JSON.stringify(payload) }),
    "Saved",
  );
  revalidatePath(`/o/${slug}/workflows`);
  return result;
}

export async function runWorkflow(slug: string, id: string, input: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api<{ run_id: string; root_id: string }>(`${base(slug)}/${enc(id)}/run`, {
      method: "POST",
      body: JSON.stringify({ input }),
    }),
  );
  if (!result.ok) return result;
  redirect(`/o/${slug}/command-center/${(result.data as { root_id: string }).root_id}`);
}

export async function duplicateWorkflow(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api<WorkflowDetail>(`${base(slug)}/${enc(id)}/duplicate`, { method: "POST" }));
  if (!result.ok) return result;
  redirect(`/o/${slug}/workflows/${(result.data as WorkflowDetail).id}`);
}

export async function deleteWorkflow(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api(`${base(slug)}/${enc(id)}`, { method: "DELETE" }));
  if (!result.ok) return result;
  revalidatePath(`/o/${slug}/workflows`);
  redirect(`/o/${slug}/workflows`);
}
