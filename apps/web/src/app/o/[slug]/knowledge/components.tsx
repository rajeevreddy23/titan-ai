"use client";

import { useActionState, useEffect, useRef, useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { Camera, FileUp, Link2, RefreshCw, Search, StickyNote, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FormMessage, Input, Label, Select } from "@/components/ui/field";
import type { ActionResult } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { Agent, Project } from "@/lib/titan";
import { addKnowledge, deleteMemory, deleteSource, reprocessSource, searchKnowledge } from "./actions";
import type { SearchResult } from "./types";

const textarea =
  "w-full rounded-lg border border-line bg-canvas/60 px-3 py-2 text-[13px] text-fg placeholder:text-subtle focus:border-accent focus:outline-none";

export function AddKnowledge({
  slug,
  projects,
  agents,
  canOrg,
}: {
  slug: string;
  projects: Project[];
  agents: Agent[];
  canOrg: boolean;
}) {
  const [mode, setMode] = useState<"file" | "text" | "url">("file");
  const [scope, setScope] = useState(canOrg ? "organization" : "user");
  const [state, action, pending] = useActionState<ActionResult | null, FormData>(addKnowledge.bind(null, slug), null);
  const formRef = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (state?.ok) formRef.current?.reset();
  }, [state]);
  const tabs = [
    { value: "file", label: "Upload", icon: FileUp },
    { value: "text", label: "Note", icon: StickyNote },
    { value: "url", label: "Web page", icon: Link2 },
  ] as const;

  return (
    <form ref={formRef} action={action} className="space-y-3">
      <input type="hidden" name="mode" value={mode} />
      <div className="flex gap-1 rounded-lg border border-line p-0.5">
        {tabs.map((t) => (
          <button
            key={t.value}
            type="button"
            onClick={() => setMode(t.value)}
            className={cn(
              "flex flex-1 items-center justify-center gap-1.5 rounded-md py-1.5 text-[12.5px]",
              mode === t.value ? "bg-surface-3 text-fg" : "text-muted hover:text-fg",
            )}
          >
            <t.icon className="size-3.5" /> {t.label}
          </button>
        ))}
      </div>
      {mode === "file" ? (
        <div className="space-y-2">
          <input
            type="file"
            name="file"
            multiple
            accept=".pdf,.docx,.xlsx,.csv,.txt,.md,.json,.html,.png,.jpg,.jpeg,.webp"
            className="block w-full text-[12.5px] text-muted file:mr-3 file:rounded-md file:border-0 file:bg-surface-3 file:px-3 file:py-1.5 file:text-fg"
          />
          <label className="flex cursor-pointer items-center gap-2 text-[12.5px] text-muted hover:text-fg">
            <Camera className="size-3.5" />
            <span>Take a photo of a document</span>
            <input type="file" name="file" accept="image/*" capture="environment" className="sr-only" />
          </label>
          <p className="text-[11.5px] text-subtle">PDF, Word, Excel, CSV, text and images, up to 25 MB each. Images are read with Claude vision.</p>
        </div>
      ) : mode === "text" ? (
        <>
          <Input name="name" placeholder="Title" maxLength={200} aria-label="Title" />
          <textarea name="content" rows={5} required className={textarea} placeholder="Policies, product facts, decisions…" />
        </>
      ) : (
        <Input name="url" type="url" required placeholder="https://…" aria-label="URL" />
      )}
      <div className="grid gap-3">
        <div>
          <Label htmlFor="scope">Who can use it</Label>
          <Select id="scope" name="scope" value={scope} onChange={(e) => setScope(e.target.value)}>
            {canOrg ? <option value="organization">Whole organization</option> : null}
            <option value="project">One project</option>
            <option value="agent">One AI employee</option>
            <option value="user">Only me</option>
          </Select>
        </div>
        {scope === "project" ? (
          <div>
            <Label htmlFor="project_id">Project</Label>
            <Select id="project_id" name="project_id" required>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </Select>
          </div>
        ) : scope === "agent" ? (
          <div>
            <Label htmlFor="agent_id">Employee</Label>
            <Select id="agent_id" name="agent_id" required>
              {agents.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
          </div>
        ) : null}
      </div>
      <div className="flex items-center justify-between gap-3">
        <FormMessage result={state} />
        <Button type="submit" size="sm" disabled={pending} className="ml-auto">
          {pending ? "Adding…" : "Add to knowledge"}
        </Button>
      </div>
    </form>
  );
}

