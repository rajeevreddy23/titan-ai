"use client";

import { useState, useTransition } from "react";
import { CreditCard, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { openPortal, startCheckout } from "./actions";

export function CheckoutButton({ slug, planId, label }: { slug: string; planId: string; label: string }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="space-y-1.5">
      <Button
        size="sm"
        className="w-full"
        disabled={pending}
        onClick={() =>
          start(async () => {
            const r = await startCheckout(slug, planId);
            if (r && !r.ok) setError(r.error);
          })
        }
      >
        <CreditCard className="size-4" /> {pending ? "Opening checkout…" : label}
      </Button>
      {error ? <p className="text-[12px] text-danger">{error}</p> : null}
    </div>
  );
}

export function PortalButton({ slug }: { slug: string }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="space-y-1.5">
      <Button
        size="sm"
        variant="secondary"
        disabled={pending}
        onClick={() =>
          start(async () => {
            const r = await openPortal(slug);
            if (r && !r.ok) setError(r.error);
          })
        }
      >
        <ExternalLink className="size-4" /> {pending ? "Opening…" : "Manage subscription and invoices"}
      </Button>
      {error ? <p className="text-[12px] text-danger">{error}</p> : null}
    </div>
  );
}
