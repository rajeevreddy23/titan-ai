import Link from "next/link";
import { Logo } from "@/components/logo";
import { buttonClass } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center px-6 text-center">
      <Logo />
      <p className="mt-10 text-[12px] font-medium uppercase tracking-[0.2em] text-subtle">404</p>
      <h1 className="mt-3 text-xl font-semibold">Nothing here</h1>
      <p className="mt-2 max-w-sm text-sm text-muted">
        This page does not exist, or you are not a member of the organization it belongs to.
      </p>
      <Link href="/app" className={buttonClass("secondary", "md", "mt-6")}>
        Back to your workspace
      </Link>
    </div>
  );
}
