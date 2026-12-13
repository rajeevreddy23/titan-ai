"use client";

import { useState, useTransition } from "react";
import { Check, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { decideApproval } from "@/app/o/[slug]/workforce-actions";

export function ApprovalButtons({ slug, id, canDecide }: { slug: string; id: string; canDecide: boolean }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  if (!canDecide) return <p className="text-[12px] text-muted">A manager or above must decide.</p>;
  const decide = (decision: "approved" | "rejected") =>
    start(async () => {
      const result = await decideApproval(slug, id, decision, note);
      setError(result.ok ? null : result.error);
    });
  return (
    <div className="space-y-2">
      <input
        value={note}
        onChange={(e) => setNote(e.target.value)}
        placeholder="Optional note for the employee"
        maxLength={1000}
        className="h-8 w-full rounded-md border border-line bg-canvas/60 px-2.5 text-[12.5px] placeholder:text-subtle focus:border-accent focus:outline-none"
      />
      <div className="flex gap-2">
        <Button size="sm" onClick={() => decide("approved")} disabled={pending}>
          <Check className="size-3.5" /> Approve
        </Button>
        <Button size="sm" variant="danger" onClick={() => decide("rejected")} disabled={pending}>
          <X className="size-3.5" /> Reject
        </Button>
      </div>
      {error ? <p className="text-[12px] text-danger">{error}</p> : null}
    </div>
  );
}
