import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import type { OrgSummary } from "@/lib/types";

// Entry point after sign-in: go to the first organization, or create one.
export default async function AppEntry() {
  const orgs = await api<OrgSummary[]>("/me/organizations");
  redirect(orgs.length ? `/o/${orgs[0].slug}/overview` : "/onboarding");
}
