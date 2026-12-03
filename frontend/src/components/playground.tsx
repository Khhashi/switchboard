"use client";

import { ArrowUp, Loader2, RotateCcw, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { RunStatusBadge, RunTrace } from "@/components/run-trace";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import type { Agent, Run } from "@/lib/types";

const SUGGEST: Record<string, string> = {
  calculator: "What is 1499*12*0.85?",
  get_current_time: "What time is it in Oslo?",
  weather_forecast: "What's the weather in Bergen this week?",
  github_list_issues: "Summarise open issues in vercel/next.js",
  slack_list_channels: "Which Slack channels do we have?",
  slack_post_message: 'Post "Deploy finished ✅" to C0123ABCDE',
  github_create_issue: 'Create issue "Fix login redirect" in acme/web',
};

export function Playground({ agent, demoMode, canDecide = true }: { agent: Agent; demoMode: boolean; canDecide?: boolean }) {
  const [thread, setThread] = useState<Run[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const last = thread[thread.length - 1];

  // Poll the latest run while it is running.
  useEffect(() => {
    if (!last || last.status !== "running") return;
    const t = setTimeout(async () => {
      try {
        const fresh = await api.run(last.id);
        setThread((th) => th.map((r) => (r.id === fresh.id ? fresh : r)));
      } catch (e) {
        setError(e instanceof ApiError ? e.message : "Lost connection to the run");
      }
    }, 700);
    return () => clearTimeout(t);
  }, [last]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "nearest" });
  }, [thread]);

  async function send(e?: React.FormEvent) {
    e?.preventDefault();
    const input = text.trim();
    if (!input || busy || last?.status === "running" || last?.status === "awaiting_approval") return;
    setBusy(true);
    setError(null);
    try {
      const run = await api.startRun(agent.id, input, last?.status === "completed" ? last.id : undefined);
      setThread((th) => [...th, run]);
      setText("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start run");
    } finally {
      setBusy(false);
    }
  }

  async function decide(decisions: Record<string, boolean>) {
    if (!last) return;
    setBusy(true);
    try {
      await api.decide(last.id, decisions);
      setThread((th) => th.map((r) => (r.id === last.id ? { ...r, status: "running", pending: [] } : r)));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not submit decision");
    } finally {
      setBusy(false);
    }
  }

  const blocked = last?.status === "running" || last?.status === "awaiting_approval";
  const usage = thread.reduce((n, r) => n + r.input_tokens + r.output_tokens, 0);

  return (
    <div className="flex h-[min(680px,calc(100vh-300px))] min-h-[460px] flex-col overflow-hidden card-glass rounded-xl">
      <div className="flex h-11 items-center justify-between border-b border-line px-4">
        <div className="flex items-center gap-2 text-[12.5px] text-muted">
          {last ? <RunStatusBadge status={last.status} /> : "New conversation"}
          {usage > 0 && <span className="tabular text-faint">{usage.toLocaleString("en")} tokens</span>}
        </div>
        {thread.length > 0 && (
          <Button size="sm" variant="ghost" onClick={() => setThread([])} disabled={busy}>
            <RotateCcw /> New conversation
          </Button>
        )}
      </div>
      <div className="flex-1 space-y-4 overflow-y-auto px-5 py-5" aria-live="polite">
        {thread.length === 0 && (
          <div className="mx-auto flex h-full max-w-lg flex-col items-center justify-center text-center text-[13px] text-muted">
            <span className="mb-3 grid size-9 place-items-center rounded-lg border border-line bg-surface text-muted shadow-[var(--shadow-card)]">
              <Sparkles className="size-4" />
            </span>
            <p className="text-[15px] font-semibold text-fg">Try {agent.name}</p>
            <p className="mt-1">
              Every tool call is shown with its input and output. Actions that change external data wait for your approval.
            </p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
              {agent.tools
                .map((t) => SUGGEST[t])
                .filter((s, i, arr): s is string => !!s && arr.indexOf(s) === i)
                .slice(0, 4)
                .map((s) => (
                  <button
                    key={s}
                    onClick={() => setText(s)}
                    className="rounded-md border border-line bg-surface px-3 py-1.5 text-[13px] text-fg shadow-[var(--shadow-card)] transition-colors hover:border-line-strong hover:bg-surface-2"
                  >
                    {s}
                  </button>
                ))}
            </div>
            {demoMode && (
              <p className="mt-5 text-[12px] text-faint">
                Demo model: replies are scripted from keywords, not generated by AI.
              </p>
            )}
          </div>
        )}
        {thread.map((r) => (
          <RunTrace key={r.id} run={r} onDecide={r.id === last?.id ? decide : undefined} busy={busy} canDecide={canDecide} />
        ))}
        {error && <p role="alert" className="text-[13px] text-danger">{error}</p>}
        <div ref={bottom} />
      </div>
      <form onSubmit={send} className="m-3 mt-0 flex items-end gap-2 rounded-lg border border-line-strong bg-surface p-1.5 pl-2 shadow-[0_1px_2px_rgb(24_24_27/0.05)] transition-shadow focus-within:border-accent focus-within:ring-3 focus-within:ring-accent/15">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) send(e);
          }}
          rows={1}
          maxLength={8000}
          placeholder={blocked ? "Waiting for the agent…" : `Message ${agent.name}`}
          disabled={blocked}
          aria-label="Message"
          className="max-h-40 min-h-9 flex-1 resize-none bg-transparent px-1.5 py-2 text-[14px] outline-none placeholder:text-faint focus-visible:outline-none disabled:opacity-60"
        />
        <Button type="submit" variant="primary" size="icon" className="size-8" disabled={!text.trim() || busy || blocked} aria-label="Send">
          {busy ? <Loader2 className="animate-spin" /> : <ArrowUp />}
        </Button>
      </form>
    </div>
  );
}
