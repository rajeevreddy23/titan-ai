import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { CheckCircle2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { findSection, isLive } from "@/lib/nav";

export async function generateMetadata({ params }: PageProps<"/o/[slug]/[section]">): Promise<Metadata> {
  const { section } = await params;
  return { title: findSection(section)?.label ?? "Not found" };
}

// Sections that later phases deliver. They show what is coming instead of
// placeholder data, so nothing in the product looks real before it is.
export default async function UpcomingSection({ params }: PageProps<"/o/[slug]/[section]">) {
  const { section: slug } = await params;
  const section = findSection(slug);
  if (!section || isLive(section)) notFound();
  const Icon = section.icon;

  return (
    <>
      <PageHeader
        eyebrow={<Badge tone="violet">Arrives in Phase {section.phase}</Badge>}
        title={section.label}
        description={section.summary}
      />
      <Card className="flex flex-col items-center px-6 py-16 text-center">
        <span className="flex size-12 items-center justify-center rounded-xl border border-line bg-surface-2">
          <Icon className="size-5 text-accent" />
        </span>
        <h2 className="mt-5 text-base font-semibold">Not available yet</h2>
        <p className="mt-2 max-w-md text-sm text-muted">
          This part of TITAN is on the roadmap. When it ships, you will be able to:
        </p>
        <ul className="mt-6 space-y-2.5 text-left">
          {section.capabilities.map((capability) => (
            <li key={capability} className="flex items-start gap-2.5 text-sm text-fg">
              <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-subtle" />
              {capability}
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
