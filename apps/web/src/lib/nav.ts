import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  CreditCard,
  FileStack,
  FolderKanban,
  LayoutDashboard,
  ListChecks,
  Plug,
  Settings,
  ShieldCheck,
  Store,
  Terminal,
  Users,
  Workflow,
  type LucideIcon,
} from "lucide-react";

export type NavSection = {
  slug: string;
  label: string;
  icon: LucideIcon;
  group: "Workspace" | "Workforce" | "Operations" | "Organization";
  /** Development phase that delivers the section. Phase 1 sections are live. */
  phase: number;
  summary: string;
  capabilities: string[];
  superAdminOnly?: boolean;
};

export const NAV: NavSection[] = [
  {
    slug: "overview",
    label: "Overview",
    icon: LayoutDashboard,
    group: "Workspace",
    phase: 1,
    summary: "Your organization at a glance.",
    capabilities: [],
  },
  {
    slug: "command-center",
    label: "Command Center",
    icon: Terminal,
    group: "Workspace",
    phase: 4,
    summary: "Give TITAN Commander an objective in plain language and watch it plan and delegate the work.",
    capabilities: [
      "Natural-language and voice commands",
      "Execution plans with task dependencies",
      "Pending approvals and recent deliverables",
      "Quick-access workflows",
    ],
  },
  {
    slug: "employees",
    label: "AI Employees",
    icon: Users,
    group: "Workforce",
    phase: 3,
    summary: "Create, configure and supervise the AI employees in your workforce.",
    capabilities: [
      "Custom employee builder with role, instructions, model and tools",
      "Per-employee permissions and resource limits",
      "Duplicate, deactivate and delete employees",
    ],
  },
  {
    slug: "marketplace",
    label: "Employee Marketplace",
    icon: Store,
    group: "Workforce",
    phase: 3,
    summary: "Hire prebuilt employees from every TITAN department.",
    capabilities: [
      "Research, engineering, data, marketing, operations, support and QA templates",
      "Role-specific instructions and restricted tools",
    ],
  },
  {
    slug: "workflows",
    label: "Workflow Studio",
    icon: Workflow,
    group: "Workforce",
    phase: 6,
    summary: "Design reusable multi-agent workflows on a visual canvas.",
    capabilities: [
      "Agent, research, data, document, API, condition and approval nodes",
      "Parallel paths, branching, retries and schedules",
      "Templates, duplication and execution history",
    ],
  },
  {
    slug: "tasks",
    label: "Task Manager",
    icon: ListChecks,
    group: "Operations",
    phase: 4,
    summary: "Every task your AI employees run, with inputs, outputs, dependencies and errors.",
    capabilities: ["Status lifecycle from pending to completed", "Retries and cancellation", "Full execution logs"],
  },
  {
    slug: "projects",
    label: "Projects",
    icon: FolderKanban,
    group: "Operations",
    phase: 4,
    summary: "Group related objectives, tasks and deliverables.",
    capabilities: ["Project memory", "Linked tasks and deliverables"],
  },
  {
    slug: "activity",
    label: "Live Activity",
    icon: Activity,
    group: "Operations",
    phase: 4,
    summary: "Watch your AI workforce in real time.",
    capabilities: [
      "Current task and activity for every employee",
      "Progress derived from real task states",
      "Token and model usage, errors and a chronological timeline",
    ],
  },
  {
    slug: "approvals",
    label: "Approvals",
    icon: ShieldCheck,
    group: "Operations",
    phase: 4,
    summary: "Decide on high-impact actions your AI employees want to take.",
    capabilities: [],
  },
  {
    slug: "knowledge",
    label: "Knowledge Center",
    icon: BookOpen,
    group: "Operations",
    phase: 7,
    summary: "Upload organizational knowledge your employees can cite.",
    capabilities: ["PDF, DOCX, TXT, CSV, XLSX and Markdown", "OCR, embeddings and semantic search", "Scoped memory with access control"],
  },
  {
    slug: "integrations",
    label: "Integrations",
    icon: Plug,
    group: "Operations",
    phase: 9,
    summary: "Connect TITAN to the tools your business already uses.",
    capabilities: ["GitHub, Google Workspace, Slack, Shopify, Notion and REST APIs", "OAuth, permissions and activity history"],
  },
  {
    slug: "deliverables",
    label: "Deliverables",
    icon: FileStack,
    group: "Operations",
    phase: 4,
    summary: "Reports, documents, spreadsheets and code produced by your workforce.",
    capabilities: ["Preview, download, rename and delete", "Linked to the task that produced each file"],
  },
  {
    slug: "analytics",
    label: "Analytics",
    icon: BarChart3,
    group: "Operations",
    phase: 4,
    summary: "Measured performance and usage across your workforce.",
    capabilities: ["Success rate and execution time", "Token usage with clearly labelled cost estimates", "Filters by date, department, project and employee"],
  },
  {
    slug: "notifications",
    label: "Notifications",
    icon: Bell,
    group: "Organization",
    phase: 4,
    summary: "Approvals, completed work and alerts.",
    capabilities: ["In-app and push notifications", "Approval requests for high-impact actions"],
  },
  {
    slug: "settings",
    label: "Organization Settings",
    icon: Settings,
    group: "Organization",
    phase: 1,
    summary: "Members, roles, invitations and audit log.",
    capabilities: [],
  },
  {
    slug: "billing",
    label: "Billing",
    icon: CreditCard,
    group: "Organization",
    phase: 1,
    summary: "Your plan and its limits.",
    capabilities: [],
  },
  {
    slug: "admin",
    label: "Admin Center",
    icon: ShieldCheck,
    group: "Organization",
    phase: 1,
    summary: "Platform administration.",
    capabilities: [],
    superAdminOnly: true,
  },
];

export const NAV_GROUPS = ["Workspace", "Workforce", "Operations", "Organization"] as const;

/** Highest development phase that has shipped. Sections up to it are live. */
export const RELEASED_PHASE = 6;

export function isLive(section: NavSection) {
  return section.phase <= RELEASED_PHASE;
}

export function findSection(slug: string) {
  return NAV.find((s) => s.slug === slug);
}
