export interface ToolInfo {
  name: string;
  description: string;
  writes: boolean;
  input_schema: Record<string, unknown>;
}

export interface FieldInfo {
  key: string;
  label: string;
  secret: boolean;
  placeholder: string;
  help: string;
  options?: string[];
  optional?: boolean;
}

export interface Integration {
  id: string;
  name: string;
  description: string;
  docs_url: string;
  category?: "general" | "accounting" | "crm" | "developer" | "mcp";
  feeds?: string[];
  requires_connection: boolean;
  connected: boolean;
  connection: { identity: string; verified: boolean; hints: Record<string, string>; config: Record<string, string>; created_at: string } | null;
  credential_fields: FieldInfo[];
  config_fields: FieldInfo[];
  tools: ToolInfo[];
}

export interface Agent {
  id: string;
  name: string;
  description: string;
  instructions: string;
  model: string;
  tools: string[];
  auto_approve: string[];
  max_steps: number;
  created_at: string;
  updated_at: string;
}

export type AgentInput = Omit<Agent, "id" | "created_at" | "updated_at">;

export type RunStatus = "running" | "awaiting_approval" | "completed" | "failed" | "cancelled";

export type Step =
  | { type: "user"; at: string; text: string }
  | { type: "assistant"; at: string; text: string }
  | { type: "tool_call"; at: string; tool: string; tool_use_id: string; integration: string; writes: boolean; input: unknown }
  | { type: "tool_result"; at: string; tool: string; tool_use_id: string; ok: boolean; output: string; truncated?: boolean; duration_ms?: number; suspicious?: string[] }
  | { type: "approval_requested"; at: string; tool: string; tool_use_id: string; input: unknown; reason: "writes" | "tainted" }
  | { type: "approval"; at: string; tool: string; tool_use_id: string; approved: boolean; by?: string }
  | { type: "error"; at: string; message: string };

export interface Run {
  id: string;
  agent_id: string;
  started_by?: string | null;
  parent_run_id: string | null;
  status: RunStatus;
  input: string;
  output: string;
  steps?: Step[];
  pending: { id: string; name: string; input: unknown; writes: boolean }[];
  model: string;
  is_demo: boolean;
  tainted: boolean;
  llm_calls: number;
  input_tokens: number;
  output_tokens: number;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface Health {
  status: string;
  ai_enabled: boolean;
  mode: "claude" | "demo";
  models: string[];
  default_model: string;
  encryption_key_configured: boolean;
  limits: Record<string, number>;
}

export type Role = "admin" | "approver" | "member";

export interface Me {
  user: { id: string; email: string; name: string };
  org: { id: string; name: string; retention_days: number };
  role: Role;
  session_expires_at: string;
}

export interface AuthState {
  needs_setup: boolean;
  setup_token_required: boolean;
  password_min_length: number;
}

export interface Member {
  id: string;
  email: string;
  name: string;
  role: Role;
  joined_at: string;
  you: boolean;
}

export interface Members {
  members: Member[];
  invites: { id: string; email: string; role: Role; expires_at: string }[];
}

export interface AuditEvent {
  id: string;
  actor: string;
  action: string;
  target: string;
  at: string;
}

export interface FeedKey {
  id: string;
  name: string;
  prefix: string;
  created_by: string;
  created_at: string;
  last_used_at: string | null;
}

export type NotifyFormat = "slack" | "discord" | "ntfy" | "json";

export interface NotifySettings {
  enabled: boolean;
  format: NotifyFormat;
  host: string | null;
  formats: NotifyFormat[];
}

export interface McpTool {
  name: string;
  original: string;
  description: string;
  writes: boolean;
  flagged: string[];
}

export interface McpServer {
  id: string;
  name: string;
  slug: string;
  url: string;
  server_name: string;
  auth_hint: string;
  auth_mode: "header" | "oauth";
  status: "ready" | "needs_auth";
  synced_at: string;
  created_at: string;
  tools: McpTool[];
}
