"use client";

import { useActionState, useState, useTransition } from "react";
import { Copy, Check } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FormMessage, Input, Label, Select } from "@/components/ui/field";
import type { ActionResult } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { canManageRole, ROLE_LABEL, type Invitation, type Member, type OrgRole } from "@/lib/types";
import {
  changeRole,
  createInvitation,
  deleteOrganization,
  leaveOrganization,
  removeMember,
  renameOrganization,
  revokeInvitation,
} from "./actions";
import type { InvitationCreatedResponse } from "./types";

const ROLES = Object.keys(ROLE_LABEL) as OrgRole[];

export function RenameForm({ slug, name, canEdit }: { slug: string; name: string; canEdit: boolean }) {
  const [state, action, pending] = useActionState(renameOrganization.bind(null, slug), null);
  return (
    <form action={action} className="flex flex-col gap-3 p-5 sm:flex-row sm:items-end">
      <div className="flex-1">
        <Label htmlFor="org-name">Organization name</Label>
        <Input id="org-name" name="name" defaultValue={name} minLength={2} maxLength={80} required disabled={!canEdit} />
      </div>
      <div className="flex flex-1 flex-col">
        <Label htmlFor="org-slug">Workspace URL</Label>
        <Input id="org-slug" value={`/o/${slug}`} disabled readOnly />
      </div>
      {canEdit ? (
        <Button type="submit" variant="secondary" disabled={pending}>
          Save
        </Button>
      ) : null}
      <div className="sm:hidden">
        <FormMessage result={state} />
      </div>
    </form>
  );
}

