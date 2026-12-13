import type { NextRequest } from "next/server";
import { accessToken } from "@/lib/api";
import { env } from "@/lib/env";

// Browser-side reads (live event streams, file downloads, polling) go through
// this handler so the user's access token never has to be exposed to scripts.
// Only GET is proxied; every mutation goes through server actions.
const ALLOWED = /^organizations\/[a-z0-9-]+\/(objectives\/[0-9a-f-]+(\/events)?|files\/[0-9a-f-]+\/download|activity|notifications|approvals)$/;

export async function GET(request: NextRequest, ctx: RouteContext<"/api/titan/[...path]">) {
  const { path } = await ctx.params;
  const joined = path.join("/");
  if (!ALLOWED.test(joined)) return new Response("Not found", { status: 404 });

  const token = await accessToken();
  if (!token) return new Response("Unauthorized", { status: 401 });

  const upstream = await fetch(`${env.apiUrl()}/${joined}${request.nextUrl.search}`, {
    headers: { Authorization: `Bearer ${token}`, Accept: request.headers.get("accept") ?? "*/*" },
    cache: "no-store",
    signal: request.signal,
  });

  const headers = new Headers();
  for (const name of ["content-type", "content-disposition", "cache-control", "x-content-type-options", "content-security-policy"]) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  if (headers.get("content-type")?.startsWith("text/event-stream")) {
    headers.set("Cache-Control", "no-cache, no-transform");
    headers.set("X-Accel-Buffering", "no");
  }
  return new Response(upstream.body, { status: upstream.status, headers });
}
