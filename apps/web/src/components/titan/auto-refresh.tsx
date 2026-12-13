"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Pause, Play } from "lucide-react";
import { Button } from "@/components/ui/button";

/** Re-renders the server page on an interval while the tab is visible. */
export function AutoRefresh({ seconds }: { seconds: number }) {
  const router = useRouter();
  const [on, setOn] = useState(true);
  useEffect(() => {
    if (!on) return;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") router.refresh();
    }, seconds * 1000);
    return () => clearInterval(timer);
  }, [on, seconds, router]);
  return (
    <Button variant="secondary" size="sm" onClick={() => setOn((v) => !v)} aria-pressed={on}>
      {on ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
      {on ? "Live" : "Paused"}
    </Button>
  );
}
