/**
 * Same-origin proxy to the FastAPI backend.
 *
 * The browser never learns the backend address and never holds API keys. Only allowlisted
 * paths are forwarded, request bodies are size-capped, and the upstream call has a timeout.
 * The session cookie (HttpOnly) and the CSRF header pass through; the client IP is sent as
 * X-Forwarded-For so the backend can rate-limit sign-in attempts per person, not per proxy.
 *
 * The read-only data feed (/api/feed/…) is called by Power BI / Tableau, not the browser: for
 * those paths only, the Authorization header (feed key) is forwarded and OData headers returned.
 */
import { type NextRequest } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";
const MAX_BODY = 16_000;
const U = "[0-9a-f-]{36}";
const FEED = /feed\/(odata(\/(\$metadata|[A-Za-z]{1,40}))?|csv\/[A-Za-z]{1,40}\.csv)/;
const IS_FEED = new RegExp(`^${FEED.source}$`);
const ALLOWED = new RegExp(
  "^(" +
    [
      "health",
      "integrations(\\/[a-z_]{1,40}\\/(connection|test))?",
      `agents(\\/${U}(\\/runs)?)?`,
      `mcp-servers(\\/${U}(\\/(refresh|connect))?)?`,
      "mcp-oauth\\/callback",
      `runs(\\/${U}(\\/(decisions|cancel))?)?`,
      "auth\\/(state|setup|login|logout|me|password|invite|accept-invite)",
      `org(\\/(members(\\/${U})?|invites(\\/${U})?|feed-keys(\\/${U})?|notifications(\\/test)?|audit|runs))?`,
      FEED.source,
    ].join("|") +
    ")$",
);

function upstreamHeaders(request: NextRequest, feed: boolean): Headers {
  const h = new Headers({ "Content-Type": "application/json" });
  if (feed) {
    const auth = request.headers.get("authorization");
    if (auth && auth.length < 400) h.set("authorization", auth);
    h.set("x-forwarded-host", request.nextUrl.host);
    h.set("x-forwarded-proto", request.nextUrl.protocol.replace(":", ""));
  }
  const cookie = request.headers.get("cookie");
  if (cookie) h.set("cookie", cookie);
  const csrf = request.headers.get("x-requested-with");
  if (csrf) h.set("x-requested-with", csrf);
  const ip = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || request.headers.get("x-real-ip");
  if (ip && /^[0-9a-fA-F:.]{2,45}$/.test(ip)) h.set("x-forwarded-for", ip);
  return h;
}

async function forward(request: NextRequest, path: string[], method: "GET" | "POST" | "PUT" | "DELETE") {
  const joined = path.join("/");
  if (!ALLOWED.test(joined)) {
    return Response.json({ detail: "Not found" }, { status: 404 });
  }
  const target = new URL(`/api/${joined}`, BACKEND_URL);
  const feed = IS_FEED.test(joined);
  // The OAuth callback carries a sign-in code, which can be long; only its three fields pass.
  const oauthCallback = joined === "mcp-oauth/callback";
  request.nextUrl.searchParams.forEach((v, k) => {
    if (oauthCallback) {
      if (["state", "code", "error"].includes(k) && v.length <= 4000) target.searchParams.append(k, v);
    } else if ((feed ? /^\$?[a-zA-Z_]{1,32}$/ : /^[a-z_]{1,32}$/).test(k) && v.length <= 100) target.searchParams.append(k, v);
  });

  let body: string | undefined;
  if (method === "POST" || method === "PUT") {
    body = await request.text();
    if (body.length > MAX_BODY) return Response.json({ detail: "Request too large" }, { status: 413 });
  }

  try {
    const upstream = await fetch(target, {
      method,
      body,
      headers: upstreamHeaders(request, feed),
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(30_000),
    });
    const headers = new Headers();
    for (const h of ["content-type", "content-disposition", ...(feed ? ["www-authenticate", "odata-version"] : [])]) {
      const v = upstream.headers.get(h);
      if (v) headers.set(h, v);
    }
    for (const c of upstream.headers.getSetCookie()) headers.append("set-cookie", c);
    // Redirects are only passed on within this site (the OAuth callback sends the admin back to /app).
    const location = upstream.headers.get("location");
    if (location && /^\/(?!\/)[\w\-./?=&%]*$/.test(location)) headers.set("location", location);
    headers.set("Cache-Control", "no-store");
    return new Response(upstream.body, { status: upstream.status, headers });
  } catch {
    return Response.json({ detail: "Backend unavailable" }, { status: 503 });
  }
}

type Ctx = { params: Promise<{ path: string[] }> };

export async function GET(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path, "GET");
}

export async function POST(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path, "POST");
}

export async function PUT(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path, "PUT");
}

export async function DELETE(request: NextRequest, ctx: Ctx) {
  return forward(request, (await ctx.params).path, "DELETE");
}
