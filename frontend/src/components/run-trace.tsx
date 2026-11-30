"use client";

import { AlertTriangle, Check, ChevronRight, Loader2, PenLine, ShieldAlert, Wrench, X } from "lucide-react";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LogoMark } from "@/components/sidebar";
import { cableColor } from "@/lib/cables";
import type { Run, RunStatus, Step } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUS: Record<RunStatus, { label: string; badge: string; dot: string }> = {
  running: { label: "Running", badge: "border-accent/20 bg-accent-dim text-accent-fg", dot: "bg-accent animate-pulse" },
  awaiting_approval: { label: "Needs approval", badge: "border-warn/25 bg-warn-dim text-warn", dot: "bg-warn" },
  completed: { label: "Completed", badge: "border-ok/20 bg-ok-dim text-ok", dot: "bg-ok" },
  failed: { label: "Failed", badge: "border-danger/20 bg-danger-dim text-danger", dot: "bg-danger" },
  cancelled: { label: "Cancelled", badge: "text-muted", dot: "bg-faint" },
};

export function RunStatusBadge({ status }: { status: RunStatus }) {
  const s = STATUS[status];
  return (
    <Badge className={s.badge}>
      {status === "running" ? <Loader2 className="size-3 animate-spin" /> : <span className={cn("size-1.5 rounded-full", s.dot)} />}
      {s.label}
    </Badge>
  );
}

export function RunStatusDot({ status, className }: { status: RunStatus; className?: string }) {
  return <span role="img" aria-label={STATUS[status].label} title={STATUS[status].label} className={cn("inline-block size-2 shrink-0 rounded-full", STATUS[status].dot, className)} />;
}

export function WriteBadge() {
  return (
    <Badge className="border-line bg-surface text-muted" title="Can change data in an external system. Requires approval unless auto-approved.">
      <PenLine className="size-3" /> Writes
    </Badge>
  );
}

function Json({ value }: { value: unknown }) {
  const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return (
    <pre className="max-h-72 overflow-auto rounded-md border border-line bg-surface-2 p-3 font-mono text-[12px] leading-relaxed break-words whitespace-pre-wrap text-fg">{text}</pre>
  );
}

function prettyOutput(output: string): unknown {
  try {
    return JSON.parse(output);
  } catch {
    return output;
  }
}

