"use client";

import { AlertTriangle, History } from "lucide-react";
import Link from "next/link";

import { AgentAvatar } from "@/components/agent-avatar";
import { RunStatusBadge } from "@/components/run-trace";
import { EmptyState, ErrorNote, PageHeader } from "@/components/shell";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { timeAgo } from "@/lib/utils";

export default function RunsPage() {
  const runs = useAsync(() => api.runs(), [], (d) => (d?.some((r) => r.status === "running") ? 2000 : null));
  const agents = useAsync(() => api.agents(), []);
  const name = (id: string) => agents.data?.find((a) => a.id === id)?.name ?? "Agent";
  return (
    <>
      <PageHeader title="Runs" description="Every agent run with its full trace: model replies, tool calls, approvals and errors." />
      {runs.error && <ErrorNote message={`Backend: ${runs.error}`} />}
      {runs.loading && <Skeleton className="h-64" />}
      {runs.data?.length === 0 && <EmptyState icon={History} title="No runs yet" description="Open an agent and send it a task. Every run is recorded here with its full trace." />}
      {!!runs.data?.length && (
        <div className="card-glass overflow-x-auto rounded-xl">
          <table className="w-full min-w-[680px] text-left text-[12.5px]">
            <thead className="border-b border-line bg-surface-2 text-[12px] text-muted">
              <tr>
                {["Agent", "Request", "Status", "Steps", "Tokens", "Started"].map((h) => (
                  <th key={h} scope="col" className={`px-4 py-2.5 font-medium ${["Steps", "Tokens"].includes(h) ? "text-right" : ""}`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {runs.data.map((r) => (
                <tr key={r.id} className="border-t border-line first:border-t-0 transition-colors hover:bg-surface-2">
                  <td className="px-4 py-3 font-medium">
                    <Link href={`/app/runs/${r.id}`} className="flex items-center gap-2.5 hover:underline">
                      <AgentAvatar id={r.agent_id} name={name(r.agent_id)} size="sm" />
                      {name(r.agent_id)}
                    </Link>
                  </td>
                  <td className="max-w-xs truncate px-4 py-3 text-muted">
                    {r.tainted && <AlertTriangle className="mr-1 inline size-3.5 text-warn" aria-label="Suspicious tool output" />}
                    {r.input}
                  </td>
                  <td className="px-4 py-3"><RunStatusBadge status={r.status} /></td>
                  <td className="tabular px-4 py-3 text-right text-muted">{r.llm_calls}</td>
                  <td className="tabular px-4 py-3 text-right text-muted">{r.is_demo ? "demo" : (r.input_tokens + r.output_tokens).toLocaleString("en")}</td>
                  <td className="px-4 py-3 text-faint">{timeAgo(r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
