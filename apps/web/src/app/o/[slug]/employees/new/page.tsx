import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { api } from "@/lib/api";
import { getOrg } from "@/lib/org";
import type { AiModel, ToolInfo } from "@/lib/titan";
import { atLeast } from "@/lib/types";
import { StudioForm } from "../studio-form";

export const metadata: Metadata = { title: "New AI employee" };

export default async function NewEmployee({ params }: PageProps<"/o/[slug]/employees/new">) {
  const { slug } = await params;
  const [org, models, tools] = await Promise.all([getOrg(slug), api<AiModel[]>("/models"), api<ToolInfo[]>("/tools")]);
  if (!atLeast(org.organization.role, "manager")) redirect(`/o/${slug}/employees`);
  return (
    <>
      <PageHeader title="Employee studio" description="Design a custom AI employee for your organization." />
      <Card className="px-6">
        <StudioForm slug={slug} agent={null} models={models} tools={tools} disabled={false} />
      </Card>
    </>
  );
}
