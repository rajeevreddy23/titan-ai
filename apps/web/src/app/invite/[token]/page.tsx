import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Logo } from "@/components/logo";
import { Card } from "@/components/ui/card";
import { buttonClass } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";

export const metadata: Metadata = { title: "Join organization" };

async function accept(token: string) {
  "use server";
  const result = await api<{ organization_slug: string }>("/invitations/accept", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
  redirect(`/o/${result.organization_slug}/overview`);
}

export default async function InvitePage({ params, searchParams }: PageProps<"/invite/[token]">) {
  const { token } = await params;
  const { error } = await searchParams;

  async function acceptAction() {
    "use server";
    try {
      await accept(token);
    } catch (e) {
      if (e instanceof ApiError) {
        redirect(`/invite/${token}?error=${encodeURIComponent(e.message)}`);
      }
      throw e;
    }
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="mx-auto flex h-20 w-full max-w-6xl items-center px-6">
        <Logo />
      </header>
      <main className="flex flex-1 justify-center px-6 pt-16">
        <Card className="h-fit w-full max-w-md p-8">
          <h1 className="text-xl font-semibold tracking-tight">You have been invited to TITAN</h1>
          <p className="mt-2 text-sm text-muted">
            Accept to join the organization with the role you were invited with. The invitation only works for the
            email address it was sent to.
          </p>
          {typeof error === "string" ? (
            <p className="mt-5 rounded-lg border border-danger/25 bg-danger/10 p-3 text-[13px] text-danger">{error}</p>
          ) : null}
          <form action={acceptAction} className="mt-6 flex gap-2">
            <button className={buttonClass("primary")}>Accept invitation</button>
            <Link href="/app" className={buttonClass("ghost")}>
              Not now
            </Link>
          </form>
        </Card>
      </main>
    </div>
  );
}
