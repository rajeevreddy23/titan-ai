"use server";

import { api, ApiError } from "@/lib/api";

export type PushConfig = { enabled: boolean; public_key: string | null; devices: number };
type Result = { ok: true; message?: string } | { ok: false; error: string };

function fail(error: unknown): Result {
  return { ok: false, error: error instanceof ApiError ? error.message : "Something went wrong." };
}

export async function getPushConfig(): Promise<PushConfig> {
  return api<PushConfig>("/push/config");
}

export async function savePushSubscription(sub: {
  endpoint: string;
  keys: { p256dh: string; auth: string };
  user_agent?: string;
}): Promise<Result> {
  try {
    await api("/push/subscriptions", { method: "POST", body: JSON.stringify(sub) });
    return { ok: true };
  } catch (e) {
    return fail(e);
  }
}

export async function removePushSubscription(endpoint: string): Promise<Result> {
  try {
    await api("/push/unsubscribe", { method: "POST", body: JSON.stringify({ endpoint }) });
    return { ok: true };
  } catch (e) {
    return fail(e);
  }
}

export async function sendTestPush(): Promise<Result> {
  try {
    const r = await api<{ sent: number; gone: number; failed: number }>("/push/test", { method: "POST" });
    return r.sent > 0
      ? { ok: true, message: `Sent to ${r.sent} device${r.sent === 1 ? "" : "s"}.` }
      : { ok: false, error: "No device accepted the notification. Try turning push off and on again." };
  } catch (e) {
    return fail(e);
  }
}
