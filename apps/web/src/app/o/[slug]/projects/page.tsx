import type { Metadata } from "next";
import Link from "next/link";
import { FolderKanban } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState, ProgressBar, StatusBadge } from "@/components/titan/status";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { getOrg } from "@/lib/org";
import type { Objective, Project } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { NewProjectForm, ProjectStatusButton } from "./project-forms";

export const metadata: Metadata = { title: "Projects" };

export default async function ProjectsPage({ params, searchParams }: PageProps<"/o/[slug]/projects">) {
  const { slug } = await params;
  const selected = (await searchParams).id;
  const base = `/organizations/${encodeURIComponent(slug)}`;
  const [org, projects] = await Promise.all([getOrg(slug), api<Project[]>(`${base}/projects`)]);
  const current = projects.find((p) => p.id === selected) ?? null;
  const objectives = current ? await api<Objective[]>(`${base}/objectives?project_id=${current.id}&limit=100`) : [];
  const canEdit = atLeast(org.organization.role, "employee");

  return (
    <>
      <PageHeader title="Projects" description="Group related objectives and deliverables. Pick a project when you give Commander an objective." />
      <div className="grid gap-6 lg:grid-cols-[340px_1fr]">
        <div className="space-y-4">
          {canEdit ? (
            <Card className="p-5">
              <NewProjectForm slug={slug} />
            </Card>
          ) : null}
          <Card>
            {projects.length === 0 ? (
              <EmptyState icon={FolderKanban} title="No projects yet" />
            ) : (
              <ul className="divide-y divide-line">
                {projects.map((p) => (
                  <li key={p.id}>
                    <Link
                      href={`/o/${slug}/projects?id=${p.id}`}
                      className={`block px-5 py-3 transition-colors hover:bg-surface-2 ${p.id === current?.id ? "bg-surface-2" : ""}`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <p className="truncate text-[13.5px] font-medium">{p.name}</p>
                        {p.status === "archived" ? <Badge>Archived</Badge> : null}
                      </div>
                      <p className="mt-0.5 text-[12px] text-subtle">
                        {p.objectives} objectives · {p.files} files
                      </p>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
        {current ? (
          <Card>
            <CardHeader
              title={current.name}
              description={current.description || `Created ${formatDate(current.created_at)}`}
              action={canEdit ? <ProjectStatusButton slug={slug} id={current.id} status={current.status} /> : null}
            />
            {objectives.length === 0 ? (
              <p className="px-5 py-6 text-[13px] text-muted">No objectives in this project yet.</p>
            ) : (
              <ul className="divide-y divide-line">
                {objectives.map((o) => (
                  <li key={o.id}>
                    <Link href={`/o/${slug}/command-center/${o.id}`} className="block px-5 py-3.5 hover:bg-surface-2">
                      <div className="flex items-center justify-between gap-3">
                        <p className="truncate text-[13.5px] font-medium">{o.title}</p>
                        <StatusBadge status={o.status} />
                      </div>
                      <div className="mt-2">
                        <ProgressBar done={o.done_count} total={o.subtask_count} />
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        ) : (
          <Card className="flex items-center justify-center p-10 text-[13px] text-muted">Select a project to see its objectives.</Card>
        )}
      </div>
    </>
  );
}
