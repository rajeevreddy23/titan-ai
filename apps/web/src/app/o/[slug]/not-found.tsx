import Link from "next/link";
import { buttonClass } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
      <p className="text-[12px] font-medium uppercase tracking-[0.2em] text-subtle">404</p>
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
