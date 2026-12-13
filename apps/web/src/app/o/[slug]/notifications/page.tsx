import type { Metadata } from "next";
import Link from "next/link";
import { Bell } from "lucide-react";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/titan/status";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { relativeTime, type Notification } from "@/lib/titan";
import { PushSettings } from "@/components/pwa/push-settings";
import { MarkAllRead } from "./mark-read";

export const metadata: Metadata = { title: "Notifications" };

export default async function NotificationsPage({ params }: PageProps<"/o/[slug]/notifications">) {
  const { slug } = await params;
  const data = await api<{ items: Notification[]; unread: number }>(
    `/organizations/${encodeURIComponent(slug)}/notifications?limit=200`,
  );
  return (
    <>
      <PageHeader
        title="Notifications"
        description="Completed objectives, failures and approval requests."
        actions={data.unread > 0 ? <MarkAllRead slug={slug} /> : null}
      />
      <Card className="mb-6 px-5 py-4">
        <PushSettings />
      </Card>
      <Card>
        {data.items.length === 0 ? (
          <EmptyState icon={Bell} title="You're all caught up" />
        ) : (
          <ul className="divide-y divide-line">
            {data.items.map((n) => {
              const body = (
                <div className="flex gap-3">
                  <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", n.read ? "bg-transparent" : "bg-accent")} />
                  <div className="min-w-0 flex-1">
                    <p className={cn("text-[13.5px]", n.read ? "text-muted" : "font-medium")}>{n.title}</p>
                    {n.body ? <p className="mt-0.5 line-clamp-2 text-[12.5px] text-muted">{n.body}</p> : null}
                  </div>
                  <span className="shrink-0 text-[11.5px] text-subtle">{relativeTime(n.created_at)}</span>
                </div>
              );
              return (
                <li key={n.id}>
                  {n.link?.startsWith("/") ? (
                    <Link href={`/o/${slug}${n.link}`} className="block px-5 py-3.5 hover:bg-surface-2">
                      {body}
                    </Link>
                  ) : (
                    <div className="px-5 py-3.5">{body}</div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </>
  );
}
