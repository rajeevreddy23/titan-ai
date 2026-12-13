"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Menu, X } from "lucide-react";
import { Logo } from "@/components/logo";
import { NAV, NAV_GROUPS, isLive } from "@/lib/nav";
import { cn } from "@/lib/cn";
import type { OrgSummary, Profile } from "@/lib/types";
import { OrgSwitcher } from "./org-switcher";
import { UserMenu } from "./user-menu";

type Props = {
  profile: Profile;
  orgs: OrgSummary[];
  current: OrgSummary;
  children: ReactNode;
};

export function AppShell({ profile, orgs, current, children }: Props) {
  const pathname = usePathname();
  // The mobile drawer closes itself on navigation: it is open only for the path it was opened on.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn === pathname;
  const setOpen = (value: boolean) => setOpenOn(value ? pathname : null);

  const sidebar = (
    <nav aria-label="Main" className="flex h-full flex-col">
      <div className="flex h-16 items-center justify-between px-5">
        <Link href={`/o/${current.slug}/overview`}>
          <Logo />
        </Link>
        <button
          className="rounded-md p-1.5 text-muted hover:bg-surface-3 hover:text-fg lg:hidden"
          onClick={() => setOpen(false)}
          aria-label="Close navigation"
        >
          <X className="size-5" />
        </button>
      </div>
      <div className="px-3 pb-3">
        <OrgSwitcher orgs={orgs} current={current} />
      </div>
      <div className="flex-1 overflow-y-auto px-3 pb-6">
        {NAV_GROUPS.map((group) => {
          const items = NAV.filter((s) => s.group === group && (!s.superAdminOnly || profile.is_super_admin));
          return (
            <div key={group} className="mt-5 first:mt-2">
              <p className="px-2.5 pb-1.5 text-[11px] font-medium uppercase tracking-[0.12em] text-subtle">{group}</p>
              <ul className="space-y-0.5">
                {items.map((item) => {
                  const href = `/o/${current.slug}/${item.slug}`;
                  const active = pathname === href || pathname.startsWith(`${href}/`);
                  const Icon = item.icon;
                  return (
                    <li key={item.slug}>
                      <Link
                        href={href}
                        aria-current={active ? "page" : undefined}
                        className={cn(
                          "group relative flex items-center gap-3 rounded-lg px-2.5 py-2 text-[13.5px] transition-colors",
                          active ? "bg-surface-3 text-fg" : "text-muted hover:bg-surface-2 hover:text-fg",
                        )}
                      >
                        {active ? (
                          <motion.span
                            layoutId="nav-active"
                            className="absolute inset-y-1.5 left-0 w-0.5 rounded-full bg-accent"
                            transition={{ type: "spring", stiffness: 500, damping: 40 }}
                          />
                        ) : null}
                        <Icon className={cn("size-4 shrink-0", active ? "text-accent" : "text-subtle group-hover:text-muted")} />
                        <span className="truncate">{item.label}</span>
                        {!isLive(item) ? (
                          <span className="ml-auto text-[10px] font-medium text-subtle">Soon</span>
                        ) : null}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </div>
    </nav>
  );

  return (
    <div className="min-h-dvh">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-line bg-surface/60 lg:block">
        {sidebar}
      </aside>

      <AnimatePresence>
        {open ? (
          <>
            <motion.div
              className="fixed inset-0 z-40 bg-black/60 lg:hidden"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setOpen(false)}
            />
            <motion.aside
              className="fixed inset-y-0 left-0 z-50 w-72 border-r border-line bg-surface lg:hidden"
              initial={{ x: -288 }}
              animate={{ x: 0 }}
              exit={{ x: -288 }}
              transition={{ type: "spring", stiffness: 420, damping: 42 }}
            >
              {sidebar}
            </motion.aside>
          </>
        ) : null}
      </AnimatePresence>

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-line bg-canvas/80 px-4 backdrop-blur-md sm:px-6">
          <button
            className="rounded-md p-1.5 text-muted hover:bg-surface-3 hover:text-fg lg:hidden"
            onClick={() => setOpen(true)}
            aria-label="Open navigation"
          >
            <Menu className="size-5" />
          </button>
          <div className="lg:hidden">
            <Logo withWordmark={false} />
          </div>
          <div className="ml-auto flex items-center gap-2">
            <UserMenu profile={profile} />
          </div>
        </header>
        <motion.main
          key={pathname}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.22, ease: "easeOut" }}
          className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6 lg:px-10"
        >
          {children}
        </motion.main>
      </div>
    </div>
  );
}
