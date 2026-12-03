"use client";

import { CheckCircle2, ExternalLink, Loader2, Plug, RefreshCw, Unplug } from "lucide-react";
import { useState } from "react";

import { McpServers } from "@/components/mcp-servers";
import { WriteBadge } from "@/components/run-trace";
import { useSession } from "@/components/session";
import { ErrorNote, PageHeader } from "@/components/shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { fieldClass, Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { cableColor } from "@/lib/cables";
import { cn } from "@/lib/utils";
import type { Integration } from "@/lib/types";

function IntegrationCard({ integ, onChange, canManage }: { integ: Integration; onChange: () => void; canManage: boolean }) {
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const c = integ.connection;

  async function act(fn: () => Promise<{ verified?: boolean; message?: string } | void>) {
    setBusy(true);
    setMsg(null);
    try {
      const r = await fn();
      if (r && r.message) setMsg({ ok: !!r.verified, text: r.message });
      onChange();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : "Request failed" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="card-glass overflow-hidden rounded-xl">
      <div className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start">
        <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-lg border border-line bg-surface-2" style={{ boxShadow: `0 0 18px -6px ${cableColor(integ.id)}` }}>
          <span className="size-3 rounded-full" style={{ background: cableColor(integ.id) }} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[14px] font-semibold">{integ.name}</h2>
            {!integ.requires_connection ? (
              <Badge>No account needed</Badge>
            ) : c ? (
              <Badge className={c.verified ? "border-ok/20 bg-ok-dim text-ok" : "border-warn/25 bg-warn-dim text-warn"}>
                <CheckCircle2 className="size-3" /> {c.verified ? `Connected ${c.identity}` : "Saved (not verified)"}
              </Badge>
            ) : (
              <Badge>Not connected</Badge>
            )}
          </div>
          <p className="mt-0.5 text-[13px] text-muted">{integ.description}</p>
          {c && Object.keys(c.hints).length > 0 && (
            <p className="mt-1 font-mono text-[12px] text-faint">
              {Object.entries(c.hints).map(([k, v]) => `${k}: ${v}`).join(" · ")}
            </p>
          )}
        </div>
        {integ.requires_connection && !canManage && <span className="shrink-0 self-center text-[12px] text-faint">Admins manage connections</span>}
        {integ.requires_connection && canManage && (
          <div className="flex shrink-0 gap-2">
            {c && (
              <>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(() => api.testConnection(integ.id))}>
                  <RefreshCw /> Test
                </Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(() => api.disconnect(integ.id))}>
                  <Unplug /> Disconnect
                </Button>
              </>
            )}
            <Button size="sm" variant={c ? "secondary" : "primary"} onClick={() => setEditing(!editing)} aria-expanded={editing}>
              <Plug /> {c ? "Update" : "Connect"}
            </Button>
          </div>
        )}
      </div>
      {editing && canManage && (
        <form
          className="space-y-4 border-t border-line bg-surface-2 px-4 py-4"
          onSubmit={(e) => {
            e.preventDefault();
            const creds: Record<string, string> = {};
            const config: Record<string, string> = {};
            integ.credential_fields.forEach((f) => values[f.key] && (creds[f.key] = values[f.key]));
            integ.config_fields.forEach((f) => (config[f.key] = values[f.key] ?? c?.config[f.key] ?? f.options?.[0] ?? ""));
            act(async () => {
              const r = await api.connect(integ.id, creds, config);
              setEditing(false);
              setValues({});
              return r;
            });
          }}
        >
          {[...integ.credential_fields, ...integ.config_fields].map((f) => (
            <div key={f.key}>
              <label className="mb-1.5 block text-[13px] font-medium" htmlFor={`${integ.id}-${f.key}`}>
                {f.label}
              </label>
              {f.options && f.options.length > 0 ? (
                <select
                  id={`${integ.id}-${f.key}`}
                  className={cn(fieldClass, "pr-8")}
                  defaultValue={c?.config[f.key] ?? f.options[0]}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
                >
                  {f.options.map((o) => (
                    <option key={o} value={o}>
                      {o}
                    </option>
                  ))}
                </select>
              ) : f.placeholder.startsWith("-----BEGIN") ? (
                <textarea
                  id={`${integ.id}-${f.key}`}
                  className={cn(fieldClass, "h-28 py-2 font-mono text-[12px]")}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder={c?.hints[f.key] ? `Stored (${c.hints[f.key]}). Leave empty to keep` : f.placeholder}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
                  maxLength={8000}
                />
              ) : (
                <Input
                  id={`${integ.id}-${f.key}`}
                  type={f.secret ? "password" : "text"}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder={f.secret && c?.hints[f.key] ? `Stored (${c.hints[f.key]}). Leave empty to keep` : f.placeholder}
                  defaultValue={f.secret ? "" : (c?.config[f.key] ?? "")}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
                  maxLength={f.secret ? 8000 : 2000}
                />
              )}
              {f.help && <p className="mt-1.5 text-[12.5px] text-muted">{f.help}</p>}
            </div>
          ))}
          <p className="text-[12.5px] text-muted">Secrets are encrypted on the server and never sent back to the browser.</p>
          <div className="flex gap-2">
            <Button type="submit" variant="primary" disabled={busy}>
              {busy && <Loader2 className="animate-spin" />} Save and verify
            </Button>
            <Button type="button" variant="ghost" onClick={() => setEditing(false)}>
              Cancel
            </Button>
            {integ.docs_url && (
              <a href={integ.docs_url} target="_blank" rel="noopener noreferrer" className="ml-auto flex items-center gap-1 self-center text-[12px] text-accent hover:underline">
                How to get a token <ExternalLink className="size-3" />
              </a>
            )}
          </div>
        </form>
      )}
      {msg && <p role="status" className={`px-4 pb-3 text-[13px] ${msg.ok ? "text-ok" : "text-warn"}`}>{msg.text}</p>}
      <div className="border-t border-line px-4 py-3">
        <div className="mb-2 text-[12px] font-medium text-muted">Tools</div>
        <div className="flex flex-wrap gap-1.5">
          {integ.tools.map((t) => (
            <span key={t.name} title={t.description} className="inline-flex items-center gap-1.5 rounded-md border border-line bg-surface-2 px-2 py-1 font-mono text-[12px]">
              {t.name}
              {t.writes && <WriteBadge />}
            </span>
          ))}
        </div>
      </div>
    </article>
  );
}

