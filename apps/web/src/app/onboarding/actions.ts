"use server";

import { redirect } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type { OrgSummary } from "@/lib/types";

export type CreateOrgState = { error?: string } | null;

export async function createOrganization(_: CreateOrgState, form: FormData): Promise<CreateOrgState> {
  const name = String(form.get("name") ?? "").trim();
  const slug = String(form.get("slug") ?? "").trim().toLowerCase();
  let org: OrgSummary;
  try {
    org = await api<OrgSummary>("/organizations", {
      method: "POST",
      body: JSON.stringify({ name, slug }),
    });
  } catch (error) {
    if (error instanceof ApiError) {
      if (error.status === 409) return { error: "That URL is taken. Try another." };
      if (error.status === 422) {
        return { error: "Use 3 to 48 lowercase letters, numbers or hyphens for the URL, and a name of at least 2 characters." };
      }
      return { error: error.message };
    }
    throw error;
  }
  redirect(`/o/${org.slug}/overview`);
}
