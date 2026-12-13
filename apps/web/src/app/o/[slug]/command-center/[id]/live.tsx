"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { AlertTriangle, CircleDot, Info } from "lucide-react";
import { cn } from "@/lib/cn";
import type { LogEntry } from "@/lib/titan";

/** Streams execution events from the API and refreshes server data on status changes. */
export function LiveLog({ slug, id, initial, active }: { slug: string; id: string; initial: LogEntry[]; active: boolean }) {
  const router = useRouter();
  const [logs, setLogs] = useState(initial);
  const [connected, setConnected] = useState(false);
  const lastId = useRef(initial.at(-1)?.id ?? 0);
  const refreshTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const list = useRef<HTMLOListElement>(null);

  useEffect(() => {
    if (!active) return;
    const source = new EventSource(`/api/titan/organizations/${slug}/objectives/${id}/events?after=${lastId.current}`);
    const refresh = () => {
      if (refreshTimer.current) return;
      refreshTimer.current = setTimeout(() => {
        refreshTimer.current = null;
        router.refresh();
      }, 400);
    };
    source.onopen = () => setConnected(true);
    source.addEventListener("log", (event) => {
      const entry = JSON.parse((event as MessageEvent).data) as LogEntry;
      if (entry.id <= lastId.current) return;
      lastId.current = entry.id;
      setLogs((prev) => [...prev, entry]);
    });
    source.addEventListener("status", refresh);
    source.addEventListener("done", () => {
      source.close();
      setConnected(false);
      router.refresh();
    });
    source.onerror = () => setConnected(false);
    return () => {
      source.close();
      if (refreshTimer.current) clearTimeout(refreshTimer.current);
    };
  }, [slug, id, active, router]);

  useEffect(() => {
    // Scroll only the log itself, never the page.
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [logs.length]);

  return (
    <div>
      <div className="flex items-center justify-between border-b border-line px-5 py-3">
        <h2 className="text-sm font-semibold">Execution log</h2>
        {active ? (
          <span className={cn("flex items-center gap-1.5 text-[11px]", connected ? "text-success" : "text-subtle")}>
            <span className={cn("size-1.5 rounded-full", connected ? "bg-success" : "bg-subtle")} />
            {connected ? "Live" : "Connecting…"}
          </span>
        ) : null}
      </div>
      <ol ref={list} className="max-h-[520px] space-y-0.5 overflow-y-auto p-3 font-mono text-[12px]">
        {logs.length === 0 ? <li className="px-2 py-1 text-subtle">Waiting for the first event…</li> : null}
        {logs.map((entry) => {
          const Icon = entry.level === "error" ? AlertTriangle : entry.level === "warning" ? AlertTriangle : entry.event.startsWith("tool") ? CircleDot : Info;
          return (
            <li key={entry.id} className="flex gap-2 rounded px-2 py-1 hover:bg-surface-2">
              <span className="shrink-0 text-subtle">{new Date(entry.created_at).toLocaleTimeString()}</span>
              <Icon
                className={cn(
                  "mt-0.5 size-3.5 shrink-0",
                  entry.level === "error" ? "text-danger" : entry.level === "warning" ? "text-warning" : "text-subtle",
                )}
              />
              <span className="min-w-0 break-words text-muted">
                {entry.agent_name ? <span className="text-fg">{entry.agent_name}: </span> : null}
                {entry.message}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
