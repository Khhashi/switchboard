import { render, screen } from "@testing-library/react";
import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GET, POST } from "@/app/api/[...path]/route";
import { RunTrace } from "@/components/run-trace";
import { can } from "@/components/session";
import { api } from "@/lib/api";
import { safeNext } from "@/lib/safe-next";
import type { Me, Run } from "@/lib/types";

afterEach(() => vi.unstubAllGlobals());

const ctx = (path: string) => ({ params: Promise.resolve({ path: path.split("/") }) });

describe("sign-in redirect", () => {
  it("only allows destinations inside the app (no open redirect)", () => {
    expect(safeNext("/app/runs/123")).toBe("/app/runs/123");
    expect(safeNext("https://evil.example")).toBe("/app");
    expect(safeNext("//evil.example")).toBe("/app");
    expect(safeNext("/app/../../evil")).toBe("/app");
    expect(safeNext(null)).toBe("/app");
  });
});

describe("roles in the UI", () => {
  const me = (role: Me["role"]) => ({ role }) as Me;
  it("ranks admin > approver > member", () => {
    expect(can(me("admin"), "approver")).toBe(true);
    expect(can(me("approver"), "approver")).toBe(true);
    expect(can(me("member"), "approver")).toBe(false);
    expect(can(null, "member")).toBe(false);
  });

  it("hides approve/reject for people who may not decide", () => {
    const run = {
      id: "r", agent_id: "a", parent_run_id: null, status: "awaiting_approval", input: "", output: "", model: "m", is_demo: false,
      tainted: false, llm_calls: 1, input_tokens: 0, output_tokens: 0, error: null, created_at: "", finished_at: null, steps: [],
      pending: [{ id: "t1", name: "slack_post_message", input: { text: "hi" }, writes: true }],
    } as Run;
    render(<RunTrace run={run} onDecide={() => {}} canDecide={false} />);
    expect(screen.queryByRole("button", { name: /approve/i })).toBeNull();
    expect(screen.getByText(/only an approver or admin can decide/i)).toBeInTheDocument();
  });
});

describe("API client", () => {
  it("sends the CSRF header and same-origin credentials", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("[]", { status: 200, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    await api.agents();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/agents");
    expect(init.credentials).toBe("same-origin");
    expect(init.headers["X-Requested-With"]).toBe("switchboard");
  });
});

describe("API proxy", () => {
  it("forwards the feed key and OData query options only for feed paths", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => new Response("{}", { status: 401, headers: { "www-authenticate": 'Basic realm="x"', "odata-version": "4.0" } }));
    vi.stubGlobal("fetch", fetchMock);
    const auth = { authorization: "Basic ZmVlZDpzYmZfeA==" };
    const res = await GET(new NextRequest("http://localhost/api/feed/odata/Invoices?$top=10&$evil-x=1", { headers: auth }), ctx("feed/odata/Invoices"));
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain("%24top=10");
    expect(String(url)).not.toContain("evil");
    expect((init.headers as Headers).get("authorization")).toBe(auth.authorization);
    expect(res.headers.get("www-authenticate")).toContain("Basic");
    await GET(new NextRequest("http://localhost/api/agents", { headers: auth }), ctx("agents"));
    expect((fetchMock.mock.calls[1][1].headers as Headers).get("authorization")).toBeNull();
    expect((await GET(new NextRequest("http://localhost/api/feed/csv/../../x"), ctx("feed/csv/../../x"))).status).toBe(404);
  });

  it("rejects paths that are not allowlisted", async () => {
    const res = await GET(new NextRequest("http://localhost/api/admin/secrets"), ctx("admin/secrets"));
    expect(res.status).toBe(404);
    const other = await GET(new NextRequest("http://localhost/api/org/notifications/x"), ctx("org/notifications/x"));
    expect(other.status).toBe(404);
  });

  it("allows the notification and MCP endpoints", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await GET(new NextRequest("http://localhost/api/org/notifications"), ctx("org/notifications"));
    await POST(new NextRequest("http://localhost/api/org/notifications/test", { method: "POST", body: "{}" }), ctx("org/notifications/test"));
    const id = "0b9c5c1e-6f0a-4f43-9a51-2f7e3c2f1a10";
    await GET(new NextRequest("http://localhost/api/mcp-servers"), ctx("mcp-servers"));
    await POST(new NextRequest(`http://localhost/api/mcp-servers/${id}/refresh`, { method: "POST", body: "{}" }), ctx(`mcp-servers/${id}/refresh`));
    expect(fetchMock).toHaveBeenCalledTimes(4);
    const bad = await GET(new NextRequest("http://localhost/api/mcp-servers/x/refresh"), ctx("mcp-servers/x/refresh"));
    expect(bad.status).toBe(404);
  });

  it("passes the OAuth callback's code through and only same-site redirects back", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 303, headers: { location: "/app/integrations?mcp=connected&detail=Notes" } }))
      .mockResolvedValueOnce(new Response(null, { status: 303, headers: { location: "https://evil.example.com/" } }));
    vi.stubGlobal("fetch", fetchMock);
    const code = "c".repeat(600);
    const res = await GET(new NextRequest(`http://localhost/api/mcp-oauth/callback?state=s1&code=${code}&evil=1`), ctx("mcp-oauth/callback"));
    const sent = new URL(String(fetchMock.mock.calls[0][0]));
    expect(sent.searchParams.get("code")).toBe(code);
    expect(sent.searchParams.get("evil")).toBeNull();
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe("/app/integrations?mcp=connected&detail=Notes");
    const off = await GET(new NextRequest("http://localhost/api/mcp-oauth/callback?state=s"), ctx("mcp-oauth/callback"));
    expect(off.headers.get("location")).toBeNull();
  });

  it("forwards the session cookie and CSRF header, and passes Set-Cookie back", async () => {
    const upstream = new Response('{"ok":true}', { status: 200, headers: { "content-type": "application/json" } });
    upstream.headers.append("set-cookie", "sb_session=abc; HttpOnly; Path=/; SameSite=lax");
    const fetchMock = vi.fn().mockResolvedValue(upstream);
    vi.stubGlobal("fetch", fetchMock);
    const req = new NextRequest("http://localhost/api/auth/login", {
      method: "POST",
      body: "{}",
      headers: { cookie: "sb_session=old", "x-requested-with": "switchboard", "x-forwarded-for": "203.0.113.9, 10.0.0.1" },
    });
    const res = await POST(req, ctx("auth/login"));
    const sent: Headers = fetchMock.mock.calls[0][1].headers;
    expect(sent.get("cookie")).toBe("sb_session=old");
    expect(sent.get("x-requested-with")).toBe("switchboard");
    expect(sent.get("x-forwarded-for")).toBe("203.0.113.9");
    expect(res.headers.get("set-cookie")).toContain("HttpOnly");
  });
});
