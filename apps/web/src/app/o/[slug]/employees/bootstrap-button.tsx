"use client";

import { useTransition } from "react";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { bootstrapWorkforce } from "../workforce-actions";

export function BootstrapButton({ slug }: { slug: string }) {
  const [pending, start] = useTransition();
  return (
    <Button size="sm" disabled={pending} onClick={() => start(() => bootstrapWorkforce(slug).then(() => undefined))}>
      <Sparkles className="size-3.5" /> {pending ? "Hiring…" : "Hire the starter team"}
    </Button>
  );
}