export function MembersTable({
  slug,
  members,
  me,
  myRole,
}: {
  slug: string;
  members: Member[];
  me: string;
  myRole: OrgRole;
}) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);

  const run = (fn: () => Promise<ActionResult>) =>
    start(async () => {
      const result = await fn();
      setError(result.ok ? null : result.error);
    });

  return (
    <div>
      {error ? <p className="border-b border-line bg-danger/10 px-5 py-2.5 text-[13px] text-danger">{error}</p> : null}
      <ul className="divide-y divide-line">
        {members.map((m) => {
          const isMe = m.user_id === me;
          const manageable = !isMe && canManageRole(myRole, m.role);
          return (
            <li key={m.user_id} className="flex flex-wrap items-center gap-3 px-5 py-3.5">
              <Avatar name={m.full_name} email={m.email} />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-fg">
                  {m.full_name ?? m.email} {isMe ? <span className="text-muted">(you)</span> : null}
                </p>
                <p className="truncate text-[12px] text-muted">
                  {m.email} · joined {formatDate(m.joined_at)}
                </p>
              </div>
              {manageable ? (
                <>
                  <Select
                    aria-label={`Role for ${m.email}`}
                    className="h-8 w-32 text-[13px]"
                    value={m.role}
                    disabled={pending}
                    onChange={(e) => run(() => changeRole(slug, m.user_id, e.target.value))}
                  >
                    {ROLES.filter((r) => canManageRole(myRole, r)).map((r) => (
                      <option key={r} value={r}>
                        {ROLE_LABEL[r]}
                      </option>
                    ))}
                  </Select>
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={pending}
                    onClick={() => {
                      if (confirm(`Remove ${m.email} from this organization?`)) {
                        run(() => removeMember(slug, m.user_id));
                      }
                    }}
                  >
                    Remove
                  </Button>
                </>
              ) : (
                <Badge tone={m.role === "owner" ? "violet" : m.role === "admin" ? "accent" : "neutral"}>
                  {ROLE_LABEL[m.role]}
                </Badge>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function InviteForm({ slug, myRole }: { slug: string; myRole: OrgRole }) {
  const [state, action, pending] = useActionState(createInvitation.bind(null, slug), null);
  const [copied, setCopied] = useState(false);
  const created = state?.ok ? (state.data as InvitationCreatedResponse) : null;
  const roles = ROLES.filter((r) => r !== "owner" && canManageRole(myRole, r));

  return (
    <div className="p-5">
      <form action={action} className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <div className="flex-1">
          <Label htmlFor="invite-email">Email</Label>
          <Input id="invite-email" name="email" type="email" required placeholder="colleague@company.com" />
        </div>
        <div className="sm:w-40">
          <Label htmlFor="invite-role">Role</Label>
          <Select id="invite-role" name="role" defaultValue="employee">
            {roles.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABEL[r]}
              </option>
            ))}
          </Select>
        </div>
        <Button type="submit" disabled={pending}>
          {pending ? "Inviting…" : "Create invite"}
        </Button>
      </form>
      {state && !state.ok ? <p className="mt-3 text-[13px] text-danger">{state.error}</p> : null}
      {created ? (
        <div className="mt-4 rounded-lg border border-accent/25 bg-accent/5 p-4">
          <p className="text-[13px] text-fg">
            Invite link for <strong>{created.email}</strong>. Copy it now and send it to them: for security it is shown
            only once. Email delivery arrives with the notifications phase.
          </p>
          <div className="mt-3 flex gap-2">
            <Input readOnly value={created.accept_url} className="font-mono text-[12px]" onFocus={(e) => e.target.select()} />
            <Button
              type="button"
              variant="secondary"
              onClick={async () => {
                await navigator.clipboard.writeText(created.accept_url);
                setCopied(true);
                setTimeout(() => setCopied(false), 2000);
              }}
            >
              {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
              {copied ? "Copied" : "Copy"}
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export function InvitationList({ slug, invitations }: { slug: string; invitations: Invitation[] }) {
  const [pending, start] = useTransition();
  if (!invitations.length) {
    return <p className="border-t border-line px-5 py-4 text-[13px] text-muted">No pending invitations.</p>;
  }
  return (
    <ul className="divide-y divide-line border-t border-line">
      {invitations.map((inv) => (
        <li key={inv.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm text-fg">{inv.email}</p>
            <p className="text-[12px] text-muted">
              {ROLE_LABEL[inv.role]} · expires {formatDate(inv.expires_at)}
              {inv.invited_by_email ? ` · by ${inv.invited_by_email}` : ""}
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            disabled={pending}
            onClick={() => start(async () => void (await revokeInvitation(slug, inv.id)))}
          >
            Revoke
          </Button>
        </li>
      ))}
    </ul>
  );
}

export function DangerZone({ slug, me, isOwner }: { slug: string; me: string; isOwner: boolean }) {
  const [state, action, pending] = useActionState(deleteOrganization.bind(null, slug), null);
  const [leaving, start] = useTransition();
  const [leaveError, setLeaveError] = useState<string | null>(null);

  return (
    <div className="divide-y divide-line">
      <div className="flex flex-wrap items-center gap-4 p-5">
        <div className="flex-1">
          <p className="text-sm font-medium text-fg">Leave organization</p>
          <p className="text-[13px] text-muted">You will lose access until someone invites you again.</p>
          {leaveError ? <p className="mt-1 text-[13px] text-danger">{leaveError}</p> : null}
        </div>
        <Button
          variant="danger"
          size="sm"
          disabled={leaving}
          onClick={() => {
            if (confirm("Leave this organization?")) {
              start(async () => {
                const result = await leaveOrganization(slug, me);
                if (!result.ok) setLeaveError(result.error);
              });
            }
          }}
        >
          Leave
        </Button>
      </div>
      {isOwner ? (
        <form action={action} className="flex flex-col gap-3 p-5 sm:flex-row sm:items-end">
          <div className="flex-1">
            <p className="text-sm font-medium text-fg">Delete organization</p>
            <p className="mb-3 text-[13px] text-muted">
              Permanently deletes the organization and everything in it. Type <code className="text-fg">{slug}</code> to
              confirm.
            </p>
            <Input name="confirm" aria-label="Confirm workspace URL" autoComplete="off" />
            <div className="mt-2">
              <FormMessage result={state} />
            </div>
          </div>
          <Button variant="danger" disabled={pending}>
            Delete organization
          </Button>
        </form>
      ) : null}
    </div>
  );
}
