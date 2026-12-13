import { initials } from "@/lib/format";
import { cn } from "@/lib/cn";

export function Avatar({ name, email, size = "md" }: { name: string | null; email: string; size?: "sm" | "md" }) {
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-full border border-line bg-surface-3 font-medium text-fg",
        size === "sm" ? "size-7 text-[11px]" : "size-9 text-xs",
      )}
    >
      {initials(name, email)}
    </span>
  );
}
