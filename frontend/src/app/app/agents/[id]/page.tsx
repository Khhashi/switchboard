"use client";

import { History, PenLine, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { AgentAvatar } from "@/components/agent-avatar";
import { AgentForm } from "@/components/agent-form";
import { Facts, Panel } from "@/components/data";
import { Playground } from "@/components/playground";
import { RunStatusBadge } from "@/components/run-trace";
import { useSession } from "@/components/session";
import { EmptyState, ErrorNote, PageHeader } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, ApiError } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { cableColor } from "@/lib/cables";
import { toolIndex } from "@/lib/tools";
import { timeAgo } from "@/lib/utils";

export default function AgentPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const session = useSession();
  const isAdmin = session.can("admin");
  const agent = useAsync(() => api.agent(id), [id]);
  const integrations = useAsync(() => api.integrations(), []);
  const health = useAsync(() => api.health(), []);
  const runs = useAsync(() => api.runs(id), [id]);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (agent.error) return <ErrorNote message={agent.error} />;
  if (!agent.data || !integrations.data || !health.data) return <Skeleton className="h-96" />;
  const a = agent.data;
  const tools = toolIndex(integrations.data);

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Agents", href: "/app" }, { label: a.name }]}
        title={
          <span className="flex items-center gap-3">
            <AgentAvatar id={a.id} name={a.name} size="lg" />
            {a.name}
          </span>
        }
        description={a.description || undefined}
        meta={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-muted">
            <span className="font-mono">{a.model}</span>
            <span aria-hidden>·</span>
            <span>{a.tools.length} tools</span>
            <span aria-hidden>·</span>
            <span>Max {a.max_steps} model calls per run</span>
          </span>
        }
        actions={
          isAdmin && <Button
            variant="danger"
            onClick={async () => {
              if (!window.confirm(`Delete ${a.name} and its run history?`)) return;
              await api.deleteAgent(a.id);
              router.push("/app");
            }}
          >
            <Trash2 /> Delete
          </Button>
        }
      />
      <Tabs defaultValue="playground">
        <TabsList>
          <TabsTrigger value="playground">Playground</TabsTrigger>
          {isAdmin && <TabsTrigger value="configure">Configure</TabsTrigger>}
          <TabsTrigger value="runs" onClick={() => runs.reload()}>Runs</TabsTrigger>
        </TabsList>
        <TabsContent value="playground">
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
            <Playground agent={a} demoMode={health.data.mode === "demo"} canDecide={session.can("approver")} />
            <div className="space-y-4">
              <Panel title="Tools" action={<span className="text-[12px] text-faint">{a.tools.length} enabled</span>}>
                <ul className="divide-y divide-line">
                  {a.tools.map((t) => {
                    const m = tools.get(t);
                    return (
                      <li key={t} className="flex items-center gap-2.5 py-2.5 text-[12.5px]">
                        <span className="size-2 shrink-0 rounded-full" style={{ background: cableColor(m?.integration ?? "") }} aria-hidden />
                        <code className="min-w-0 flex-1 truncate font-mono">{t}</code>
                        {m?.writes && (
                          <span className="inline-flex items-center gap-1 text-[11.5px] text-faint" title={a.auto_approve.includes(t) ? "Runs without approval" : "Requires approval"}>
                            <PenLine className="size-3" /> {a.auto_approve.includes(t) ? "auto" : "approval"}
                          </span>
                        )}
                        {m && !m.connected && <span className="text-[11.5px] text-warn">off</span>}
                      </li>
                    );
                  })}
                </ul>
              </Panel>
              <Panel title="Details">
                <Facts
                  rows={[
                    ["Model", <code key="m" className="font-mono text-[12.5px]">{health.data.mode === "demo" ? "demo" : a.model}</code>],
                    ["Max model calls", a.max_steps],
                    ["Runs", runs.data?.length ?? 0],
                    ["Last run", runs.data?.[0] ? timeAgo(runs.data[0].created_at) : "Never"],
                  ]}
                />
              </Panel>
            </div>
          </div>
        </TabsContent>
        {isAdmin && <TabsContent value="configure">
          <div className="max-w-4xl">
            {saveMsg && <p role="status" className="mb-4 rounded-md border border-ok/20 bg-ok-dim px-3 py-2 text-[13px] text-ok">{saveMsg}</p>}
            <AgentForm
              key={a.updated_at}
              initial={{ name: a.name, description: a.description, instructions: a.instructions, model: a.model, tools: a.tools, auto_approve: a.auto_approve, max_steps: a.max_steps }}
              integrations={integrations.data}
              models={health.data.models}
              saving={saving}
              error={error}
              onSave={async (input) => {
                setSaving(true);
                setError(null);
                setSaveMsg(null);
                try {
                  agent.setData(await api.updateAgent(a.id, input));
                  setSaveMsg("Changes saved");
                } catch (e) {
                  setError(e instanceof ApiError ? e.message : "Could not save");
                } finally {
                  setSaving(false);
                }
              }}
            />
          </div>
        </TabsContent>}
        <TabsContent value="runs">
          {runs.data?.length ? (
            <div className="card-glass divide-y divide-line overflow-hidden rounded-xl">
              {runs.data.map((r) => (
                <Link key={r.id} href={`/app/runs/${r.id}`} className="flex items-center gap-3 px-4 py-3 transition-colors hover:bg-surface-2">
                  <span className="min-w-0 flex-1 truncate text-[13.5px]">{r.input}</span>
                  <RunStatusBadge status={r.status} />
                  <span className="w-16 text-right text-[12px] text-faint">{timeAgo(r.created_at)}</span>
                </Link>
              ))}
            </div>
          ) : (
            <EmptyState icon={History} title="No runs yet" description="Start a conversation in the playground. Every run is recorded here with its full trace." />
          )}
        </TabsContent>
      </Tabs>
    </>
  );
}
