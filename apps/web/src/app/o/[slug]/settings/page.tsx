import type { Metadata } from "next";
import { Card, CardHeader } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { getOrg, getProfile } from "@/lib/org";
import { atLeast, type AuditEntry, type Invitation, type Member } from "@/lib/types";
import { DangerZone, InvitationList, InviteForm, MembersTable, RenameForm } from "./components";

export const metadata: Metadata = { title: "Organization settings" };

function describe(entry: AuditEntry) {
  const m = entry.metadata as Record<string, string | undefined>;
  switch (entry.action) {
    case "organization.created":
      return `created the organization`;
    case "organization.renamed":
      return `renamed the organization to “${m.to}”`;
    case "member.role_changed":
      return `changed ${m.email}'s role from ${m.from} to ${m.to}`;
    case "member.removed":
      return `removed a member`;
    case "member.left":
      return `left the organization`;
    case "invitation.created":
      return `invited ${m.email} as ${m.role}`;
    case "invitation.revoked":
      return `revoked an invitation`;
    case "invitation.accepted":
      return `joined via invitation`;
    default:
      return entry.action;
  }
}

export default async function SettingsPage({ params }: PageProps<"/o/[slug]/settings">) {
  const { slug } = await params;
  const [org, profile, members] = await Promise.all([
    getOrg(slug),
    getProfile(),
    api<Member[]>(`/organizations/${slug}/members`),
  ]);
  const role = org.organization.role;
  const isAdmin = atLeast(role, "admin");
  const [invitations, audit] = isAdmin
    ? await Promise.all([
        api<Invitation[]>(`/organizations/${slug}/invitations`),
        api<AuditEntry[]>(`/organizations/${slug}/audit-logs?limit=25`),
      ])
    : [[], []];

  return (
    <>
      <PageHeader title="Organization settings" description="Members, roles, invitations and the audit trail." />
      <div className="space-y-6">
        <Card>
          <CardHeader title="General" />
          <RenameForm slug={slug} name={org.organization.name} canEdit={isAdmin} />
        </Card>

        <Card>
          <CardHeader
            title="Members"
            description={`${org.member_count} of ${org.subscription.plan.limits.members < 0 ? "unlimited" : org.subscription.plan.limits.members} seats on ${org.subscription.plan.name}`}
          />
          <MembersTable slug={slug} members={members} me={profile.id} myRole={role} />
        </Card>

        {isAdmin ? (
          <Card>
            <CardHeader title="Invitations" description="Invite people by email. Links expire after 7 days." />
            <InviteForm slug={slug} myRole={role} />
            <InvitationList slug={slug} invitations={invitations} />
          </Card>
        ) : null}

        {isAdmin ? (
          <Card>
            <CardHeader title="Audit log" description="The 25 most recent changes in this organization." />
            {audit.length ? (
              <ol className="divide-y divide-line">
                {audit.map((entry) => (
                  <li key={entry.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 px-5 py-3 text-[13px]">
                    <span className="text-fg">
                      <span className="font-medium">{entry.actor_email ?? "Someone"}</span> {describe(entry)}
                    </span>
                    <time className="ml-auto text-subtle tabular-nums" dateTime={entry.created_at}>
                      {formatDateTime(entry.created_at)}
                    </time>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="px-5 py-4 text-[13px] text-muted">No activity yet.</p>
            )}
          </Card>
        ) : null}

        <Card className="border-danger/20">
          <CardHeader title="Danger zone" />
          <DangerZone slug={slug} me={profile.id} isOwner={role === "owner"} />
        </Card>
      </div>
    </>
  );
}
