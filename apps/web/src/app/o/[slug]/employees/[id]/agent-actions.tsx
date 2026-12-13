"use client";

import { useState, useTransition } from "react";
import { Copy, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { deleteAgent, duplicateAgent } from "../../workforce-actions";

export function AgentActions({ slug, id }: { slug: string; id: string }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="flex items-center gap-2">
      {error ? <span className="text-[12px] text-danger">{error}</span> : null}
      <Button
        variant="secondary"
        size="sm"
        disabled={pending}
        onClick={() =>
          start(async () => {
            const r = await duplicateAgent(slug, id);
            if (!r.ok) setError(r.error);
          })
        }
      >
        <Copy className="size-3.5" /> Duplicate
      </Button>
      <Button
        variant="danger"
        size="sm"
        disabled={pending}
        onClick={() => {
          if (!confirm("Delete this employee? Its task history stays, but it can no longer be assigned work.")) return;
          start(async () => {
            const r = await deleteAgent(slug, id);
            if (!r.ok) setError(r.error);
          });
        }}
      >
        <Trash2 className="size-3.5" /> Delete
      </Button>
    </div>
  );
}