export function SourceActions({ slug, id, failed }: { slug: string; id: string; failed: boolean }) {
  const [pending, start] = useTransition();
  const button = "rounded-md p-1.5 text-muted hover:bg-surface-3 hover:text-fg disabled:opacity-50";
  return (
    <div className="flex items-center gap-1">
      {failed ? (
        <button className={button} disabled={pending} aria-label="Try again" onClick={() => start(() => reprocessSource(slug, id).then(() => undefined))}>
          <RefreshCw className="size-4" />
        </button>
      ) : null}
      <button
        className={button}
        disabled={pending}
        aria-label="Delete source"
        onClick={() => {
          if (confirm("Delete this source? AI employees will no longer find it.")) start(() => deleteSource(slug, id).then(() => undefined));
        }}
      >
        <Trash2 className="size-4" />
      </button>
    </div>
  );
}

export function MemoryDelete({ slug, id }: { slug: string; id: string }) {
  const [pending, start] = useTransition();
  return (
    <button
      className="rounded-md p-1.5 text-muted hover:bg-surface-3 hover:text-fg"
      disabled={pending}
      aria-label="Forget"
      onClick={() => start(() => deleteMemory(slug, id).then(() => undefined))}
    >
      <Trash2 className="size-3.5" />
    </button>
  );
}

/** Refresh while any source is still being processed. */
export function PollWhileProcessing({ active }: { active: boolean }) {
  const router = useRouter();
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => router.refresh(), 2500);
    return () => clearInterval(t);
  }, [active, router]);
  return null;
}

export function KnowledgeSearch({ slug }: { slug: string }) {
  const [q, setQ] = useState("");
  const [result, setResult] = useState<SearchResult | { error: string } | null>(null);
  const [pending, start] = useTransition();
  return (
    <div>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (q.trim()) start(async () => setResult(await searchKnowledge(slug, q.trim())));
        }}
      >
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search what your AI employees know" aria-label="Search knowledge" />
        <Button type="submit" variant="secondary" disabled={pending}>
          <Search className="size-4" />
        </Button>
      </form>
      {result && "error" in result ? <p className="mt-3 text-[13px] text-danger">{result.error}</p> : null}
      {result && !("error" in result) ? (
        <div className="mt-4 space-y-3">
          <p className="text-[12px] text-subtle">
            {result.results.length} {result.results.length === 1 ? "passage" : "passages"} · {result.mode === "semantic" ? "semantic search" : "keyword search"}
          </p>
          {result.results.map((r, i) => (
            <div key={i} className="rounded-lg border border-line bg-surface-2 p-3">
              <p className="mb-1 text-[12px] font-medium text-accent">{r.source}</p>
              <p className="line-clamp-4 whitespace-pre-wrap text-[13px] text-muted">{r.content}</p>
            </div>
          ))}
          {result.memories.map((m, i) => (
            <div key={`m${i}`} className="rounded-lg border border-violet/25 bg-violet/5 p-3 text-[13px] text-muted">
              <span className="mr-2 text-[11px] uppercase tracking-wide text-violet">Memory · {m.scope}</span>
              {m.content}
            </div>
          ))}
          {result.results.length === 0 && result.memories.length === 0 ? <p className="text-[13px] text-muted">Nothing found.</p> : null}
        </div>
      ) : null}
    </div>
  );
}
