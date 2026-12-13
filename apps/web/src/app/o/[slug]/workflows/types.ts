import type { TaskStatus } from "@/lib/titan";

export type NodeType =
  | "trigger"
  | "agent"
  | "research"
  | "data"
  | "document"
  | "api"
  | "condition"
  | "approval"
  | "notification"
  | "output";

export type WorkflowNode = {
  key: string;
  type: NodeType;
  label: string;
  config: Record<string, unknown>;
  position_x: number;
  position_y: number;
};

export type WorkflowEdge = { source_key: string; target_key: string; branch: "true" | "false" | null };

export type WorkflowSummary = {
  id: string;
  name: string;
  description: string;
  status: "draft" | "active";
  schedule_cron: string | null;
  schedule_timezone: string;
  next_run_at: string | null;
  last_run_at: string | null;
  template_slug: string | null;
  created_at: string;
  updated_at: string;
  node_count: number;
  run_count: number;
};

export type WorkflowRun = {
  id: string;
  trigger: "manual" | "schedule";
  created_at: string;
  root_id: string | null;
  status: TaskStatus | null;
  completed_at: string | null;
  error: string | null;
  created_by_email: string | null;
};

export type WorkflowDetail = WorkflowSummary & { nodes: WorkflowNode[]; edges: WorkflowEdge[]; runs: WorkflowRun[] };

export type WorkflowPayload = {
  name: string;
  description: string;
  status: "draft" | "active";
  schedule_cron: string | null;
  schedule_timezone: string;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
};

export type WorkflowTemplate = {
  slug: string;
  name: string;
  description: string;
  schedule_cron?: string;
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
};
