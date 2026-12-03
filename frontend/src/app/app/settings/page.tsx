"use client";

import { BarChart3, BellRing, CheckCircle2, CircleMinus, Copy, Download, KeyRound, Loader2, Trash2, UserPlus, XCircle } from "lucide-react";
import { useState } from "react";

import { initials } from "@/components/agent-avatar";
import { Field, FormError } from "@/components/auth/auth-shell";
import { ROLE_HELP, ROLE_LABEL, useSession } from "@/components/session";
import { ErrorNote, PageHeader } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fieldClass, Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import type { NotifyFormat, Role } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";

const ROLES: Role[] = ["member", "approver", "admin"];

const AUDIT_LABEL: Record<string, string> = {
  "org.created": "Created the organisation",
  "org.updated": "Changed settings",
  "auth.sign_in": "Signed in",
  "auth.password_changed": "Changed password",
  "member.invited": "Invited",
  "member.invite_revoked": "Revoked invite for",
  "member.joined": "Joined",
  "member.role_changed": "Changed role",
  "member.removed": "Removed",
  "integration.connected": "Connected",
  "integration.updated": "Updated connection",
  "integration.disconnected": "Disconnected",
  "agent.created": "Created agent",
  "agent.updated": "Updated agent",
  "agent.deleted": "Deleted agent",
  "action.approved": "Approved",
  "action.rejected": "Rejected",
  "run.cancelled": "Cancelled run",
  "run.deleted": "Deleted run",
  "runs.deleted_all": "Deleted all runs",
  "feed.key_created": "Created data feed key",
  "feed.key_revoked": "Revoked data feed key",
  "notify.updated": "Set up approval notifications",
  "notify.disabled": "Turned off approval notifications",
  "mcp.added": "Added an MCP server",
  "mcp.refreshed": "Refreshed an MCP server's tools",
  "mcp.removed": "Removed an MCP server",
  "mcp.connected": "Signed in to an MCP server",
};

function errorText(e: unknown, fallback = "Something went wrong"): string {
  return e instanceof ApiError ? e.message : fallback;
}

function Row({ label, ok, value, hint }: { label: string; ok: boolean | null; value: string; hint?: string }) {
  const Icon = ok === true ? CheckCircle2 : ok === false ? XCircle : CircleMinus;
  return (
    <div className="flex items-start gap-3 border-b border-line py-3 last:border-b-0">
      <Icon className={`mt-0.5 size-4 ${ok === true ? "text-ok" : ok === false ? "text-warn" : "text-faint"}`} />
      <div className="flex-1">
        <div className="text-[13px]">{label}</div>
        {hint && <div className="text-[12px] text-muted">{hint}</div>}
      </div>
      <span className="font-mono text-[12px] text-muted">{value}</span>
    </div>
  );
}

function Section({ title, description, children, className }: { title: string; description?: string; children: React.ReactNode; className?: string }) {
  return (
    <Card className={className}>
      <CardHeader className="flex-col items-start gap-0.5">
        <CardTitle>{title}</CardTitle>
        {description && <p className="text-[12.5px] text-muted">{description}</p>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function RoleSelect({ value, onChange, disabled, label }: { value: Role; onChange: (r: Role) => void; disabled?: boolean; label: string }) {
  return (
    <select aria-label={label} className={cn(fieldClass, "h-8 w-auto pr-7")} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value as Role)}>
      {ROLES.map((r) => (
        <option key={r} value={r}>
          {ROLE_LABEL[r]}
        </option>
      ))}
    </select>
  );
}

function OrgSection() {
  const { me, refresh } = useSession();
  const [name, setName] = useState(me!.org.name);
  const [days, setDays] = useState(String(me!.org.retention_days));
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  return (
    <Section title="Organisation and data retention" description="Run logs contain what agents read from your systems. They are encrypted on the server and deleted automatically.">
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setMsg(null);
          try {
            await api.updateOrg(name, Number(days));
            await refresh();
            setMsg({ ok: true, text: "Saved. Older runs were deleted right away." });
          } catch (err) {
            setMsg({ ok: false, text: errorText(err) });
          } finally {
            setBusy(false);
          }
        }}
      >
        <Field label="Name">
          <Input required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Keep run logs for" hint="1 to 3650 days. Shortening it deletes older runs immediately.">
          <span className="flex items-center gap-2">
            <Input required type="number" min={1} max={3650} className="w-28" value={days} onChange={(e) => setDays(e.target.value)} />
            <span className="text-[13px] text-muted">days</span>
          </span>
        </Field>
        {msg && (
          <p role="status" className={cn("text-[12.5px]", msg.ok ? "text-ok" : "text-danger")}>
            {msg.text}
          </p>
        )}
        <Button type="submit" variant="primary" disabled={busy}>
          {busy && <Loader2 className="animate-spin" />} Save
        </Button>
      </form>
    </Section>
  );
}

