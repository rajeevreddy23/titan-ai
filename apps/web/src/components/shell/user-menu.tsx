"use client";

import { useEffect, useRef, useState } from "react";
import { LogOut } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import type { Profile } from "@/lib/types";

export function UserMenu({ profile }: { profile: Profile }) {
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
        aria-label="Account menu"
        className="rounded-full transition-opacity hover:opacity-90"
      >
        <Avatar name={profile.full_name} email={profile.email} />
      </button>
      {open ? (
        <div className="absolute right-0 top-full z-50 mt-2 w-64 rounded-lg border border-line-strong bg-surface-2 p-1 shadow-2xl shadow-black/50">
          <div className="px-3 py-2.5">
            <p className="truncate text-sm font-medium text-fg">{profile.full_name ?? "Your account"}</p>
            <p className="truncate text-[12px] text-muted">{profile.email}</p>
          </div>
          <div className="my-1 border-t border-line" />
          <form action="/auth/signout" method="post">
            <button className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-left text-[13px] text-muted hover:bg-surface-3 hover:text-fg">
              <LogOut className="size-4" /> Sign out
            </button>
          </form>
        </div>
      ) : null}
    </div>
  );
}
