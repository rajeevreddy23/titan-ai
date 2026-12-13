import type { Metadata } from "next";
import Link from "next/link";
import { CheckCircle2, CircleAlert, History, KeyRound, Plug } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/titan/status";
import { api } from "@/lib/api";
import { relativeTime } from "@/lib/titan";
import { ConnectForm, ConnectionActions } from "./components";
import type { Access, IntegrationActivity, IntegrationsOverview } from "./types";

export const metadata: Metadata = { title: "Integrations" };

const ACCESS: Record<Access | "admin", { label: string; tone: "neutral" | "accent" | "warning" | "danger" | "violet" }> = {
  read: { label: "Read", tone: "neutral" },
  write: { label: "Write", tone: "accent" },
  external: { label: "External", tone: "warning" },
  high_impact: { label: "High impact", tone: "danger" },
  admin: { label: "Admin", tone: "violet" },
};

export default async function IntegrationsPage({ params, searchParams }: PageProps<"/o/[slug]/integrations">) {
  const { slug } = await params;
  const sp = await searchParams;
  const base = `/organizations/${encodeURIComponent(slug)}/integrations`;
  const [data, activity] = await Promise.all([
    api<IntegrationsOverview>(base),
    api<IntegrationActivity[]>(`${base}/activity?limit=50`),
  ]);
  const byProvider = new Map<string, IntegrationsOverview["connections"]>();
  for (const c of data.connections) byProvider.set(c.provider, [...(byProvider.get(c.provider) ?? []), c]);
  const providers = [...data.providers].sort(
    (a, b) => Number(byProvider.has(b.slug)) - Number(byProvider.has(a.slug)) || a.name.localeCompare(b.name),
  );
  const connectedName = typeof sp.connected === "string" ? data.providers.find((p) => p.slug === sp.connected)?.name : null;
  const oauthError = typeof sp.error === "string" ? sp.error : null;

  return (
    <>
      <PageHeader
        title="Integrations"
        description="Connect the tools your business uses. Credentials are encrypted, AI employees need permission to use them, and anything that sends or changes data outside TITAN waits for approval."
      />

      {connectedName ? (
        <p className="mb-4 flex items-center gap-2 rounded-lg border border-success/25 bg-success/10 px-4 py-2.5 text-[13px] text-success">
          <CheckCircle2 className="size-4" /> {connectedName} connected.
        </p>
      ) : null}
      {oauthError ? (
        <p className="mb-4 flex items-center gap-2 rounded-lg border border-danger/25 bg-danger/10 px-4 py-2.5 text-[13px] text-danger">
          <CircleAlert className="size-4" /> Sign-in did not finish ({oauthError}).
        </p>
      ) : null}
      {!data.encryption_ready ? (
        <p className="mb-4 flex items-start gap-2 rounded-lg border border-warning/25 bg-warning/10 px-4 py-2.5 text-[13px] text-warning">
          <KeyRound className="mt-0.5 size-4 shrink-0" />
          Connections are disabled until the server has an ENCRYPTION_KEY, so credentials are never stored in plain text.
        </p>
      ) : null}

      <div className="grid gap-4 md:grid-cols-2">
        {providers.map((p) => {
          const conns = byProvider.get(p.slug) ?? [];
          const canConnect = data.can_manage && data.encryption_ready && p.available;
          return (
            <Card key={p.slug} className="flex flex-col">
              <div className="flex items-start justify-between gap-3 px-5 pt-4">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-[14.5px] font-semibold">{p.name}</h2>
                    <span className="text-[11.5px] text-subtle">{p.category}</span>
                  </div>
                  <p className="mt-1 text-[13px] text-muted">{p.description}</p>
                </div>
                {conns.length ? (
                  <Badge tone={conns.some((c) => c.status === "error") ? "danger" : "success"}>
                    {conns.some((c) => c.status === "error") ? "Needs attention" : "Connected"}
                  </Badge>
                ) : null}
              </div>
              <div className="flex flex-wrap gap-1.5 px-5 pt-3">
                {p.actions.map((a) => (
                  <Badge key={a.tool} tone={ACCESS[a.access].tone} className="normal-case tracking-normal">
                    {a.label} · {ACCESS[a.access].label}
                  </Badge>
                ))}
              </div>
              {conns.length ? (
                <ul className="mx-5 mt-3 divide-y divide-line rounded-lg border border-line">
                  {conns.map((c) => (
                    <li key={c.id} className="flex flex-wrap items-start justify-between gap-2 px-3 py-2.5">
                      <div className="min-w-0">
                        <p className="truncate text-[13px] font-medium">
                          {p.multiple ? `${c.label} · ` : ""}
                          {c.account}
                        </p>
                        <p className="text-[11.5px] text-subtle">
                          {c.last_used_at ? `Last used ${relativeTime(c.last_used_at)}` : "Not used yet"}
                          {c.connected_by_email ? ` · connected by ${c.connected_by_email}` : ""}
                        </p>
                        {c.last_error ? <p className="mt-1 text-[12px] text-danger">{c.last_error}</p> : null}
                      </div>
                      {data.can_manage ? <ConnectionActions slug={slug} id={c.id} name={`${p.name} (${c.label})`} /> : null}
                    </li>
                  ))}
                </ul>
              ) : null}
              <div className="mt-auto px-5 pb-4 pt-3">
                {canConnect && (!conns.length || p.multiple || p.auth === "oauth" || conns.some((c) => c.status === "error")) ? (
                  <ConnectForm slug={slug} provider={p} reconnect={conns.length > 0 && !p.multiple} />
                ) : !p.available ? (
                  <p className="text-[12px] text-subtle">{p.unavailable_reason}</p>
                ) : !data.can_manage && !conns.length ? (
                  <p className="text-[12px] text-subtle">An admin or owner can connect {p.name}.</p>
                ) : null}
              </div>
            </Card>
          );
        })}
      </div>

      <Card className="mt-6">
        <CardHeader
          title="Activity"
          description="Every connection change and every call an AI employee made, with its real result."
        />
        {activity.length === 0 ? (
          <EmptyState icon={History} title="No integration activity yet" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-[13px]">
              <thead className="text-[11.5px] uppercase tracking-wide text-subtle">
                <tr className="border-b border-line">
                  <th className="px-5 py-2 font-medium">When</th>
                  <th className="px-3 py-2 font-medium">Integration</th>
                  <th className="px-3 py-2 font-medium">Action</th>
                  <th className="px-3 py-2 font-medium">By</th>
                  <th className="px-5 py-2 font-medium">Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {activity.map((a) => {
                  const provider = data.providers.find((p) => p.slug === a.provider)?.name ?? a.provider;
                  return (
                    <tr key={a.id} className="align-top">
                      <td className="whitespace-nowrap px-5 py-2.5 text-muted">{relativeTime(a.created_at)}</td>
                      <td className="px-3 py-2.5">{provider}</td>
                      <td className="px-3 py-2.5">
                        <span className="mr-2">{a.action}</span>
                        <Badge tone={ACCESS[a.access].tone} className="normal-case tracking-normal">
                          {ACCESS[a.access].label}
                        </Badge>
                      </td>
                      <td className="px-3 py-2.5 text-muted">
                        {a.agent_name ?? a.user_email ?? "System"}
                        {a.root_task_id ? (
                          <Link href={`/o/${slug}/command-center/${a.root_task_id}`} className="ml-1 text-accent hover:underline">
                            task
                          </Link>
                        ) : null}
                      </td>
                      <td className="px-5 py-2.5">
                        <span className={a.status === "success" ? "text-success" : "text-danger"}>
                          {a.status === "success" ? "Success" : "Failed"}
                        </span>
                        {a.detail ? <p className="line-clamp-2 text-[12px] text-muted">{a.detail}</p> : null}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="mt-4 flex items-center gap-1.5 text-[12px] text-subtle">
        <Plug className="size-3.5" /> To let an AI employee use an integration, enable its tools and the matching permission on the
        employee&apos;s page.
      </p>
    </>
  );
}
