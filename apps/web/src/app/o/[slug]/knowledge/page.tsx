import type { Metadata } from "next";
import { BookOpen, Brain, FileText, Globe, StickyNote } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/titan/status";
import { api } from "@/lib/api";
import { getOrg } from "@/lib/org";
import { formatBytes, relativeTime, type Agent, type Project } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { AddKnowledge, KnowledgeSearch, MemoryDelete, PollWhileProcessing, SourceActions } from "./components";
import type { KnowledgeSource, MemoryRecord } from "./types";

export const metadata: Metadata = { title: "Knowledge Center" };

const SCOPE_LABEL = { organization: "Organization", project: "Project", agent: "Employee", user: "Only me" } as const;
const STATUS_TONE = { pending: "neutral", processing: "accent", ready: "success", failed: "danger" } as const;

export default async function KnowledgePage({ params }: PageProps<"/o/[slug]/knowledge">) {
  const { slug } = await params;
  const base = `/organizations/${encodeURIComponent(slug)}`;
  const [org, sources, projects, agents, memory] = await Promise.all([
    getOrg(slug),
    api<{ items: KnowledgeSource[]; storage_bytes: number; storage_limit_mb: number | null; semantic_search: boolean }>(
      `${base}/knowledge/sources`,
    ),
    api<Project[]>(`${base}/projects`),
    api<Agent[]>(`${base}/agents`),
    api<MemoryRecord[]>(`${base}/memory`),
  ]);
  const role = org.organization.role;
  const processing = sources.items.some((s) => s.status === "pending" || s.status === "processing");

  return (
    <>
      <PageHeader
        title="Knowledge Center"
        description="Documents, notes and web pages your AI employees can search, scoped to the whole organization, a project, one employee or just you."
      />
      <PollWhileProcessing active={processing} />
      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <div className="space-y-6">
          <Card className="p-5">
            <KnowledgeSearch slug={slug} />
            {!sources.semantic_search ? (
              <p className="mt-3 text-[12px] text-subtle">
                Keyword search is active. Add a GEMINI_API_KEY on the server to enable semantic (embedding) search.
              </p>
            ) : null}
          </Card>
          <Card>
            <CardHeader
              title="Sources"
              description={`${formatBytes(sources.storage_bytes)} used${sources.storage_limit_mb !== null ? ` of ${sources.storage_limit_mb} MB` : ""}`}
            />
            {sources.items.length === 0 ? (
              <EmptyState icon={BookOpen} title="No knowledge yet">
                Upload policies, product docs or spreadsheets so your AI employees can use them.
              </EmptyState>
            ) : (
              <ul className="divide-y divide-line">
                {sources.items.map((s) => {
                  const Icon = s.kind === "url" ? Globe : s.kind === "text" ? StickyNote : FileText;
                  return (
                    <li key={s.id} className="flex items-center gap-3 px-5 py-3">
                      <Icon className="size-4 shrink-0 text-subtle" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[13.5px] font-medium">{s.name}</p>
                        <p className="truncate text-[12px] text-subtle">
                          {SCOPE_LABEL[s.scope]}
                          {s.project_name ? `: ${s.project_name}` : ""}
                          {s.agent_name ? `: ${s.agent_name}` : ""} · {s.kind === "url" ? s.source_url : formatBytes(s.size_bytes)} ·{" "}
                          {s.status === "ready" ? `${s.chunk_count} ${s.chunk_count === 1 ? "passage" : "passages"}${s.embedded ? " · embedded" : ""}` : relativeTime(s.created_at)}
                        </p>
                        {s.error ? <p className="text-[12px] text-danger">{s.error}</p> : null}
                      </div>
                      <Badge tone={STATUS_TONE[s.status]}>{s.status}</Badge>
                      {atLeast(role, "employee") ? <SourceActions slug={slug} id={s.id} failed={s.status === "failed"} /> : null}
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </div>
        <div className="space-y-6">
          {atLeast(role, "employee") ? (
            <Card className="p-5">
              <AddKnowledge slug={slug} projects={projects} agents={agents.filter((a) => !a.is_system)} canOrg={atLeast(role, "manager")} />
            </Card>
          ) : null}
          <Card>
            <CardHeader title="Memory" description="Facts AI employees chose to remember with the Remember tool." />
            {memory.length === 0 ? (
              <EmptyState icon={Brain} title="Nothing remembered yet" />
            ) : (
              <ul className="divide-y divide-line">
                {memory.map((m) => (
                  <li key={m.id} className="flex gap-2 px-5 py-3">
                    <div className="min-w-0 flex-1">
                      <p className="text-[13px]">{m.content}</p>
                      <p className="mt-0.5 text-[11.5px] text-subtle">
                        {m.scope} · {m.agent_name ?? "employee"} · {relativeTime(m.created_at)}
                      </p>
                    </div>
                    {atLeast(role, "manager") ? <MemoryDelete slug={slug} id={m.id} /> : null}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
