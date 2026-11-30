import { NextRequest } from "next/server";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DELETE, GET, PUT } from "./[...path]/route";

const ctx = (path: string[]) => ({ params: Promise.resolve({ path }) });
const U = "123e4567-e89b-12d3-a456-426614174000";

describe("API proxy", () => {
  afterEach(() => vi.restoreAllMocks());

  it("blocks paths outside the allowlist", async () => {
    const spy = vi.spyOn(globalThis, "fetch");
    for (const p of [["admin"], ["..", "etc"], ["agents", "x"], ["integrations", "github", "secrets"], ["runs", U, "steps"]]) {
      expect((await GET(new NextRequest("http://l/api/x"), ctx(p))).status).toBe(404);
    }
    expect(spy).not.toHaveBeenCalled();
  });

  it("forwards allowed methods", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response("{}", { status: 200 }));
    await PUT(new NextRequest("http://l/api/x", { method: "PUT", body: "{}" }), ctx(["integrations", "github", "connection"]));
    await DELETE(new NextRequest("http://l/api/x", { method: "DELETE" }), ctx(["agents", U]));
    await GET(new NextRequest("http://l/api/runs?agent_id=" + U), ctx(["runs"]));
    const calls = spy.mock.calls.map(([u, i]) => [(i as RequestInit).method, String(u)]);
    expect(calls).toEqual([
      ["PUT", "http://localhost:8000/api/integrations/github/connection"],
      ["DELETE", `http://localhost:8000/api/agents/${U}`],
      ["GET", `http://localhost:8000/api/runs?agent_id=${U}`],
    ]);
  });
});
