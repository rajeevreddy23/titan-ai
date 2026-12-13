export type KnowledgeSource = {
  id: string;
  name: string;
  kind: "file" | "text" | "url";
  scope: "organization" | "project" | "agent" | "user";
  mime_type: string;
  size_bytes: number;
  source_url: string | null;
  status: "pending" | "processing" | "ready" | "failed";
  error: string | null;
  chunk_count: number;
  embedded: boolean;
  created_at: string;
  project_name: string | null;
  agent_name: string | null;
  created_by_email: string | null;
};

export type SearchResult = {
  mode: "semantic" | "keyword";
  results: { source: string; source_id: string; scope: string; score: number; content: string }[];
  memories: { scope: string; content: string }[];
};

export type MemoryRecord = {
  id: string;
  scope: string;
  content: string;
  created_at: string;
  agent_name: string | null;
  project_name: string | null;
};