const NOTIFY_HELP: Record<NotifyFormat, { label: string; placeholder: string; hint: string }> = {
  slack: { label: "Slack", placeholder: "https://hooks.slack.com/services/…", hint: "Slack → Apps → Incoming Webhooks → Add to a channel." },
  discord: { label: "Discord", placeholder: "https://discord.com/api/webhooks/…", hint: "Channel settings → Integrations → Webhooks → New webhook." },
  ntfy: { label: "ntfy (phone push)", placeholder: "https://ntfy.sh/a-long-random-topic", hint: "Install the free ntfy app and subscribe to the same topic. Use a long, hard-to-guess topic name." },
  json: { label: "Other (JSON webhook)", placeholder: "https://example.com/hooks/switchboard", hint: "Receives a POST with event, agent, actions and a link. Works with Zapier, Make, n8n and similar." },
};

function NotifySection() {
  const state = useAsync(() => api.notifications(), []);
  const [format, setFormat] = useState<NotifyFormat | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState<"save" | "test" | "off" | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const current = state.data;
  const fmt: NotifyFormat = format ?? current?.format ?? "slack";

  async function run(kind: "save" | "test" | "off", fn: () => Promise<unknown>, ok: string) {
    setBusy(kind);
    setMsg(null);
    try {
      await fn();
      state.reload();
      setMsg({ ok: true, text: ok });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    } finally {
      setBusy(null);
    }
  }

  return (
    <Section
      title="Approval notifications"
      description="Get a message when an agent is waiting for approval. It names the agent and the action, never the details: those stay behind the login."
    >
      {!current ? (
        state.error ? <ErrorNote message={state.error} onRetry={state.reload} /> : <Skeleton className="h-24" />
      ) : (
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            void run(
              "save",
              async () => {
                await api.saveNotifications({ url: url.trim() || undefined, format: fmt, enabled: true });
                setUrl("");
              },
              "Saved. Send a test to check it arrives.",
            );
          }}
        >
          {current.enabled && (
            <p className="flex items-center gap-2 text-[13px]">
              <BellRing className="size-4 text-ok" /> On · {NOTIFY_HELP[current.format].label} · <span className="font-mono text-[12px] text-muted">{current.host}</span>
            </p>
          )}
          <Field label="Send to">
            <select aria-label="Notification service" className={cn(fieldClass, "w-auto pr-7")} value={fmt} onChange={(e) => setFormat(e.target.value as NotifyFormat)}>
              {current.formats.map((f) => (
                <option key={f} value={f}>
                  {NOTIFY_HELP[f].label}
                </option>
              ))}
            </select>
          </Field>
          <Field
            label="Webhook URL"
            hint={`${NOTIFY_HELP[fmt].hint}${current.enabled ? " Leave empty to keep the saved URL." : ""} The URL is stored encrypted and never shown again.`}
          >
            <Input
              type="url"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              required={!current.enabled}
              maxLength={2000}
              placeholder={current.enabled ? "•••••• saved" : NOTIFY_HELP[fmt].placeholder}
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </Field>
          {msg && (
            <p role="status" className={cn("text-[12.5px]", msg.ok ? "text-ok" : "text-danger")}>
              {msg.text}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variant="primary" disabled={busy !== null}>
              {busy === "save" && <Loader2 className="animate-spin" />} Save
            </Button>
            {current.enabled && (
              <>
                <Button type="button" disabled={busy !== null} onClick={() => run("test", () => api.testNotifications(), "Test sent. Check the channel.")}>
                  {busy === "test" && <Loader2 className="animate-spin" />} Send test
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  disabled={busy !== null}
                  onClick={() => run("off", () => api.saveNotifications({ format: fmt, enabled: false }), "Notifications turned off. The URL was deleted.")}
                >
                  Turn off
                </Button>
              </>
            )}
          </div>
        </form>
      )}
    </Section>
  );
}

