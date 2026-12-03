import type { Agent, AgentInput, AuditEvent, AuthState, FeedKey, Health, Integration, Me, McpServer, Members, NotifyFormat, NotifySettings, Role, Run } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/${path}`, {
      ...init,
      cache: "no-store",
      credentials: "same-origin",
      // CSRF: a cross-site form cannot set this header; the backend rejects writes without it.
      headers: { "Content-Type": "application/json", "X-Requested-With": "switchboard" },
    });
  } catch {
    throw new ApiError("Backend unreachable", 0);
  }
  if (!res.ok) {
    let detail = res.statusText || "Request failed";
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (Array.isArray(body?.detail)) detail = body.detail.map((d: { msg?: string }) => d.msg).join("; ");
    } catch {
      /* non-JSON */
    }
    if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("auth/")) {
      window.dispatchEvent(new Event("switchboard:signed-out"));
    }
    throw new ApiError(detail, res.status);
  }
  return (res.status === 204 ? undefined : await res.json()) as T;
}

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

export const api = {
  health: () => request<Health>("health"),
  integrations: () => request<Integration[]>("integrations"),
  connect: (id: string, credentials: Record<string, string>, config: Record<string, string>) =>
    request<{ verified: boolean; identity: string; message: string }>(`integrations/${id}/connection`, json("PUT", { credentials, config })),
  testConnection: (id: string) => request<{ verified: boolean; identity: string; message: string }>(`integrations/${id}/test`, json("POST")),
  disconnect: (id: string) => request<void>(`integrations/${id}/connection`, json("DELETE")),
  mcpServers: () => request<McpServer[]>("mcp-servers"),
  addMcpServer: (b: { name: string; url: string; authorization?: string; oauth?: boolean; client_id?: string; client_secret?: string }) =>
    request<McpServer & { authorize_url?: string }>("mcp-servers", json("POST", b)),
  connectMcpServer: (id: string) => request<{ authorize_url: string }>(`mcp-servers/${id}/connect`, json("POST")),
  refreshMcpServer: (id: string) => request<McpServer>(`mcp-servers/${id}/refresh`, json("POST")),
  removeMcpServer: (id: string) => request<void>(`mcp-servers/${id}`, json("DELETE")),
  agents: () => request<Agent[]>("agents"),
  agent: (id: string) => request<Agent>(`agents/${id}`),
  createAgent: (a: AgentInput) => request<Agent>("agents", json("POST", a)),
  updateAgent: (id: string, a: AgentInput) => request<Agent>(`agents/${id}`, json("PUT", a)),
  deleteAgent: (id: string) => request<void>(`agents/${id}`, json("DELETE")),
  startRun: (agentId: string, input: string, parent_run_id?: string) =>
    request<Run>(`agents/${agentId}/runs`, json("POST", { input, parent_run_id: parent_run_id ?? null })),
  runs: (agentId?: string) => request<Run[]>(`runs${agentId ? `?agent_id=${agentId}` : ""}`),
  run: (id: string) => request<Run>(`runs/${id}`),
  decide: (id: string, decisions: Record<string, boolean>) => request<Run>(`runs/${id}/decisions`, json("POST", { decisions })),
  cancel: (id: string) => request<Run>(`runs/${id}/cancel`, json("POST")),
  deleteRun: (id: string) => request<void>(`runs/${id}`, json("DELETE")),

  // accounts
  authState: () => request<AuthState>("auth/state"),
  setup: (b: { org_name: string; name: string; email: string; password: string; setup_token: string }) => request<{ ok: true }>("auth/setup", json("POST", b)),
  login: (email: string, password: string) => request<{ ok: true }>("auth/login", json("POST", { email, password })),
  logout: () => request<void>("auth/logout", json("POST")),
  me: () => request<Me>("auth/me"),
  changePassword: (current_password: string, new_password: string) => request<{ ok: true }>("auth/password", json("PUT", { current_password, new_password })),
  inviteInfo: (token: string) => request<{ email: string; role: Role; org_name: string }>(`auth/invite?token=${encodeURIComponent(token)}`),
  acceptInvite: (token: string, name: string, password: string) => request<{ ok: true }>("auth/accept-invite", json("POST", { token, name, password })),

  // organisation
  members: () => request<Members>("org/members"),
  invite: (email: string, role: Role) => request<{ id: string; token: string; expires_at: string }>("org/invites", json("POST", { email, role })),
  revokeInvite: (id: string) => request<void>(`org/invites/${id}`, json("DELETE")),
  setRole: (userId: string, role: Role) => request<{ ok: true }>(`org/members/${userId}`, json("PUT", { role })),
  removeMember: (userId: string) => request<void>(`org/members/${userId}`, json("DELETE")),
  updateOrg: (name: string, retention_days: number) => request<Me>("org", json("PUT", { name, retention_days })),
  audit: () => request<AuditEvent[]>("org/audit"),
  notifications: () => request<NotifySettings>("org/notifications"),
  saveNotifications: (b: { url?: string; format: NotifyFormat; enabled: boolean }) => request<NotifySettings>("org/notifications", json("PUT", b)),
  testNotifications: () => request<{ delivered: true }>("org/notifications/test", json("POST")),
  deleteAllRuns: () => request<void>("org/runs", json("DELETE")),

  // Power BI / Tableau feed
  feedKeys: () => request<{ keys: FeedKey[]; sets: string[]; cache_minutes: number }>("org/feed-keys"),
  createFeedKey: (name: string) => request<FeedKey & { key: string }>("org/feed-keys", json("POST", { name })),
  revokeFeedKey: (id: string) => request<void>(`org/feed-keys/${id}`, json("DELETE")),
};
