"use client";

import { useState, useTransition } from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { createBlankWorkflow, createFromTemplate } from "./actions";

export function NewWorkflowButton({ slug }: { slug: string }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="flex items-center gap-2">
      {error ? <span className="text-[12px] text-danger">{error}</span> : null}
      <Button size="sm" disabled={pending} onClick={() => start(async () => { const r = await createBlankWorkflow(slug); if (r && !r.ok) setError(r.error); })}>
        <Plus className="size-3.5" /> New workflow
      </Button>
    </div>
  );
}

export function TemplateButton({ slug, template }: { slug: string; template: string }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  return (
    <>
      <Button size="sm" variant="secondary" disabled={pending} onClick={() => start(async () => { const r = await createFromTemplate(slug, template); if (r && !r.ok) setError(r.error); })}>
        {pending ? "Creating…" : "Use template"}
      </Button>
      {error ? <p className="mt-2 text-[12px] text-danger">{error}</p> : null}
    </>
  );
}
