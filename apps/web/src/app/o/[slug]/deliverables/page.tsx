import type { Metadata } from "next";
import Link from "next/link";
import { FileStack } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/titan/status";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { getOrg } from "@/lib/org";
import { formatBytes, type FileInfo } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { FileRowActions } from "./file-actions";

export const metadata: Metadata = { title: "Deliverables" };

function kind(mime: string, name: string) {
  const ext = name.split(".").pop()?.toUpperCase();
  return ext && ext.length <= 5 ? ext : mime.split("/").pop()?.toUpperCase();
}

export default async function DeliverablesPage({ params, searchParams }: PageProps<"/o/[slug]/deliverables">) {
  const { slug } = await params;
  const q = (await searchParams).q;
  const query = typeof q === "string" ? q.trim() : "";
  const [org, files] = await Promise.all([
    getOrg(slug),
    api<FileInfo[]>(`/organizations/${encodeURIComponent(slug)}/files${query ? `?q=${encodeURIComponent(query)}` : ""}`),
  ]);
  const canEdit = atLeast(org.organization.role, "employee");

  return (
    <>
      <PageHeader title="Deliverables" description="Reports, documents, spreadsheets, decks and charts your AI employees produced." />
      <form className="mb-4 max-w-sm">
        <Input name="q" defaultValue={query} placeholder="Search by file name" aria-label="Search deliverables" />
      </form>
      <Card className="overflow-hidden">
        {files.length === 0 ? (
          <EmptyState icon={FileStack} title={query ? "No files match" : "No deliverables yet"}>
            {query ? null : "Run an objective in the Command Center and its files will appear here."}
          </EmptyState>
        ) : (
          <ul className="divide-y divide-line">
            {files.map((f) => (
              <li key={f.id} className="flex flex-wrap items-center gap-4 px-5 py-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-line bg-surface-2 text-[10px] font-semibold text-muted">
                  {kind(f.mime_type, f.name)}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[13.5px] font-medium">{f.name}</p>
                  <p className="truncate text-[12px] text-subtle">
                    {f.agent_name ?? "Unknown employee"} · {formatBytes(f.size_bytes)} · {formatDateTime(f.created_at)}
                    {f.project_name ? ` · ${f.project_name}` : ""}
                  </p>
                  {f.root_id ? (
                    <Link href={`/o/${slug}/command-center/${f.root_id}`} className="truncate text-[12px] text-accent hover:underline">
                      {f.objective_title}
                    </Link>
                  ) : null}
                </div>
                <FileRowActions slug={slug} file={f} canEdit={canEdit} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