const GROUPS: { title: string; description: string; match: (i: Integration) => boolean }[] = [
  {
    title: "Accounting",
    description: "Customers and invoices for agents, and for Power BI / Tableau via Settings → Data feed.",
    match: (i) => i.category === "accounting",
  },
  { title: "CRM", description: "Contacts and deals.", match: (i) => i.category === "crm" },
  { title: "Other", description: "Built-in tools, developer tools and your own APIs.", match: (i) => !i.category || !["accounting", "crm", "mcp"].includes(i.category) },
];

export default function IntegrationsPage() {
  const canManage = useSession().can("admin");
  const integrations = useAsync(() => api.integrations(), []);
  return (
    <>
      <PageHeader title="Integrations" description="Connect the services your agents may use. Agents only see tools, never your credentials." />
      {integrations.error && <ErrorNote message={`Could not load integrations: ${integrations.error}`} onRetry={integrations.reload} />}
      <McpServers canManage={canManage} onChange={integrations.reload} />
      {integrations.loading && <Skeleton className="h-64" />}
      {integrations.data &&
        GROUPS.map(({ title, description, match }) => {
          const items = integrations.data!.filter(match);
          if (items.length === 0) return null;
          return (
            <section key={title} className="mb-8" aria-labelledby={`group-${title}`}>
              <div className="mb-3">
                <h2 id={`group-${title}`} className="text-[15px] font-semibold">
                  {title}
                </h2>
                <p className="text-[12.5px] text-muted">{description}</p>
              </div>
              <div className="grid items-start gap-3 lg:grid-cols-2">
                {items.map((i) => (
                  <IntegrationCard key={i.id} integ={i} onChange={integrations.reload} canManage={canManage} />
                ))}
              </div>
            </section>
          );
        })}
    </>
  );
}
