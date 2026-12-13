import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/logo";
import { Card } from "@/components/ui/card";
import { CreateOrgForm } from "./create-org-form";

export const metadata: Metadata = { title: "Create organization" };

export default function Onboarding() {
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="mx-auto flex h-20 w-full max-w-6xl items-center px-6">
        <Link href="/app">
          <Logo />
        </Link>
      </header>
      <main className="flex flex-1 justify-center px-6 pb-24 pt-10 sm:pt-16">
        <div className="w-full max-w-md">
          <p className="text-[12px] font-medium uppercase tracking-[0.2em] text-accent">Step 1 of 1</p>
          <h1 className="mt-3 text-2xl font-semibold tracking-tight">Create your organization</h1>
          <p className="mt-2 text-sm text-muted">
            An organization is the workspace your AI employees, workflows and knowledge belong to. You can invite your
            team next.
          </p>
          <Card className="mt-8 p-6">
            <CreateOrgForm />
          </Card>
        </div>
      </main>
    </div>
  );
}
