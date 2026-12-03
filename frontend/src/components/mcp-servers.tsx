"use client";

import { AlertTriangle, Blocks, Loader2, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";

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

function ServerCard({ server, canManage, onChange }: { server: McpServer; canManage: boolean; onChange: () => void }) {
  const [busy, setBusy] = useState<"refresh" | "remove" | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const usable = server.tools.filter((t) => t.flagged.length === 0);
  const flagged = server.tools.filter((t) => t.flagged.length > 0);

  async function act(kind: "refresh" | "remove") {
    if (kind === "remove" && !window.confirm(`Remove ${server.name}? Its tools are taken off every agent.`)) return;
    setBusy(kind);
    setMsg(null);
    try {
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
      <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start">
        <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-lg border border-line bg-surface-2">
          <Blocks className="size-4 text-accent" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[14px] font-semibold">{server.name}</h3>
            <Badge>{usable.length} tools</Badge>
            {server.auth_hint && <Badge>Key {server.auth_hint}</Badge>}
          </div>
          <p className="mt-0.5 truncate font-mono text-[12px] text-muted">{server.url}</p>
          <p className="text-[12px] text-faint">
            {server.server_name && <>Calls itself “{server.server_name}” · </>}Tool list from {new Date(server.synced_at).toLocaleString()}
          </p>
        </div>
        {canManage && (
          <div className="flex shrink-0 gap-2">
            <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => act("refresh")}>
              {busy === "refresh" ? <Loader2 className="animate-spin" /> : <RefreshCw />} Refresh
            </Button>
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
          {usable.length === 0 && <span className="text-[12.5px] text-muted">This server offers no tools.</span>}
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
      <label className="block space-y-1 text-[13px]">
        <span className="font-medium">Authorization header (optional)</span>
        <Input type="password" autoComplete="off" maxLength={4000} placeholder="Bearer your-api-key" value={auth} onChange={(e) => setAuth(e.target.value)} />
        <span className="block text-[12px] text-faint">Stored encrypted and never shown again. Leave empty for public servers.</span>
      </label>
      {msg && (
        <p role="status" className="text-[13px] text-danger">
          {msg}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" disabled={busy}>
          {busy && <Loader2 className="animate-spin" />} Connect and fetch tools
        </Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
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
