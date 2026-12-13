import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import type { OrgSummary } from "@/lib/types";

// Sections an installed-app shortcut may open directly.
const SHORTCUTS = new Set(["command-center", "approvals", "notifications", "knowledge"]);

// Entry point after sign-in: go to the first organization, or create one.
export default async function AppEntry({ searchParams }: PageProps<"/app">) {
  const { to } = await searchParams;
  const orgs = await api<OrgSummary[]>("/me/organizations");
  if (!orgs.length) redirect("/onboarding");
  const section = typeof to === "string" && SHORTCUTS.has(to) ? to : "overview";
  redirect(`/o/${orgs[0].slug}/${section}`);
}
