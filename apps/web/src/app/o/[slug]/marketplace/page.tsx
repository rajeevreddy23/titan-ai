import type { Metadata } from "next";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { AgentAvatar } from "@/components/titan/status";
import { api } from "@/lib/api";
import { getOrg } from "@/lib/org";
import { DEPARTMENTS, type Agent, type AgentTemplate, type AiModel } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { HireButton } from "./hire-button";

export const metadata: Metadata = { title: "Employee Marketplace" };

const SYSTEM = new Set(["commander", "quality-assurance"]);

export default async function Marketplace({ params }: PageProps<"/o/[slug]/marketplace">) {
  const { slug } = await params;
  const [org, templates, agents, models] = await Promise.all([
    getOrg(slug),
    api<AgentTemplate[]>("/agent-templates"),
    api<Agent[]>(`/organizations/${encodeURIComponent(slug)}/agents`),
    api<AiModel[]>("/models"),
  ]);
  const hired = new Map<string, number>();
  for (const a of agents) if (a.template_slug) hired.set(a.template_slug, (hired.get(a.template_slug) ?? 0) + 1);
  const canHire = atLeast(org.organization.role, "manager");
  const modelLabel = (id: string) => models.find((m) => m.id === id)?.label ?? id;

  return (
    <>
      <PageHeader
        title="Employee Marketplace"
        description="Prebuilt AI employees with role-specific instructions and restricted tools. Hire one, then tailor it in the studio."
      />
      <div className="space-y-10">
        {DEPARTMENTS.map((dept) => {
          const items = templates.filter((t) => t.department === dept.value);
          if (items.length === 0) return null;
          return (
            <section key={dept.value}>
              <h2 className="mb-3 text-[12px] font-semibold uppercase tracking-wider text-subtle">{dept.label}</h2>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                {items.map((t) => (
                  <Card key={t.slug} className="flex flex-col p-5">
                    <div className="flex items-start gap-3">
                      <AgentAvatar department={t.department} size="lg" />
                      <div className="min-w-0 flex-1">
                        <p className="font-medium">{t.name}</p>
                        <p className="text-[12.5px] text-muted">{t.designation}</p>
                      </div>
                      {hired.get(t.slug) ? <Badge tone="success">Hired ×{hired.get(t.slug)}</Badge> : null}
                    </div>
                    <p className="mt-3 flex-1 text-[13px] text-muted">{t.description}</p>
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {t.default_tools.map((tool) => (
                        <span key={tool} className="rounded border border-line px-1.5 py-0.5 font-mono text-[10.5px] text-subtle">
                          {tool}
                        </span>
                      ))}
                    </div>
                    <div className="mt-4 flex items-center justify-between border-t border-line pt-3">
                      <span className="text-[12px] text-subtle">{modelLabel(t.default_model)}</span>
                      {SYSTEM.has(t.slug) ? (
                        <span className="text-[12px] text-muted">Included automatically</span>
                      ) : canHire ? (
                        <HireButton slug={slug} template={t.slug} />
                      ) : null}
                    </div>
                  </Card>
                ))}
              </div>
            </section>
          );
        })}
      </div>
    </>
  );
}
