"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Check, ChevronsUpDown, Plus } from "lucide-react";
import { ROLE_LABEL, type OrgSummary } from "@/lib/types";
import { cn } from "@/lib/cn";

export function OrgSwitcher({ orgs, current }: { orgs: OrgSummary[]; current: OrgSummary }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const close = (event: MouseEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="listbox"
        className="flex w-full items-center gap-3 rounded-lg border border-line bg-surface-2 px-2.5 py-2 text-left transition-colors hover:border-line-strong"
      >
        <span className="flex size-7 items-center justify-center rounded-md bg-gradient-to-br from-accent/30 to-violet/30 text-xs font-semibold text-fg">
          {current.name.slice(0, 1).toUpperCase()}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[13px] font-medium text-fg">{current.name}</span>
          <span className="block text-[11px] text-subtle">{ROLE_LABEL[current.role]}</span>
        </span>
        <ChevronsUpDown className="size-4 text-subtle" />
      </button>
      {open ? (
        <div
          role="listbox"
          className="absolute inset-x-0 top-full z-50 mt-1.5 overflow-hidden rounded-lg border border-line-strong bg-surface-2 p-1 shadow-2xl shadow-black/50"
        >
          {orgs.map((org) => (
            <Link
              key={org.id}
              href={`/o/${org.slug}/overview`}
              role="option"
              aria-selected={org.id === current.id}
              className={cn(
                "flex items-center gap-2 rounded-md px-2.5 py-2 text-[13px] hover:bg-surface-3",
                org.id === current.id ? "text-fg" : "text-muted",
              )}
              onClick={() => setOpen(false)}
            >
              <span className="flex-1 truncate">{org.name}</span>
              {org.id === current.id ? <Check className="size-4 text-accent" /> : null}
            </Link>
          ))}
          <div className="my-1 border-t border-line" />
          <Link
            href="/onboarding"
            className="flex items-center gap-2 rounded-md px-2.5 py-2 text-[13px] text-muted hover:bg-surface-3 hover:text-fg"
          >
            <Plus className="size-4" /> New organization
          </Link>
        </div>
      ) : null}
    </div>
  );
}
