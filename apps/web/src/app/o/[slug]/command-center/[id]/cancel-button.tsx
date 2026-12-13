"use client";

import { useTransition } from "react";
import { Square } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cancelObjective } from "../../workforce-actions";

export function CancelButton({ slug, id }: { slug: string; id: string }) {
  const [pending, start] = useTransition();
  return (
    <Button
      variant="secondary"
      size="sm"
      disabled={pending}
      onClick={() => {
        if (confirm("Cancel this objective? Running tasks stop and pending tasks will not start.")) start(() => cancelObjective(slug, id).then(() => undefined));
      }}
    >
      <Square className="size-3.5" /> {pending ? "Cancelling…" : "Cancel"}
    </Button>
  );
}
