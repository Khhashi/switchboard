"use client";

import { ArrowRight, Bot, Check, ChevronRight, KeyRound, Play, Plug, Plus } from "lucide-react";
import Link from "next/link";

import { AgentAvatar } from "@/components/agent-avatar";
import { IntegrationDots, Metric } from "@/components/data";
import { RunStatusDot, WriteBadge } from "@/components/run-trace";
import { useSession } from "@/components/session";
import { EmptyState, ErrorNote, PageHeader } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { toolIndex } from "@/lib/tools";
import type { Run } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";

type StepDef = { done: boolean; title: string; href: string; icon: typeof Plug };

function Onboarding({ steps }: { steps: StepDef[] }) {
  const done = steps.filter((s) => s.done).length;
  return (
    <div className="card-glass mb-6 flex flex-col gap-3 rounded-xl px-4 py-3 md:flex-row md:items-center">
      <div className="flex items-center gap-3 md:w-44">
        <svg viewBox="0 0 36 36" className="size-8 -rotate-90" aria-hidden>
          <circle cx="18" cy="18" r="15" fill="none" stroke="var(--color-line-strong)" strokeWidth="3" />
          <circle cx="18" cy="18" r="15" fill="none" stroke="var(--color-accent)" strokeWidth="3" strokeLinecap="round" strokeDasharray={`${(done / steps.length) * 94.2} 94.2`} />
        </svg>
        <div>
          <div className="text-[13px] font-semibold">Get started</div>
          <div className="tabular text-[12px] text-muted">
            {done} of {steps.length} done
          </div>
        </div>
      </div>
      <ol className="flex flex-1 flex-col gap-1.5 sm:flex-row sm:gap-2">
        {steps.map((s) => (
          <li key={s.title} className="flex-1">
            <Link
              href={s.href}
              className={cn(
                "flex h-9 items-center gap-2 rounded-lg border px-3 text-[13px] transition-colors",
                s.done ? "border-transparent text-faint" : "border-line bg-surface-2/60 hover:border-line-strong hover:bg-surface-2",
              )}
            >
              {s.done ? <Check className="size-4 text-ok" /> : <s.icon className="size-4 text-muted" />}
              <span className={cn(s.done && "line-through decoration-faint")}>{s.title}</span>
              {!s.done && <ArrowRight className="ml-auto size-3.5 text-faint" />}
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}

export default function AgentsHome() {
  const isAdmin = useSession().can("admin");
  const agents = useAsync(() => api.agents(), []);
  const health = useAsync(() => api.health(), []);
  const integrations = useAsync(() => api.integrations(), []);
  const runs = useAsync(() => api.runs(), [], (d) => (d?.some((r) => r.status === "running") ? 2500 : null));

  const tools = toolIndex(integrations.data);
  const last = new Map<string, Run>();
  for (const r of runs.data ?? []) if (!last.has(r.agent_id)) last.set(r.agent_id, r);
  const pending = runs.data?.filter((r) => r.status === "awaiting_approval") ?? [];
  const finished = runs.data?.filter((r) => ["completed", "failed", "cancelled"].includes(r.status)) ?? [];
  const success = finished.length ? Math.round((finished.filter((r) => r.status === "completed").length / finished.length) * 100) : null;
  const connected = integrations.data?.filter((i) => i.requires_connection && i.connection).length ?? 0;
  const agentById = new Map((agents.data ?? []).map((a) => [a.id, a]));
  const ready = agents.data && integrations.data && runs.data && health.data;

  const steps: StepDef[] = ready
    ? [
        { done: connected > 0, title: "Connect a service", href: "/app/integrations", icon: Plug },
        { done: runs.data!.length > 0, title: "Run an agent", href: agents.data![0] ? `/app/agents/${agents.data![0].id}` : "/app/agents/new", icon: Play },
        { done: health.data!.mode === "claude", title: "Add your Claude key", href: "/app/settings", icon: KeyRound },
      ]
    : [];

  return (
    <>
      <PageHeader
        title="Agents"
        meta={
          health.data?.mode === "demo" ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-warn/25 bg-warn-dim px-2 py-0.5 text-[12px] text-warn" title="No Anthropic API key configured: agents use a scripted stand-in.">
              <span className="size-1.5 rounded-full bg-warn" /> Demo model
            </span>
          ) : undefined
        }
        actions={
          isAdmin && <Button asChild variant="primary">
            <Link href="/app/agents/new">
              <Plus /> New agent
            </Link>
          </Button>
        }
      />

      {isAdmin && steps.length > 0 && steps.some((s) => !s.done) && <Onboarding steps={steps} />}

      <div className="mb-8 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Metric label="Agents" value={agents.data?.length ?? "–"} hint={`${agents.data?.reduce((n, a) => n + a.tools.length, 0) ?? 0} tools enabled`} />
        <Metric label="Runs" value={runs.data?.length ?? "–"} hint={runs.data?.[0] ? `Last ${timeAgo(runs.data[0].created_at)}` : "None yet"} />
        <Metric label="Awaiting approval" value={pending.length} tone={pending.length ? "warn" : undefined} hint={pending.length ? "Needs a decision" : "All clear"} />
        <Metric label="Success rate" value={success === null ? "–" : `${success}%`} tone={success !== null && success >= 90 ? "ok" : undefined} hint={`${finished.length} finished runs`} />
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <section aria-labelledby="agents-h">
          <div className="mb-2.5 flex items-center justify-between">
            <h2 id="agents-h" className="text-[13px] font-semibold">
              All agents
            </h2>
            <span className="text-[12px] text-faint">⌘K to search</span>
          </div>
          {agents.error && <ErrorNote message={`Could not load agents: ${agents.error}`} onRetry={agents.reload} />}
          {agents.loading && (
            <div className="space-y-2">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="h-[72px]" />
              ))}
            </div>
          )}
          {agents.data?.length === 0 && (
            <EmptyState
              icon={Bot}
              title="No agents yet"
              description="Create an agent, give it instructions and choose which tools it may use."
              action={
                isAdmin && <Button asChild variant="primary">
                  <Link href="/app/agents/new">
                    <Plus /> New agent
                  </Link>
                </Button>
              }
            />
          )}
          {!!agents.data?.length && (
            <div className="card-glass divide-y divide-line overflow-hidden rounded-xl">
              {agents.data.map((a) => {
                const meta = a.tools.map((t) => tools.get(t)).filter(Boolean);
                const writes = meta.filter((m) => m!.writes).length;
                const off = meta.filter((m) => !m!.connected).length;
                const r = last.get(a.id);
                return (
                  <Link key={a.id} href={`/app/agents/${a.id}`} className="group flex items-center gap-3.5 px-4 py-3.5 transition-colors hover:bg-hover">
                    <AgentAvatar id={a.id} name={a.name} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="truncate text-[14px] font-medium">{a.name}</span>
                        {writes > 0 && <WriteBadge />}
                      </div>
                      <p className="truncate text-[13px] text-muted">{a.description || "No description"}</p>
                    </div>
                    <div className="hidden w-32 sm:block">
                      <IntegrationDots ids={meta.map((m) => m!.integration)} />
                      <div className={cn("mt-1 text-[12px]", off ? "text-warn" : "text-faint")}>{off ? `${off} not connected` : `${a.tools.length} tools`}</div>
                    </div>
                    <div className="hidden w-28 text-[12.5px] text-muted md:block">
                      {r ? (
                        <span className="flex items-center gap-1.5">
                          <RunStatusDot status={r.status} /> {timeAgo(r.created_at)}
                        </span>
                      ) : (
                        <span className="text-faint">Never run</span>
                      )}
                    </div>
                    <ChevronRight className="size-4 text-faint transition-transform group-hover:translate-x-0.5 group-hover:text-muted" />
                  </Link>
                );
              })}
            </div>
          )}
        </section>

        <aside className="space-y-6">
          <section>
            <h2 className="mb-2.5 text-[13px] font-semibold">Needs approval</h2>
            {pending.length === 0 ? (
              <div className="card-glass flex items-center gap-2.5 rounded-xl px-4 py-3.5 text-[13px] text-muted">
                <span className="grid size-6 place-items-center rounded-full bg-ok-dim">
                  <Check className="size-3.5 text-ok" />
                </span>
                Nothing waiting for you.
              </div>
            ) : (
              <div className="space-y-2">
                {pending.slice(0, 4).map((r) => (
                  <Link key={r.id} href={`/app/runs/${r.id}`} className="block rounded-xl border border-warn/25 bg-warn-dim px-4 py-3 transition-colors hover:border-warn/45">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-[13px] font-medium">{agentById.get(r.agent_id)?.name ?? "Agent"}</span>
                      <span className="text-[12px] font-medium text-warn">Review →</span>
                    </div>
                    <code className="mt-0.5 block truncate font-mono text-[12px] text-muted">{r.pending[0]?.name ?? "action"}</code>
                  </Link>
                ))}
              </div>
            )}
          </section>

          <section>
            <div className="mb-2.5 flex items-center justify-between">
              <h2 className="text-[13px] font-semibold">Recent activity</h2>
              <Link href="/app/runs" className="text-[12.5px] text-muted hover:text-fg">
                View all
              </Link>
            </div>
            {runs.data?.length ? (
              <ol className="relative space-y-0.5 before:absolute before:top-3 before:bottom-3 before:left-[11px] before:w-px before:bg-line">
                {runs.data.slice(0, 6).map((r) => {
                  const a = agentById.get(r.agent_id);
                  return (
                    <li key={r.id}>
                      <Link href={`/app/runs/${r.id}`} className="relative flex gap-3 rounded-lg py-2 pr-2 transition-colors hover:bg-hover">
                        <span className="relative z-10 grid size-6 shrink-0 place-items-center rounded-full bg-bg ring-1 ring-line">
                          <RunStatusDot status={r.status} />
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-baseline justify-between gap-2">
                            <span className="truncate text-[13px] font-medium">{a?.name ?? "Agent"}</span>
                            <span className="shrink-0 text-[11.5px] text-faint">{timeAgo(r.created_at)}</span>
                          </div>
                          <p className="truncate text-[12.5px] text-muted">{r.input}</p>
                        </div>
                      </Link>
                    </li>
                  );
                })}
              </ol>
            ) : (
              <p className="card-glass rounded-xl px-4 py-3.5 text-[13px] text-muted">No runs yet.</p>
            )}
          </section>
        </aside>
      </div>
    </>
  );
}
