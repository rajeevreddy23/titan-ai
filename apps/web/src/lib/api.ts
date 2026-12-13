import "server-only";
import { notFound, redirect } from "next/navigation";
import { env } from "@/lib/env";
import { createClient } from "@/lib/supabase/server";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function accessToken(): Promise<string | null> {
  const supabase = await createClient();
  // getClaims verifies the JWT signature; only then trust the session's token.
  const { data: claims } = await supabase.auth.getClaims();
  if (!claims?.claims) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

/** Call the TITAN API as the signed-in user. */
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await accessToken();
  if (!token) redirect("/login");

  const response = await fetch(`${env.apiUrl()}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      ...(init.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
      ...init.headers,
      Authorization: `Bearer ${token}`,
    },
  });

  if (response.status === 401) redirect("/login");
  if (!response.ok) {
    let message = response.statusText;
    try {
      const body = await response.json();
      message =
        typeof body.detail === "string" ? body.detail : (body.detail?.[0]?.msg ?? message);
    } catch {}
    throw new ApiError(response.status, message);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Like api(), but a 404 renders the not-found page. */
export async function apiOrNotFound<T>(path: string): Promise<T> {
  try {
    return await api<T>(path);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  }
}

export type ActionResult = { ok: true; message?: string; data?: unknown } | { ok: false; error: string };

export async function runAction(fn: () => Promise<unknown>, message?: string): Promise<ActionResult> {
  try {
    const data = await fn();
    return { ok: true, message, data };
  } catch (error) {
    if (error instanceof ApiError) return { ok: false, error: error.message };
    throw error;
  }
}
