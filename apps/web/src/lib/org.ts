import "server-only";
import { cache } from "react";
import { api, apiOrNotFound } from "@/lib/api";
import type { OrgOverview, OrgSummary, Profile } from "@/lib/types";

// Deduplicated per request, so the layout and page share one fetch.
export const getProfile = cache(() => api<Profile>("/me"));
export const getMyOrgs = cache(() => api<OrgSummary[]>("/me/organizations"));
export const getOrg = cache((slug: string) => apiOrNotFound<OrgOverview>(`/organizations/${slug}`));
