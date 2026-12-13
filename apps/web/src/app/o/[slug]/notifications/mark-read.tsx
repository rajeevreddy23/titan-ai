"use client";

import { useTransition } from "react";
import { CheckCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { markNotificationsRead } from "../workforce-actions";

export function MarkAllRead({ slug }: { slug: string }) {
  const [pending, start] = useTransition();
  return (
    <Button variant="secondary" size="sm" disabled={pending} onClick={() => start(() => markNotificationsRead(slug).then(() => undefined))}>
      <CheckCheck className="size-3.5" /> Mark all read
    </Button>
  );
}
