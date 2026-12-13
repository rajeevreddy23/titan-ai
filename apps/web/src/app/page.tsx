import Link from "next/link";
import { ArrowRight, GitBranch, ShieldCheck, Users } from "lucide-react";
import { Logo } from "@/components/logo";
import { buttonClass } from "@/components/ui/button";

const pillars = [
  {
    icon: Users,
    title: "Specialized AI employees",
    body: "Research, engineering, data, marketing, operations and support, each with its own role, tools and boundaries.",
  },
  {
    icon: GitBranch,
    title: "Coordinated by Commander",
    body: "Describe an objective. Commander plans it, assigns work in parallel, verifies results and assembles the deliverable.",
  },
  {
    icon: ShieldCheck,
    title: "Human control built in",
    body: "Read-only by default, approvals for high-impact actions, audit logs and strict organization isolation.",
  },
];

export default function Landing() {
  return (
    <div className="relative min-h-dvh overflow-hidden">
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-0 h-[520px] bg-[radial-gradient(60%_60%_at_50%_0%,rgb(76_141_255/0.14),transparent_70%)]"
      />
      <header className="relative mx-auto flex h-20 max-w-6xl items-center justify-between px-6">
        <Logo />
        <nav className="flex items-center gap-2">
          <Link href="/login" className={buttonClass("ghost", "sm")}>
            Sign in
          </Link>
          <Link href="/signup" className={buttonClass("primary", "sm")}>
            Get started
          </Link>
        </nav>
      </header>

      <main className="relative mx-auto max-w-6xl px-6 pb-24 pt-16 sm:pt-24">
        <p className="text-[12px] font-medium uppercase tracking-[0.2em] text-accent">Autonomous digital workforce</p>
        <h1 className="mt-5 max-w-3xl text-4xl font-semibold leading-[1.1] tracking-tight text-fg sm:text-6xl">
          One platform. Unlimited AI employees. Intelligent workflows.
        </h1>
        <p className="mt-6 max-w-2xl text-lg leading-relaxed text-muted">
          TITAN gives your organization a workforce of specialized AI employees that plan, collaborate and deliver
          complete work, while you stay in command of every decision that matters.
        </p>
        <div className="mt-10 flex flex-wrap gap-3">
          <Link href="/signup" className={buttonClass("primary", "md")}>
            Create your workspace <ArrowRight className="size-4" />
          </Link>
          <Link href="/login" className={buttonClass("secondary", "md")}>
            Sign in
          </Link>
        </div>

        <div className="mt-24 grid gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-3">
          {pillars.map(({ icon: Icon, title, body }) => (
            <div key={title} className="bg-surface p-6">
              <Icon className="size-5 text-accent" />
              <h2 className="mt-4 text-[15px] font-semibold text-fg">{title}</h2>
              <p className="mt-2 text-sm leading-relaxed text-muted">{body}</p>
            </div>
          ))}
        </div>
      </main>
    </div>
  );
}
