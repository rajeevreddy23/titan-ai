"use client";

import { useState, useTransition } from "react";
import { Check, UserPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { hireTemplate } from "../workforce-actions";

export function HireButton({ slug, template }: { slug: string; template: string }) {
  const [pending, start] = useTransition();
  const [result, setResult] = useState<{ ok: boolean; error?: string } | null>(null);
  return (
    <div className="flex items-center gap-2">
      {result && !result.ok ? <span className="max-w-40 text-right text-[11.5px] text-danger">{result.error}</span> : null}
      <Button size="sm" variant={result?.ok ? "secondary" : "primary"} disabled={pending} onClick={() => start(async () => setResult(await hireTemplate(slug, template)))}>
        {result?.ok ? <Check className="size-3.5" /> : <UserPlus className="size-3.5" />}
        {pending ? "Hiring…" : result?.ok ? "Hired" : "Hire"}
      </Button>
    </div>
  );
}