function ToolStep({ call, result }: { call?: Extract<Step, { type: "tool_call" }>; result?: Extract<Step, { type: "tool_result" }> }) {
  const [open, setOpen] = useState(false);
  const name = call?.tool ?? result?.tool ?? "tool";
  const failed = result && !result.ok;
  const suspicious = !!result?.suspicious?.length;
  const id = `tool-${call?.tool_use_id ?? result?.tool_use_id}`;
  return (
    <div className={cn("animate-in ml-9 rounded-lg border bg-surface", failed ? "border-danger/25" : suspicious ? "border-warn/35" : "border-line")}>
      <button
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-controls={id}
        className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-[12.5px] hover:bg-surface-2"
      >
        <ChevronRight className={cn("size-3.5 text-faint transition-transform", open && "rotate-90")} />
        {call ? <span aria-hidden className="size-2 rounded-full" style={{ background: cableColor(call.integration) }} /> : <Wrench className="size-3.5 text-faint" />}
        <span className="font-mono text-[12px]">{name}</span>
        {call?.writes && <WriteBadge />}
        {suspicious && (
          <Badge className="border-warn/30 bg-warn-dim text-warn" title={result?.suspicious?.join(", ")}>
            <AlertTriangle className="size-3" /> Instruction-like text
          </Badge>
        )}
        <span className="ml-auto text-[12px] text-faint">
          {!result ? <Loader2 className="size-3.5 animate-spin" /> : failed ? <span className="text-danger">Failed</span> : `${result.duration_ms ?? 0} ms`}
        </span>
      </button>
      {open && (
        <div id={id} className="space-y-3 border-t border-line px-3 py-3">
          {call && (
            <div>
              <div className="mb-1 text-[11.5px] font-medium text-muted">Input</div>
              <Json value={call.input} />
            </div>
          )}
          {result && (
            <div>
              <div className="mb-1 text-[11.5px] font-medium text-muted">
                Output{" "}
                {result.ok && <span className="font-normal text-faint">· untrusted external data{result.truncated ? ", truncated" : ""}</span>}
              </div>
              <Json value={prettyOutput(result.output)} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function ApprovalCard({
  run,
  onDecide,
  busy,
  canDecide = true,
}: {
  run: Run;
  onDecide: (d: Record<string, boolean>) => void;
  busy: boolean;
  canDecide?: boolean;
}) {
  const tainted = run.steps?.some((s) => s.type === "approval_requested" && s.reason === "tainted");
  const all = (v: boolean) => Object.fromEntries(run.pending.map((p) => [p.id, v]));
  return (
    <section aria-label="Approval required" className="animate-in ml-9 rounded-lg border border-warn/35 bg-surface shadow-[var(--shadow-card)]">
      <div className="flex items-start gap-2.5 border-b border-warn/20 bg-warn-dim px-4 py-3 rounded-t-lg">
        <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warn" />
        <div>
          <div className="text-[13px] font-semibold text-warn">
            {run.pending.length === 1 ? "This action needs your approval" : `${run.pending.length} actions need your approval`}
          </div>
          <p className="text-[12.5px] text-warn">
            {tainted
              ? "Earlier tool output contained instruction-like text, so auto-approval is suspended. Make sure this is what you asked for."
              : "It will change data in an external system. Nothing is sent until you approve."}
          </p>
        </div>
      </div>
      <div className="space-y-3 p-4">
        {run.pending.map((p) => (
          <div key={p.id}>
            <div className="mb-1.5 font-mono text-[12.5px] font-medium">{p.name}</div>
            <Json value={p.input} />
          </div>
        ))}
        {canDecide ? (
          <div className="flex gap-2 pt-1">
            <Button variant="primary" disabled={busy} onClick={() => onDecide(all(true))}>
              <Check /> {run.pending.length > 1 ? "Approve all" : "Approve"}
            </Button>
            <Button disabled={busy} onClick={() => onDecide(all(false))}>
              <X /> Reject
            </Button>
          </div>
        ) : (
          <p className="rounded-md bg-surface-2 px-3 py-2 text-[12.5px] text-muted">
            Waiting for an approver. You can see exactly what would be sent, but only an approver or admin can decide.
          </p>
        )}
      </div>
    </section>
  );
}

function AssistantMark() {
  return (
    <span aria-hidden className="mt-0.5 grid size-7 shrink-0 place-items-center text-accent">
      <LogoMark className="size-6" />
    </span>
  );
}

export function RunTrace({
  run,
  onDecide,
  busy = false,
  canDecide = true,
}: {
  run: Run;
  onDecide?: (d: Record<string, boolean>) => void;
  busy?: boolean;
  canDecide?: boolean;
}) {
  const steps = run.steps ?? [];
  const results = new Map(steps.filter((s): s is Extract<Step, { type: "tool_result" }> => s.type === "tool_result").map((s) => [s.tool_use_id, s]));
  const calls = new Set(steps.filter((s) => s.type === "tool_call").map((s) => (s as Extract<Step, { type: "tool_call" }>).tool_use_id));
  return (
    <div className="space-y-3">
      {steps.map((s, i) => {
        switch (s.type) {
          case "user":
            return (
              <div key={i} className="animate-in flex justify-end">
                <div className="max-w-[80%] rounded-2xl rounded-br-sm bg-surface-2 px-3.5 py-2 text-[14px] leading-relaxed whitespace-pre-wrap">{s.text}</div>
              </div>
            );
          case "assistant":
            return (
              <div key={i} className="animate-in flex max-w-[90%] gap-2">
                <AssistantMark />
                <div className="pt-1 text-[14px] leading-relaxed whitespace-pre-wrap">{s.text}</div>
              </div>
            );
          case "tool_call":
            return <ToolStep key={i} call={s} result={results.get(s.tool_use_id)} />;
          case "tool_result":
            return calls.has(s.tool_use_id) ? null : <ToolStep key={i} result={s} />;
          case "approval":
            return (
              <div key={i} className={cn("ml-9 flex items-center gap-1.5 text-[12.5px]", s.approved ? "text-ok" : "text-danger")}>
                {s.approved ? <Check className="size-3.5" /> : <X className="size-3.5" />}
                {s.by ? s.by : "You"} {s.approved ? "approved" : "rejected"} <span className="font-mono">{s.tool}</span>
              </div>
            );
          case "error":
            return (
              <div key={i} role="alert" className="ml-9 rounded-lg border border-danger/20 bg-danger-dim px-3 py-2 text-[13px] text-danger">
                {s.message}
              </div>
            );
          default:
            return null;
        }
      })}
      {run.status === "awaiting_approval" && onDecide && <ApprovalCard run={run} onDecide={onDecide} busy={busy} canDecide={canDecide} />}
      {run.status === "running" && (
        <div className="ml-9 flex items-center gap-2 text-[13px] text-muted" role="status">
          <Loader2 className="size-3.5 animate-spin" /> Working…
        </div>
      )}
    </div>
  );
}
