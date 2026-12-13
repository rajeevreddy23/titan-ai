"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, runAction, type ActionResult } from "@/lib/api";
import type { Agent, Objective, Project } from "@/lib/titan";

const enc = encodeURIComponent;
const org = (slug: string) => `/organizations/${enc(slug)}`;

// --- Objectives --------------------------------------------------------------

export async function createObjective(slug: string, _: ActionResult | null, form: FormData): Promise<ActionResult> {
  const prompt = String(form.get("prompt") ?? "").trim();
  const projectId = String(form.get("project_id") ?? "") || null;
  const via = form.get("via") === "voice" ? "voice" : "text";
  if (prompt.length < 5) return { ok: false, error: "Describe the objective in a few words." };
  const result = await runAction(() =>
    api<Objective>(`${org(slug)}/objectives`, {
      method: "POST",
      body: JSON.stringify({ prompt, project_id: projectId, via }),
    }),
  );
  if (!result.ok) return result;
  redirect(`/o/${slug}/command-center/${(result.data as Objective).id}`);
}

export async function cancelObjective(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api(`${org(slug)}/objectives/${enc(id)}/cancel`, { method: "POST" }), "Cancelled");
  revalidatePath(`/o/${slug}/command-center/${id}`);
  return result;
}

export async function decideApproval(
  slug: string,
  id: string,
  decision: "approved" | "rejected",
  note = "",
): Promise<ActionResult> {
  const result = await runAction(() =>
    api(`${org(slug)}/approvals/${enc(id)}/decision`, { method: "POST", body: JSON.stringify({ decision, note }) }),
  );
  revalidatePath(`/o/${slug}`, "layout");
  return result;
}

// --- Employees ---------------------------------------------------------------

function agentBody(form: FormData) {
  const permissions = (["write", "external", "high_impact"] as const)
    .filter((access) => form.get(`perm_${access}`) === "on")
    .map((access) => ({ access, requires_approval: access === "high_impact" || form.get(`approve_${access}`) === "on" }));
  return {
    name: form.get("name"),
    avatar: "bot",
    department: form.get("department"),
    designation: form.get("designation") ?? "",
    description: form.get("description") ?? "",
    system_instructions: form.get("system_instructions"),
    model: form.get("model"),
    effort: form.get("effort"),
    knowledge_scopes: form.getAll("knowledge_scopes"),
    tools: form.getAll("tools"),
    permissions,
    max_execution_seconds: Number(form.get("max_execution_seconds")),
    max_steps: Number(form.get("max_steps")),
    max_tokens_per_task: Number(form.get("max_tokens_per_task")),
    is_active: form.get("is_active") === "on",
  };
}

export async function saveAgent(
  slug: string,
  id: string | null,
  _: ActionResult | null,
  form: FormData,
): Promise<ActionResult> {
  const body = JSON.stringify(agentBody(form));
  const result = await runAction(
    () =>
      id
        ? api<Agent>(`${org(slug)}/agents/${enc(id)}`, { method: "PUT", body })
        : api<Agent>(`${org(slug)}/agents`, { method: "POST", body }),
    "Saved",
  );
  revalidatePath(`/o/${slug}/employees`);
  if (result.ok && !id) redirect(`/o/${slug}/employees/${(result.data as Agent).id}`);
  return result;
}

export async function hireTemplate(slug: string, template: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api<Agent>(`${org(slug)}/agents/hire`, { method: "POST", body: JSON.stringify({ template }) }),
  );
  revalidatePath(`/o/${slug}/employees`);
  revalidatePath(`/o/${slug}/marketplace`);
  return result;
}

export async function duplicateAgent(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api<Agent>(`${org(slug)}/agents/${enc(id)}/duplicate`, { method: "POST" }));
  revalidatePath(`/o/${slug}/employees`);
  if (result.ok) redirect(`/o/${slug}/employees/${(result.data as Agent).id}`);
  return result;
}

export async function deleteAgent(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api(`${org(slug)}/agents/${enc(id)}`, { method: "DELETE" }));
  revalidatePath(`/o/${slug}/employees`);
  if (result.ok) redirect(`/o/${slug}/employees`);
  return result;
}

export async function bootstrapWorkforce(slug: string): Promise<ActionResult> {
  const result = await runAction(() => api(`${org(slug)}/workforce/bootstrap`, { method: "POST" }));
  revalidatePath(`/o/${slug}/employees`);
  return result;
}

// --- Projects ----------------------------------------------------------------

export async function createProject(slug: string, _: ActionResult | null, form: FormData): Promise<ActionResult> {
  const result = await runAction(
    () =>
      api<Project>(`${org(slug)}/projects`, {
        method: "POST",
        body: JSON.stringify({ name: form.get("name"), description: form.get("description") ?? "" }),
      }),
    "Project created",
  );
  revalidatePath(`/o/${slug}/projects`);
  return result;
}

export async function setProjectStatus(slug: string, id: string, status: "active" | "archived"): Promise<ActionResult> {
  const result = await runAction(() =>
    api(`${org(slug)}/projects/${enc(id)}`, { method: "PATCH", body: JSON.stringify({ status }) }),
  );
  revalidatePath(`/o/${slug}/projects`);
  return result;
}

// --- Files & notifications ---------------------------------------------------

export async function renameFile(slug: string, id: string, name: string): Promise<ActionResult> {
  const result = await runAction(() =>
    api(`${org(slug)}/files/${enc(id)}`, { method: "PATCH", body: JSON.stringify({ name }) }),
  );
  revalidatePath(`/o/${slug}/deliverables`);
  return result;
}

export async function deleteFile(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api(`${org(slug)}/files/${enc(id)}`, { method: "DELETE" }));
  revalidatePath(`/o/${slug}/deliverables`);
  return result;
}

export async function markNotificationsRead(slug: string, ids?: string[]): Promise<ActionResult> {
  const result = await runAction(() =>
    api(`${org(slug)}/notifications/read`, { method: "POST", body: JSON.stringify(ids ? { ids } : {}) }),
  );
  revalidatePath(`/o/${slug}`, "layout");
  return result;
}
