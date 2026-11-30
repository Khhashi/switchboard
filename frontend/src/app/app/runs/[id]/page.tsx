"use client";

import Link from "next/link";
import { Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";

import { RunStatusBadge, RunTrace } from "@/components/run-trace";
import { Facts, Panel } from "@/components/data";
import { useSession } from "@/components/session";
import { ErrorNote, PageHeader } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { duration, timeAgo } from "@/lib/utils";

export default function RunPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const session = useSession();
  const run = useAsync(() => api.run(id), [id], (r) => (r?.status === "running" ? 800 : null));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (run.error) return <ErrorNote message={run.error} />;
  if (!run.data) return <Skeleton className="h-96" />;
  const r = run.data;
  return (
    <>
      <PageHeader
        crumbs={[{ label: "Runs", href: "/app/runs" }, { label: "Trace" }]}
        title={r.input.length > 80 ? `${r.input.slice(0, 80)}…` : r.input}
        actions={
          session.can("admin") && (
            <Button
              variant="danger"
              onClick={async () => {
                if (!window.confirm("Delete this run and everything it read? This cannot be undone.")) return;
                await api.deleteRun(r.id);
                router.push("/app/runs");
              }}
            >
              <Trash2 /> Delete run
            </Button>
          )
        }
      />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_280px]">
      <div className="card-glass rounded-xl p-5">
        <RunTrace
          run={r}
          busy={busy}
          canDecide={session.can("approver")}
          onDecide={async (d) => {
            setBusy(true);
            setError(null);
            try {
              await api.decide(r.id, d);
              run.setData({ ...r, status: "running", pending: [] });
              run.reload();
            } catch (e) {
              setError(e instanceof ApiError ? e.message : "Failed");
            } finally {
              setBusy(false);
            }
          }}
        />
        {error && <p className="mt-3 text-[12.5px] text-danger">{error}</p>}
      </div>
      <Panel title="Run" className="h-fit">
        <Facts
          rows={[
            ["Status", <RunStatusBadge key="s" status={r.status} />],
            ["Model", <code key="m" className="font-mono text-[12.5px]">{r.is_demo ? "demo" : r.model}</code>],
            ["Model calls", r.llm_calls],
            ["Tokens", r.is_demo ? "–" : (r.input_tokens + r.output_tokens).toLocaleString("en")],
            ["Started", timeAgo(r.created_at)],
            ["Duration", duration(r.created_at, r.finished_at)],
            ["Injection flags", r.tainted ? <span key="t" className="text-warn">Yes</span> : "None"],
          ]}
        />
        <Link href={`/app/agents/${r.agent_id}`} className="block border-t border-line py-3 text-[13px] font-medium text-accent-fg hover:underline">
          Open agent →
        </Link>
      </Panel>
      </div>
    </>
  );
}
