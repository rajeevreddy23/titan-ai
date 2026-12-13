"use client";

import { useActionState, useTransition } from "react";
import { Archive, ArchiveRestore } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FormMessage, Input, Label } from "@/components/ui/field";
import type { ActionResult } from "@/lib/api";
import { createProject, setProjectStatus } from "../workforce-actions";

export function NewProjectForm({ slug }: { slug: string }) {
  const [state, action, pending] = useActionState<ActionResult | null, FormData>(createProject.bind(null, slug), null);
  return (
    <form action={action} className="space-y-3">
      <div>
        <Label htmlFor="project-name">New project</Label>
        <Input id="project-name" name="name" required maxLength={200} placeholder="Q1 market expansion" />
      </div>
      <Input name="description" maxLength={4000} placeholder="Short description (optional)" aria-label="Description" />
      <div className="flex items-center justify-between">
        <FormMessage result={state} />
        <Button size="sm" type="submit" disabled={pending} className="ml-auto">
          {pending ? "Creating…" : "Create project"}
        </Button>
      </div>
    </form>
  );
}

export function ProjectStatusButton({ slug, id, status }: { slug: string; id: string; status: "active" | "archived" }) {
  const [pending, start] = useTransition();
  const next = status === "active" ? "archived" : "active";
  return (
    <Button variant="ghost" size="sm" disabled={pending} onClick={() => start(() => setProjectStatus(slug, id, next).then(() => undefined))}>
      {status === "active" ? <Archive className="size-3.5" /> : <ArchiveRestore className="size-3.5" />}
      {status === "active" ? "Archive" : "Restore"}
    </Button>
  );
}