function MembersSection() {
  const { me, can } = useSession();
  const admin = can("admin");
  const members = useAsync(() => api.members(), []);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("member");
  const [link, setLink] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      members.reload();
    } catch (e) {
      setError(errorText(e));
    }
  }

  return (
    <Section title="Members" description={admin ? "Invite people with the role they need. Roles are enforced on the server." : `You are ${ROLE_LABEL[me!.role].toLowerCase()}.`}>
      {members.loading && !members.data && <Skeleton className="h-24" />}
      {members.data && (
        <ul className="divide-y divide-line">
          {members.data.members.map((m) => (
            <li key={m.id} className="flex items-center gap-3 py-2.5">
              <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full bg-surface-2 text-[11.5px] font-semibold text-muted">
                {initials(m.name || m.email)}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium">
                  {m.name || m.email} {m.you && <span className="font-normal text-faint">(you)</span>}
                </span>
                <span className="block truncate text-[12px] text-muted">{m.email}</span>
              </span>
              {admin && !m.you ? (
                <>
                  <RoleSelect label={`Role for ${m.email}`} value={m.role} onChange={(r) => act(() => api.setRole(m.id, r))} />
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Remove ${m.email}`}
                    onClick={() => window.confirm(`Remove ${m.email}? They are signed out immediately.`) && act(() => api.removeMember(m.id))}
                  >
                    <Trash2 />
                  </Button>
                </>
              ) : (
                <span className="text-[12.5px] text-muted">{ROLE_LABEL[m.role]}</span>
              )}
            </li>
          ))}
          {members.data.invites.map((i) => (
            <li key={i.id} className="flex items-center gap-3 py-2.5">
              <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full border border-dashed border-line-strong text-faint">
                <UserPlus className="size-3.5" />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px]">{i.email}</span>
                <span className="block text-[12px] text-muted">
                  Invited as {ROLE_LABEL[i.role].toLowerCase()} · expires {new Date(i.expires_at).toLocaleDateString()}
                </span>
              </span>
              <Button size="sm" variant="ghost" onClick={() => act(() => api.revokeInvite(i.id))}>
                Revoke
              </Button>
            </li>
          ))}
        </ul>
      )}
      {admin && (
        <form
          className="mt-4 space-y-3 border-t border-line pt-4"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setLink(null);
            setCopied(false);
            await act(async () => {
              const r = await api.invite(email, role);
              setLink(`${window.location.origin}/invite?token=${r.token}`);
              setEmail("");
            });
            setBusy(false);
          }}
        >
          <div className="flex flex-wrap items-end gap-2">
            <label className="min-w-[200px] flex-1">
              <span className="mb-1.5 block text-[13px] font-medium">Invite by e-mail</span>
              <Input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="colleague@company.com" />
            </label>
            <RoleSelect label="Role for the invite" value={role} onChange={setRole} />
            <Button type="submit" variant="primary" disabled={busy}>
              <UserPlus /> Create invite
            </Button>
          </div>
          <p className="text-[12px] text-muted">{ROLE_HELP[role]}.</p>
          {link && (
            <div role="status" className="rounded-md border border-ok/25 bg-ok-dim p-3 text-[12.5px]">
              <p className="mb-2 text-ok">Send this link to them yourself. It works once, for 7 days, and is not shown again.</p>
              <div className="flex gap-2">
                <code className="min-w-0 flex-1 truncate rounded bg-surface px-2 py-1.5 font-mono text-[12px]">{link}</code>
                <Button
                  size="sm"
                  type="button"
                  onClick={async () => {
                    await navigator.clipboard?.writeText(link);
                    setCopied(true);
                  }}
                >
                  <Copy /> {copied ? "Copied" : "Copy"}
                </Button>
              </div>
            </div>
          )}
        </form>
      )}
      <div className="mt-3">
        <FormError message={error} />
      </div>
    </Section>
  );
}

function PrivacySection() {
  const { can } = useSession();
  const [done, setDone] = useState<string | null>(null);
  return (
    <Section title="Where your data goes" description="Plain answers for your security and privacy review.">
      <ul className="space-y-2.5 text-[13px] leading-relaxed">
        <li>
          <span className="font-medium">On your server:</span> <span className="text-muted">agents, connections, run logs and the audit log. Tokens and run logs are encrypted with your APP_SECRET_KEY.</span>
        </li>
        <li>
          <span className="font-medium">To the AI model provider:</span>{" "}
          <span className="text-muted">
            the agent&apos;s instructions, your request and the tool results it reads are sent to Anthropic to generate each answer. Tokens and passwords are never sent. Sign a data processing agreement with Anthropic before using personal data.
          </span>
        </li>
        <li>
          <span className="font-medium">To the systems you connect:</span> <span className="text-muted">only the calls the agent makes with the tools you allowed. Every write waits for an approver.</span>
        </li>
      </ul>
      {can("admin") && (
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <Button
            variant="danger"
            onClick={async () => {
              if (!window.confirm("Delete every run log in this organisation? This cannot be undone.")) return;
              await api.deleteAllRuns();
              setDone("All run logs were deleted.");
            }}
          >
            <Trash2 /> Delete all run logs
          </Button>
          {done && (
            <span role="status" className="text-[12.5px] text-ok">
              {done}
            </span>
          )}
        </div>
      )}
    </Section>
  );
}

function CopyField({ label, value, secret }: { label: string; value: string; secret?: boolean }) {
  const [copied, setCopied] = useState(false);
  return (
    <div>
      <span className="mb-1 block text-[12px] font-medium text-muted">{label}</span>
      <div className="flex gap-2">
        <code className={cn("min-w-0 flex-1 truncate rounded bg-surface px-2 py-1.5 font-mono text-[12px]", secret && "text-accent-fg")}>{value}</code>
        <Button
          size="sm"
          type="button"
          aria-label={`Copy ${label}`}
          onClick={async () => {
            await navigator.clipboard?.writeText(value);
            setCopied(true);
          }}
        >
          <Copy /> {copied ? "Copied" : "Copy"}
        </Button>
      </div>
    </div>
  );
}

const FEED_HOWTO: { id: string; label: string; steps: string[] }[] = [
  {
    id: "powerbi",
    label: "Power BI",
    steps: [
      "Power BI Desktop → Get data → OData feed.",
      "Paste the feed URL and press OK.",
      "Choose Basic. User name: feed. Password: your feed key.",
      "Tick the tables you want (Invoices, Customers …) and Load. Refresh pulls new data.",
    ],
  },
  {
    id: "tableau",
    label: "Tableau Desktop",
    steps: [
      "Connect → To a Server → More… → OData.",
      "Server: the feed URL. Authentication: Username and Password.",
      "Username: feed. Password: your feed key. Sign in.",
      "Pick a table. Tableau imports OData as an extract; refresh the extract to update.",
    ],
  },
  {
    id: "prep",
    label: "Tableau Prep / Excel",
    steps: [
      "Download the CSV files below (your browser asks for user name feed and the key).",
      "Tableau Prep: Connect → Text file → choose the CSV. Excel: open it directly.",
      "Excel can also read the live feed: Data → Get Data → From OData Feed.",
    ],
  },
];

function DataFeedSection() {
  const feed = useAsync(() => api.feedKeys(), []);
  const [name, setName] = useState("Power BI");
  const [created, setCreated] = useState<string | null>(null);
  const [tab, setTab] = useState("powerbi");
  const [error, setError] = useState<string | null>(null);
  // NEXT_PUBLIC_FEED_ORIGIN lets a deployment behind another proxy show its public address.
  const origin = process.env.NEXT_PUBLIC_FEED_ORIGIN || (typeof window !== "undefined" ? window.location.origin : "");
  const url = `${origin}/api/feed/odata`;
  const howto = FEED_HOWTO.find((h) => h.id === tab)!;
  return (
    <Section
      className="lg:col-span-2"
      title="Power BI and Tableau"
      description="A read-only data source with customers, invoices and deals from every connected system, plus your agents' runs and approvals."
    >
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          <CopyField label="Feed URL (OData v4)" value={url} />
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={async (e) => {
              e.preventDefault();
              setError(null);
              try {
                const k = await api.createFeedKey(name);
                setCreated(k.key);
                feed.reload();
              } catch (err) {
                setError(errorText(err));
              }
            }}
          >
            <label className="min-w-[180px] flex-1">
              <span className="mb-1.5 block text-[13px] font-medium">New feed key</span>
              <Input required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder="Power BI – finance team" />
            </label>
            <Button type="submit" variant="primary">
              <KeyRound /> Create key
            </Button>
          </form>
          {created && (
            <div role="status" className="space-y-3 rounded-md border border-ok/25 bg-ok-dim p-3 text-[12.5px]">
              <p className="text-ok">Copy the key now. It is shown once and only its fingerprint is stored.</p>
              <CopyField label="User name" value="feed" />
              <CopyField label="Password (feed key)" value={created} secret />
            </div>
          )}
          <FormError message={error} />
          {feed.data && feed.data.keys.length > 0 && (
            <ul className="divide-y divide-line rounded-md border border-line">
              {feed.data.keys.map((k) => (
                <li key={k.id} className="flex items-center gap-3 px-3 py-2 text-[12.5px]">
                  <BarChart3 className="size-4 shrink-0 text-faint" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{k.name}</span>
                    <span className="block text-muted">
                      <span className="font-mono">{k.prefix}…</span> · {k.last_used_at ? `used ${timeAgo(k.last_used_at)}` : "never used"}
                    </span>
                  </span>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={async () => {
                      if (!window.confirm(`Revoke "${k.name}"? Reports using it stop refreshing.`)) return;
                      await api.revokeFeedKey(k.id);
                      feed.reload();
                    }}
                  >
                    Revoke
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div>
          <div role="tablist" aria-label="Connect from" className="mb-3 inline-flex rounded-md border border-line bg-surface-2 p-0.5">
            {FEED_HOWTO.map((h) => (
              <button
                key={h.id}
                role="tab"
                aria-selected={tab === h.id}
                onClick={() => setTab(h.id)}
                className={cn("rounded px-2.5 py-1 text-[12.5px]", tab === h.id ? "bg-surface font-medium shadow-sm" : "text-muted hover:text-fg")}
              >
                {h.label}
              </button>
            ))}
          </div>
          <ol role="tabpanel" className="list-decimal space-y-1.5 pl-5 text-[13px] leading-relaxed">
            {howto.steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          {tab === "prep" && feed.data && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {feed.data.sets.map((set) => (
                <a
                  key={set}
                  href={`/api/feed/csv/${set}.csv`}
                  className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[12px] hover:bg-hover-strong"
                >
                  <Download className="size-3" /> {set}.csv
                </a>
              ))}
            </div>
          )}
          <p className="mt-4 text-[12px] text-muted">
            Tables: {feed.data?.sets.join(", ") ?? "…"}. Data from connected systems is cached for {feed.data?.cache_minutes ?? 10} minutes. Until you connect an
            accounting or CRM system, Customers and Invoices contain sample rows labelled Source = Demo. The Sources table shows whether each system answered.
          </p>
        </div>
      </div>
    </Section>
  );
}

function AuditSection() {
  const audit = useAsync(() => api.audit(), []);
  return (
    <Section title="Audit log" description="Who did what. Kept separately from run logs.">
      {audit.error && <ErrorNote message={audit.error} />}
      {!audit.data && !audit.error && <Skeleton className="h-24" />}
      {audit.data && (
        <ol className="max-h-80 divide-y divide-line overflow-y-auto">
          {audit.data.map((e) => (
            <li key={e.id} className="flex items-baseline gap-3 py-2 text-[12.5px]">
              <span className="w-24 shrink-0 text-faint" title={new Date(e.at).toLocaleString()}>
                {timeAgo(e.at)}
              </span>
              <span className="min-w-0 flex-1">
                <span className="font-medium">{e.actor || "System"}</span> <span className="text-muted">{AUDIT_LABEL[e.action] ?? e.action}</span>{" "}
                {e.target && <span className="font-mono text-[12px]">{e.target}</span>}
              </span>
            </li>
          ))}
          {audit.data.length === 0 && <li className="py-3 text-[12.5px] text-muted">Nothing recorded yet.</li>}
        </ol>
      )}
    </Section>
  );
}

function AccountSection() {
  const { me } = useSession();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  return (
    <Section title="Your account" description={me!.user.email}>
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          setMsg(null);
          try {
            await api.changePassword(current, next);
            setCurrent("");
            setNext("");
            setMsg({ ok: true, text: "Password changed. Your other sessions were signed out." });
          } catch (err) {
            setMsg({ ok: false, text: errorText(err) });
          }
        }}
      >
        <Field label="Current password">
          <Input required type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} />
        </Field>
        <Field label="New password" hint="At least 12 characters.">
          <Input required type="password" autoComplete="new-password" minLength={12} value={next} onChange={(e) => setNext(e.target.value)} />
        </Field>
        {msg && (
          <p role="status" className={cn("text-[12.5px]", msg.ok ? "text-ok" : "text-danger")}>
            {msg.text}
          </p>
        )}
        <Button type="submit">
          <KeyRound /> Change password
        </Button>
      </form>
    </Section>
  );
}

function ServerSection() {
  const { data: h, error } = useAsync(() => api.health(), []);
  if (error) return <ErrorNote message={`Backend: ${error}`} />;
  if (!h) return <Skeleton className="h-40" />;
  return (
    <Section title="Server" description="Set with environment variables. Secrets are never sent to the browser; this only shows whether they are set.">
      <Row label="Model provider" ok={h.ai_enabled} value={h.ai_enabled ? "Claude" : "demo model"} hint="ANTHROPIC_API_KEY" />
      <Row label="Default model" ok={null} value={h.default_model} hint="DEFAULT_MODEL, ALLOWED_MODELS" />
      <Row label="Encryption key" ok={h.encryption_key_configured} value={h.encryption_key_configured ? "set" : "dev key file"} hint="APP_SECRET_KEY, required in production" />
      {Object.entries(h.limits).map(([k, v]) => (
        <Row key={k} label={k.replace(/_/g, " ")} ok={null} value={v.toLocaleString("en")} />
      ))}
    </Section>
  );
}

export default function SettingsPage() {
  const { me, can } = useSession();
  const admin = can("admin");
  return (
    <>
      <PageHeader title="Settings" description={`${me?.org.name ?? ""} · signed in as ${me ? ROLE_LABEL[me.role].toLowerCase() : ""}`} />
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <MembersSection />
        <div className="space-y-4">
          {admin && <OrgSection />}
          {admin && <NotifySection />}
          <PrivacySection />
        </div>
        {admin && <DataFeedSection />}
        {admin && <AuditSection />}
        <AccountSection />
        {admin && <ServerSection />}
      </div>
    </>
  );
}
