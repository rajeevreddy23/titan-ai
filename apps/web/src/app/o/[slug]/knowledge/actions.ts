"use server";

import { revalidatePath } from "next/cache";
import { api, runAction, type ActionResult } from "@/lib/api";
import type { SearchResult } from "./types";

const enc = encodeURIComponent;
const base = (slug: string) => `/organizations/${enc(slug)}/knowledge`;

function scopeFields(form: FormData) {
  const scope = String(form.get("scope") ?? "organization");
  return {
    scope,
    project_id: scope === "project" ? String(form.get("project_id") ?? "") || null : null,
    agent_id: scope === "agent" ? String(form.get("agent_id") ?? "") || null : null,
  };
}

export async function addKnowledge(slug: string, _: ActionResult | null, form: FormData): Promise<ActionResult> {
  const mode = String(form.get("mode"));
  const scope = scopeFields(form);
  let result: ActionResult;
  if (mode === "file") {
    const files = form.getAll("file").filter((f): f is File => f instanceof File && f.size > 0);
    if (files.length === 0) return { ok: false, error: "Choose at least one file." };
    for (const file of files) {
      const body = new FormData();
      body.set("file", file, file.name);
      body.set("scope", scope.scope);
      if (scope.project_id) body.set("project_id", scope.project_id);
      if (scope.agent_id) body.set("agent_id", scope.agent_id);
      result = await runAction(() => api(`${base(slug)}/upload`, { method: "POST", body }));
      if (!result.ok) return { ok: false, error: `${file.name}: ${result.error}` };
    }
    result = { ok: true, message: `${files.length} file${files.length > 1 ? "s" : ""} uploaded. Processing…` };
  } else {
    result = await runAction(
      () =>
        api(`${base(slug)}/sources`, {
          method: "POST",
          body: JSON.stringify({
            kind: mode === "url" ? "url" : "text",
            name: form.get("name") ?? "",
            content: form.get("content") ?? "",
            url: form.get("url") ?? "",
            ...scope,
          }),
        }),
      "Added. Processing…",
    );
  }
  revalidatePath(`/o/${slug}/knowledge`);
  return result;
}

export async function deleteSource(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api(`${base(slug)}/sources/${enc(id)}`, { method: "DELETE" }));
  revalidatePath(`/o/${slug}/knowledge`);
  return result;
}

export async function reprocessSource(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api(`${base(slug)}/sources/${enc(id)}/reprocess`, { method: "POST" }));
  revalidatePath(`/o/${slug}/knowledge`);
  return result;
}

export async function searchKnowledge(slug: string, q: string): Promise<SearchResult | { error: string }> {
  const result = await runAction(() => api<SearchResult>(`${base(slug)}/search?q=${enc(q)}`));
  return result.ok ? (result.data as SearchResult) : { error: result.error };
}

export async function deleteMemory(slug: string, id: string): Promise<ActionResult> {
  const result = await runAction(() => api(`/organizations/${enc(slug)}/memory/${enc(id)}`, { method: "DELETE" }));
  revalidatePath(`/o/${slug}/knowledge`);
  return result;
}
