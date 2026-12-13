import type { Invitation } from "@/lib/types";

export type InvitationCreatedResponse = Invitation & { accept_url: string };
