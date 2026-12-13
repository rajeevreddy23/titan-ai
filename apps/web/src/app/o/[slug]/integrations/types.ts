export type Access = "read" | "write" | "external" | "high_impact";

export type ProviderField = {
  name: string;
  label: string;
  secret: boolean;
  placeholder: string;
  help: string;
  required: boolean;
};

export type IntegrationProvider = {
  slug: string;
  name: string;
  category: string;
  description: string;
  auth: "token" | "oauth";
  docs_url: string;
  multiple: boolean;
  available: boolean;
  unavailable_reason: string | null;
  fields: ProviderField[];
  actions: { tool: string; label: string; access: Access }[];
};

export type IntegrationConnection = {
  id: string;
  provider: string;
  label: string;
  status: "connected" | "error" | "disconnected";
  account: string | null;
  config: Record<string, string>;
  last_error: string | null;
  last_used_at: string | null;
  created_at: string;
  connected_by_email: string | null;
};

export type IntegrationActivity = {
  id: string;
  provider: string;
  action: string;
  access: Access | "admin";
  status: "success" | "failed";
  detail: string;
  created_at: string;
  label: string | null;
  agent_name: string | null;
  user_email: string | null;
  root_task_id: string | null;
};

export type IntegrationsOverview = {
  providers: IntegrationProvider[];
  connections: IntegrationConnection[];
  encryption_ready: boolean;
  can_manage: boolean;
  oauth_redirect_uri: string;
};
