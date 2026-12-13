"use client";

import { useActionState, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/field";
import { slugify } from "@/lib/format";
import { createOrganization } from "./actions";

export function CreateOrgForm() {
  const [state, action, pending] = useActionState(createOrganization, null);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);

  return (
    <form action={action} className="space-y-5">
      <div>
        <Label htmlFor="name">Organization name</Label>
        <Input
          id="name"
          name="name"
          required
          minLength={2}
          maxLength={80}
          placeholder="Acme Labs"
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            if (!slugTouched) setSlug(slugify(e.target.value));
          }}
        />
      </div>
      <div>
        <Label htmlFor="slug">Workspace URL</Label>
        <div className="flex items-center rounded-lg border border-line bg-canvas/60 focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20">
          <span className="pl-3 text-sm text-subtle">titan.ai/o/</span>
          <input
            id="slug"
            name="slug"
            required
            pattern="[a-z0-9][a-z0-9\-]{1,46}[a-z0-9]"
            title="3 to 48 lowercase letters, numbers or hyphens"
            className="h-10 min-w-0 flex-1 bg-transparent pr-3 text-sm text-fg outline-none"
            value={slug}
            onChange={(e) => {
              setSlugTouched(true);
              setSlug(e.target.value.toLowerCase());
            }}
          />
        </div>
      </div>
      {state?.error ? <p className="text-[13px] text-danger">{state.error}</p> : null}
      <Button type="submit" className="w-full" disabled={pending}>
        {pending ? "Creating…" : "Create organization"}
      </Button>
    </form>
  );
}
