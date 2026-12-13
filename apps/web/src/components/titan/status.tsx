import type { ReactNode } from "react";
import {
  Bot,
  BrainCircuit,
  Code2,
  Crown,
  Database,
  Headphones,
  LineChart,
  Megaphone,
  Search,
  ShieldCheck,
  Briefcase,
  type LucideIcon,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/cn";
import type { Department, TaskStatus } from "@/lib/titan";

const STATUS: Record<TaskStatus, { label: string; tone: "neutral" | "accent" | "violet" | "success" | "warning" | "danger" }> = {
  pending: { label: "Pending", tone: "neutral" },
  planning: { label: "Planning", tone: "violet" },
  assigned: { label: "Assigned", tone: "neutral" },
  running: { label: "Running", tone: "accent" },
  waiting_for_approval: { label: "Needs approval", tone: "warning" },
  completed: { label: "Completed", tone: "success" },
  failed: { label: "Failed", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export function StatusBadge({ status }: { status: TaskStatus }) {
  const s = STATUS[status] ?? { label: status, tone: "neutral" as const };
  return (
    <Badge tone={s.tone}>
      {status === "running" || status === "planning" ? (
        <span className="relative flex size-1.5">
          <span className="absolute inline-flex size-full animate-ping rounded-full bg-current opacity-60" />
          <span className="relative inline-flex size-1.5 rounded-full bg-current" />
        </span>
      ) : null}
      {s.label}
    </Badge>
  );
}

const DEPT_ICON: Record<Department, LucideIcon> = {
  command: Crown,
  research: Search,
  engineering: Code2,
  data: Database,
  marketing: Megaphone,
  operations: Briefcase,
  customer_experience: Headphones,
  quality_security: ShieldCheck,
  custom: Bot,
};

const DEPT_TINT: Record<Department, string> = {
  command: "text-violet bg-violet/10 border-violet/25",
  research: "text-accent bg-accent/10 border-accent/25",
  engineering: "text-[#5ad1c9] bg-[#5ad1c9]/10 border-[#5ad1c9]/25",
  data: "text-[#7cc4ff] bg-[#7cc4ff]/10 border-[#7cc4ff]/25",
  marketing: "text-[#f08ac0] bg-[#f08ac0]/10 border-[#f08ac0]/25",
  operations: "text-warning bg-warning/10 border-warning/25",
  customer_experience: "text-success bg-success/10 border-success/25",
  quality_security: "text-danger bg-danger/10 border-danger/25",
  custom: "text-muted bg-surface-3 border-line",
};

export function AgentAvatar({ department, size = "md" }: { department: Department | null; size?: "sm" | "md" | "lg" }) {
  const dept = department ?? "custom";
  const Icon = DEPT_ICON[dept] ?? (dept === "data" ? LineChart : BrainCircuit);
  return (
    <span
      className={cn(
        "flex shrink-0 items-center justify-center rounded-lg border",
        DEPT_TINT[dept],
        size === "sm" ? "size-7" : size === "lg" ? "size-11" : "size-9",
      )}
    >
      <Icon className={size === "sm" ? "size-3.5" : size === "lg" ? "size-5" : "size-4"} />
    </span>
  );
}

export function EmptyState({ icon: Icon, title, children }: { icon: LucideIcon; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-6 py-14 text-center">
      <span className="flex size-11 items-center justify-center rounded-xl border border-line bg-surface-2">
        <Icon className="size-5 text-subtle" />
      </span>
      <h3 className="mt-4 text-sm font-semibold">{title}</h3>
      {children ? <div className="mt-1.5 max-w-sm text-[13px] text-muted">{children}</div> : null}
    </div>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-5 py-4">
      <p className="text-[12px] font-medium uppercase tracking-wide text-subtle">{label}</p>
      <p className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">{value}</p>
      {hint ? <p className="mt-1 text-[12px] text-muted">{hint}</p> : null}
    </div>
  );
}

/** Progress from real task states: share of steps that reached a terminal state. */
export function ProgressBar({ done, total }: { done: number; total: number }) {
  const pct = total > 0 ? Math.round((done / total) * 100) : 0;
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-3">
        <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${pct}%` }} />
      </div>
      <span className="w-16 text-right text-[11px] tabular-nums text-muted">
        {done}/{total} tasks
      </span>
    </div>
  );
}
