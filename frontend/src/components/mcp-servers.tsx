"use client";

import { AlertTriangle, Blocks, CheckCircle2, KeyRound, Loader2, LogIn, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { WriteBadge } from "@/components/run-trace";
import { ErrorNote } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { McpServer } from "@/lib/types";

function errorText(e: unknown) {
  return e instanceof ApiError ? e.message : "Request failed";
}

/** Send the browser to the service's sign-in page (only http(s) URLs the backend vetted). */
function goSignIn(url: string) {
  if (/^https?:\/\//.test(url)) window.location.assign(url);
}

function ServerCard({ server, canManage, onChange }: { server: McpServer; canManage: boolean; onChange: () => void }) {
  const [busy, setBusy] = useState<"refresh" | "remove" | "connect" | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const usable = server.tools.filter((t) => t.flagged.length === 0);
  const flagged = server.tools.filter((t) => t.flagged.length > 0);

  async function act(kind: "refresh" | "remove" | "connect") {
    if (kind === "remove" && !window.confirm(`Remove ${server.name}? Its tools are taken off every agent.`)) return;
    setBusy(kind);
    setMsg(null);
    try {
      if (kind === "connect") return goSignIn((await api.connectMcpServer(server.id)).authorize_url);
      if (kind === "refresh") await api.refreshMcpServer(server.id);
      else await api.removeMcpServer(server.id);
      onChange();
    } catch (e) {
      setMsg(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <article className="card-glass overflow-hidden rounded-xl">
      <div className="flex flex-wrap items-start gap-3 p-4">
        <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-lg border border-line bg-surface-2">
          <Blocks className="size-4 text-accent" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[14px] font-semibold">{server.name}</h3>
            {server.status === "needs_auth" ? (
              <Badge className="border-warn/25 bg-warn-dim text-warn">Not signed in</Badge>
            ) : (
              <Badge>{usable.length} tools</Badge>
            )}
            {server.auth_mode === "oauth" && server.status === "ready" && <Badge>Signed in</Badge>}
            {server.auth_hint && <Badge>Key {server.auth_hint}</Badge>}
          </div>
          <p className="mt-0.5 truncate font-mono text-[12px] text-muted">{server.url}</p>
          <p className="text-[12px] text-faint">
            {server.server_name && <>Calls itself “{server.server_name}” · </>}Tool list from {new Date(server.synced_at).toLocaleString()}
          </p>
        </div>
        {canManage && (
          <div className="-ml-2 flex basis-full flex-wrap gap-1 pl-12">
            {server.auth_mode === "oauth" && (
              <Button size="sm" variant={server.status === "needs_auth" ? "primary" : "ghost"} disabled={busy !== null} onClick={() => act("connect")}>
                {busy === "connect" ? <Loader2 className="animate-spin" /> : <LogIn />} {server.status === "needs_auth" ? "Connect" : "Reconnect"}
              </Button>
            )}
            {server.status === "ready" && (
              <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => act("refresh")}>
                {busy === "refresh" ? <Loader2 className="animate-spin" /> : <RefreshCw />} Refresh
              </Button>
            )}
            <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => act("remove")}>
              <Trash2 /> Remove
            </Button>
          </div>
        )}
      </div>
      {msg && (
        <p role="status" className="px-4 pb-3 text-[13px] text-danger">
          {msg}
        </p>
      )}
      <div className="border-t border-line px-4 py-3">
        <div className="flex flex-wrap gap-1.5">
          {usable.map((t) => (
            <span key={t.name} title={t.description} className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-2 px-2 py-1 font-mono text-[12px]">
              {t.original}
              {t.writes && <WriteBadge />}
            </span>
          ))}
          {usable.length === 0 && (
            <span className="text-[12.5px] text-muted">
              {server.status === "needs_auth" ? "Sign in to see this server's tools." : "This server offers no tools."}
            </span>
          )}
        </div>
        {flagged.length > 0 && (
          <div className="mt-3 rounded-lg border border-warn/25 bg-warn-dim px-3 py-2 text-[12.5px]">
            <p className="flex items-center gap-1.5 font-medium text-warn">
              <AlertTriangle className="size-3.5" /> {flagged.length} tool{flagged.length > 1 ? "s" : ""} left out
            </p>
            <ul className="mt-1 space-y-0.5 text-muted">
              {flagged.map((t) => (
                <li key={t.name}>
                  <span className="font-mono">{t.original}</span>: {t.flagged.join(", ")}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </article>
  );
}

function AddServer({ onAdded }: { onAdded: () => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [auth, setAuth] = useState("");
  const [mode, setMode] = useState<"key" | "oauth">("key");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  if (!open)
    return (
      <Button variant="primary" onClick={() => setOpen(true)}>
        <Plus /> Add MCP server
      </Button>
    );

  return (
    <form
      className="card-glass space-y-3 rounded-xl p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setMsg(null);
        try {
          if (mode === "oauth") {
            const r = await api.addMcpServer({ name: name.trim(), url: url.trim(), oauth: true, client_id: clientId.trim(), client_secret: clientSecret.trim() });
            if (r.authorize_url) return goSignIn(r.authorize_url);
          }
          await api.addMcpServer({ name: name.trim(), url: url.trim(), authorization: auth.trim() });
          setName("");
          setUrl("");
          setAuth("");
          setOpen(false);
          onAdded();
        } catch (err) {
          setMsg(errorText(err));
        } finally {
          setBusy(false);
        }
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-[13px]">
          <span className="font-medium">Name</span>
          <Input required maxLength={80} placeholder="Helpdesk" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="space-y-1 text-[13px]">
          <span className="font-medium">Server URL</span>
          <Input required type="url" inputMode="url" spellCheck={false} maxLength={2000} placeholder="https://example.com/mcp" value={url} onChange={(e) => setUrl(e.target.value)} />
        </label>
      </div>
      <fieldset className="space-y-2">
        <legend className="mb-1 text-[13px] font-medium">How does the service let you in?</legend>
        <div className="grid gap-2 sm:grid-cols-2" role="radiogroup">
          {(
            [
              ["key", KeyRound, "With a key", "You copy an API key or token from the service, or it needs none."],
              ["oauth", LogIn, "By signing in", "You click Connect and sign in at the service (Notion, Linear …)."],
            ] as const
          ).map(([value, Icon, title, text]) => (
            <label
              key={value}
              className={`flex cursor-pointer gap-2.5 rounded-lg border px-3 py-2.5 text-[12.5px] ${mode === value ? "border-accent bg-accent/5" : "border-line"}`}
            >
              <input type="radio" name="mcp-auth" className="sr-only" checked={mode === value} onChange={() => setMode(value)} />
              <Icon className={`mt-0.5 size-4 shrink-0 ${mode === value ? "text-accent" : "text-muted"}`} />
              <span>
                <span className="block font-medium">{title}</span>
                <span className="text-muted">{text}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      {mode === "key" ? (
        <label className="block space-y-1 text-[13px]">
          <span className="font-medium">Authorization header (optional)</span>
          <Input type="password" autoComplete="off" maxLength={4000} placeholder="Bearer your-api-key" value={auth} onChange={(e) => setAuth(e.target.value)} />
          <span className="block text-[12px] text-faint">Stored encrypted and never shown again. Leave empty for public servers.</span>
        </label>
      ) : (
        <details className="text-[13px]">
          <summary className="cursor-pointer text-muted">Client ID (only if the service asks for one)</summary>
          <div className="mt-2 grid gap-3 sm:grid-cols-2">
            <Input autoComplete="off" maxLength={500} placeholder="Client ID" aria-label="Client ID" value={clientId} onChange={(e) => setClientId(e.target.value)} />
            <Input type="password" autoComplete="off" maxLength={2000} placeholder="Client secret (optional)" aria-label="Client secret" value={clientSecret} onChange={(e) => setClientSecret(e.target.value)} />
          </div>
          <span className="mt-1 block text-[12px] text-faint">Most services register Switchboard automatically, so you can leave these empty.</span>
        </details>
      )}
      {msg && (
        <p role="status" className="text-[13px] text-danger">
          {msg}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={busy}>
          {busy && <Loader2 className="animate-spin" />} {mode === "oauth" ? "Continue to sign-in" : "Connect and fetch tools"}
        </Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function SignInResult() {
  const params = useSearchParams();
  const result = params.get("mcp");
  const detail = params.get("detail") ?? "";
  if (result !== "connected" && result !== "error") return null;
  const ok = result === "connected";
  return (
    <p role="status" className={`mb-3 flex items-center gap-2 rounded-lg border px-3 py-2 text-[13px] ${ok ? "border-ok/20 bg-ok-dim text-ok" : "border-danger/25 bg-danger-dim text-danger"}`}>
      {ok ? <CheckCircle2 className="size-4" /> : <AlertTriangle className="size-4" />}
      {ok ? `Signed in${detail ? ` to ${detail}` : ""}. Its tools are ready for your agents.` : `Sign-in failed: ${detail || "unknown error"}`}
    </p>
  );
}

export function McpServers({ canManage, onChange }: { canManage: boolean; onChange: () => void }) {
  const servers = useAsync(() => api.mcpServers(), []);
  const changed = () => {
    servers.reload();
    onChange();
  };
  return (
    <section className="mb-8" aria-labelledby="group-mcp">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="group-mcp" className="text-[15px] font-semibold">
            MCP servers
          </h2>
          <p className="max-w-2xl text-[12.5px] text-muted">
            Connect any service that speaks the Model Context Protocol (email, documents, tickets, databases…). Its tools become available to your agents.
            Tools that change data wait for approval unless the server marks them read-only.
          </p>
        </div>
        {canManage && <AddServer onAdded={changed} />}
      </div>
      <Suspense>
        <SignInResult />
      </Suspense>
      {servers.error && <ErrorNote message={`Could not load MCP servers: ${servers.error}`} onRetry={servers.reload} />}
      {servers.loading && <Skeleton className="h-24" />}
      {servers.data && servers.data.length === 0 && (
        <p className="rounded-xl border border-dashed border-line px-4 py-6 text-center text-[13px] text-muted">
          No MCP servers yet.{!canManage && " Ask an admin to add one."}
        </p>
      )}
      <div className="grid items-start gap-3 lg:grid-cols-2">
        {servers.data?.map((s) => <ServerCard key={s.id} server={s} canManage={canManage} onChange={changed} />)}
      </div>
    </section>
  );
}
