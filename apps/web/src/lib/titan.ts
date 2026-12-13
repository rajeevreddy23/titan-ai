// Shapes returned by the TITAN API for the AI workforce and execution engine.

export type TaskStatus =
  | "pending"
  | "planning"
  | "assigned"
  | "running"
  | "waiting_for_approval"
  | "completed"
  | "failed"
  | "cancelled";

export const ACTIVE_STATUSES: TaskStatus[] = ["pending", "planning", "assigned", "running", "waiting_for_approval"];
export const TERMINAL_STATUSES: TaskStatus[] = ["completed", "failed", "cancelled"];

export type Department =
  | "command"
  | "research"
  | "engineering"
  | "data"
  | "marketing"
  | "operations"
  | "customer_experience"
  | "quality_security"
  | "custom";

export type Access = "read" | "write" | "external" | "high_impact";
export type Effort = "low" | "medium" | "high" | "xhigh" | "max";
export type Scope = "user" | "organization" | "project" | "agent" | "task";

export type AiModel = {
  id: string;
  provider: "anthropic" | "gemini" | "demo";
  label: string;
  description: string;
  input_price_per_mtok: number | null;
  output_price_per_mtok: number | null;
  context_window: number | null;
  supports_web_search: boolean;
  is_default: boolean;
  available: boolean;
};

export type ToolInfo = { name: string; label: string; description: string; access: Access; server: boolean };

export type AgentTemplate = {
  slug: string;
  name: string;
  department: Department;
  designation: string;
  description: string;
  system_instructions: string;
  default_model: string;
  default_tools: string[];
  avatar: string;
};

export type Agent = {
  id: string;
  name: string;
  avatar: string;
  department: Department;
  designation: string;
  description: string;
  system_instructions: string;
  model: string;
  effort: Effort;
  knowledge_scopes: Scope[];
  max_execution_seconds: number;
  max_steps: number;
  max_tokens_per_task: number;
  is_active: boolean;
  is_system: boolean;
  template_slug: string | null;
  created_at: string;
  updated_at: string;
  tools: string[];
  permissions: { access: Access; requires_approval: boolean }[];
  task_count: number;
  completed_count: number;
  current_task: string | null;
};

export type Project = {
  id: string;
  name: string;
  description: string;
  status: "active" | "archived";
  created_at: string;
  objectives: number;
  files: number;
};

export type Objective = {
  id: string;
  title: string;
  prompt: string;
  status: TaskStatus;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  error: string | null;
  output_text: string | null;
  project_id: string | null;
  project_name: string | null;
  created_by_email: string | null;
  step_count: number;
  done_count: number;
  subtask_count: number;
  tokens: number;
};

export type PlanTask = {
  key: string;
  title: string;
  agent: string;
  instructions: string;
  expected_output: string;
  depends_on: string[];
};

export type ObjectiveTask = {
  id: string;
  kind: "step" | "verification" | "synthesis" | "workflow_node";
  plan_key: string | null;
  title: string;
  description: string;
  expected_output: string | null;
  status: TaskStatus;
  output_text: string | null;
  error: string | null;
  attempts: number;
  tokens_used: number;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  agent_id: string | null;
  agent_name: string | null;
  department: Department | null;
  avatar: string | null;
  depends_on: string[];
};

export type FileInfo = {
  id: string;
  name: string;
  mime_type: string;
  size_bytes: number;
  created_at: string;
  task_id: string | null;
  agent_name: string | null;
  root_id?: string | null;
  task_title?: string | null;
  objective_title?: string | null;
  project_name?: string | null;
};

export type Approval = {
  id: string;
  task_id: string;
  root_id?: string;
  task_title?: string;
  tool_name: string;
  summary: string;
  access: Access;
  status: "pending" | "approved" | "rejected";
  tool_input: Record<string, unknown>;
  created_at: string;
  decided_at: string | null;
  decided_by_email: string | null;
  decision_note?: string | null;
  agent_name: string | null;
};

export type LogEntry = {
  id: number;
  task_id: string | null;
  root_id?: string | null;
  level: "info" | "warning" | "error";
  event: string;
  message: string;
  data?: Record<string, unknown> | null;
  created_at: string;
  agent_name: string | null;
};

export type ObjectiveDetail = Objective & {
  plan: { summary?: string; tasks: PlanTask[] } | null;
  model: string | null;
  model_id: string | null;
  tasks: ObjectiveTask[];
  files: FileInfo[];
  approvals: Approval[];
  logs: LogEntry[];
};

export type TaskRow = {
  id: string;
  root_id: string | null;
  kind: string;
  title: string;
  status: TaskStatus;
  attempts: number;
  tokens_used: number;
  error: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  agent_name: string | null;
  department: Department | null;
  objective_title: string | null;
};

export type ActivityAgent = {
  id: string;
  name: string;
  department: Department;
  designation: string;
  avatar: string;
  model: string;
  task_id: string | null;
  task_title: string | null;
  task_status: TaskStatus | null;
  started_at: string | null;
  root_id: string | null;
  tokens_used: number | null;
  last_activity: string | null;
  tool_calls: number;
};

export type Notification = {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  created_at: string;
  read: boolean;
};

export type Analytics = {
  range_days: number;
  workforce: { total?: number; active?: number };
  objectives: { total?: number; completed?: number };
  tasks: {
    total: number;
    completed: number;
    failed: number;
    active: number;
    avg_seconds: number | null;
    success_rate: number | null;
  };
  usage: {
    input_tokens: number;
    output_tokens: number;
    estimated_cost_usd: number | null;
    unpriced_calls: number;
    web_searches: number;
    cost_is_estimate: true;
  };
  daily: { day: string; tasks: number; completed: number; failed: number }[];
  daily_tokens: { day: string; tokens: number }[];
  departments: { department: string; tasks: number; completed: number }[];
  agents: { id: string; name: string; department: string; tasks: number; completed: number; avg_seconds: number | null }[];
};

export const DEPARTMENTS: { value: Department; label: string }[] = [
  { value: "command", label: "Command" },
  { value: "research", label: "Research & Intelligence" },
  { value: "engineering", label: "Engineering" },
  { value: "data", label: "Data & Analytics" },
  { value: "marketing", label: "Marketing & Growth" },
  { value: "operations", label: "Business Operations" },
  { value: "customer_experience", label: "Customer Experience" },
  { value: "quality_security", label: "Quality & Security" },
  { value: "custom", label: "Custom" },
];

export function departmentLabel(value: string | null | undefined) {
  return DEPARTMENTS.find((d) => d.value === value)?.label ?? "Unassigned";
}

export const ACCESS_LABELS: Record<Access, string> = {
  read: "Read only",
  write: "Write",
  external: "External",
  high_impact: "High impact",
};

export function formatTokens(value: number | null | undefined) {
  if (!value) return "0";
  return new Intl.NumberFormat("en", { notation: value >= 10000 ? "compact" : "standard" }).format(value);
}

export function formatDuration(seconds: number | null | undefined) {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${Math.round(seconds % 60)}s`;
  return `${Math.floor(seconds / 3600)}h ${Math.round((seconds % 3600) / 60)}m`;
}

export function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function relativeTime(value: string | null | undefined) {
  if (!value) return "—";
  const diff = (Date.now() - new Date(value).getTime()) / 1000;
  if (diff < 45) return "just now";
  if (diff < 3600) return `${Math.round(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)}h ago`;
  return `${Math.round(diff / 86400)}d ago`;
}
