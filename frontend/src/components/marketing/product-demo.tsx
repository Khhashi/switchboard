"use client";

import { Check, Loader2, Pause, Play, RotateCcw, ShieldAlert, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { cn } from "@/lib/utils";

/**
 * A scripted run shown inside a product window: task → tool calls stream in → the agent stops
 * before changing anything → the visitor approves or rejects → result. Nothing real is called.
 */

type Tool = { name: string; system: string; color: string; result: string };
type Ask = { name: string; system: string; color: string; input: Record<string, string>; reason: string; done: string };
type Scenario = { id: string; label: string; agent: string; task: string; reads: Tool[]; ask: Ask; answer: string; rejected: string };

const C = { zendesk: "#4ac26b", orders: "#5b9dff", bring: "#c7a6ff", tripletex: "#2dd4bf", github: "#ff6369", slack: "#f0b429" };

export const SCENARIOS: Scenario[] = [
  {
    id: "support",
    label: "Customer service",
    agent: "Support agent",
    task: "Ticket #4821: “My order hasn't arrived. Can I get a refund?”",
    reads: [
      { name: "zendesk.get_ticket", system: "Zendesk", color: C.zendesk, result: "Kari Nilsen · order 10593" },
      { name: "orders.get", system: "Order system", color: C.orders, result: "Paid 1 299 kr · shipped 4 days ago" },
      { name: "bring.track", system: "Bring", color: C.bring, result: "Returned to sender" },
    ],
    ask: { name: "payments.refund", system: "Order system", color: C.orders, input: { order: "10593", amount: "1 299 kr", reason: "returned_to_sender" }, reason: "Refunds move money.", done: "Refund issued" },
    answer: "Refunded 1 299 kr and drafted a reply to Kari explaining that the parcel was returned to sender.",
    rejected: "No refund sent. I drafted a reply offering to resend the parcel instead.",
  },
  {
    id: "finance",
    label: "Finance",
    agent: "Finance agent",
    task: "Check this week's supplier invoices against our purchase orders.",
    reads: [
      { name: "tripletex.invoices", system: "Tripletex", color: C.tripletex, result: "23 invoices · 412 870 kr" },
      { name: "orders.purchase_orders", system: "Order system", color: C.orders, result: "21 match · 2 differ" },
    ],
    ask: { name: "slack.post_message", system: "Slack", color: C.slack, input: { channel: "#finance", text: "2 invoices differ: 4 200 kr and 950 kr" }, reason: "Posting is visible to the team.", done: "Posted to #finance" },
    answer: "21 invoices match. Two differ by 4 200 kr and 950 kr, both flagged in #finance.",
    rejected: "Nothing posted. The two mismatches are listed here for you instead.",
  },
  {
    id: "engineering",
    label: "Engineering",
    agent: "Release bot",
    task: "Write release notes for v1.4 and share them with the team.",
    reads: [
      { name: "github.list_merged", system: "GitHub", color: C.github, result: "14 pull requests since v1.3" },
      { name: "github.get_pull", system: "GitHub", color: C.github, result: "#212 fixes the Safari login loop" },
    ],
    ask: { name: "slack.post_message", system: "Slack", color: C.slack, input: { channel: "#releases", text: "v1.4: faster search, Safari login fix, 12 smaller fixes" }, reason: "Posting is visible to the team.", done: "Posted to #releases" },
    answer: "Release notes for v1.4 are posted in #releases.",
    rejected: "Not posted. The notes are ready for you to edit first.",
  },
];

type Phase =
  | { at: "typing"; chars: number }
  | { at: "thinking" }
  | { at: "read"; i: number; done: boolean }
  | { at: "waiting" }
  | { at: "deciding"; approved: boolean }
  | { at: "done"; approved: boolean };

function useReducedMotion() {
  const [reduce] = useState(() => typeof window !== "undefined" && (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false));
  return reduce;
}

export function useDemoRun(scenarioId: string) {
  const reduce = useReducedMotion();
  const s = SCENARIOS.find((x) => x.id === scenarioId) ?? SCENARIOS[0];
  const [phase, setPhase] = useState<Phase>({ at: "typing", chars: 0 });
  const [playing, setPlaying] = useState(true);
  const [prevId, setPrevId] = useState(scenarioId);
  if (prevId !== scenarioId) {
    // Restart when the scenario changes (state reset during render, no effect needed).
    setPrevId(scenarioId);
    setPhase({ at: "typing", chars: 0 });
    setPlaying(true);
  }

  useEffect(() => {
    if (!playing) return;
    const k = reduce ? 0.3 : 1;
    let delay = 0;
    let next: Phase | null = null;
    switch (phase.at) {
      case "typing":
        if (phase.chars < s.task.length) [delay, next] = [reduce ? 0 : 18, { at: "typing", chars: reduce ? s.task.length : phase.chars + 2 }];
        else [delay, next] = [450 * k, { at: "thinking" }];
        break;
      case "thinking":
        [delay, next] = [900 * k, { at: "read", i: 0, done: false }];
        break;
      case "read":
        if (!phase.done) [delay, next] = [950 * k, { at: "read", i: phase.i, done: true }];
        else [delay, next] = [350 * k, phase.i + 1 < s.reads.length ? { at: "read", i: phase.i + 1, done: false } : { at: "waiting" }];
        break;
      case "deciding":
        [delay, next] = [900 * k, { at: "done", approved: phase.approved }];
        break;
      default:
        return;
    }
    const t = setTimeout(() => next && setPhase(next), delay);
    return () => clearTimeout(t);
  }, [phase, playing, reduce, s]);

  const restart = useCallback(() => {
    setPhase({ at: "typing", chars: 0 });
    setPlaying(true);
  }, []);
  const decide = (approved: boolean) => phase.at === "waiting" && setPhase({ at: "deciding", approved });
  return { s, phase, playing, setPlaying, restart, decide };
}

function StatusPill({ phase }: { phase: Phase }) {
  const map =
    phase.at === "waiting"
      ? { t: "Needs approval", c: "border-warn/30 bg-warn-dim text-warn", d: "bg-warn lamp-blink" }
      : phase.at === "done"
        ? { t: "Completed", c: "border-ok/25 bg-ok-dim text-ok", d: "bg-ok" }
        : { t: "Running", c: "border-accent/30 bg-accent-dim text-accent-fg", d: "bg-accent lamp-blink" };
  return (
    <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[12px] font-medium", map.c)}>
      <span className={cn("size-1.5 rounded-full", map.d)} />
      {map.t}
    </span>
  );
}

export function ProductDemo({ scenarioId, className }: { scenarioId: string; className?: string }) {
  const { s, phase, playing, setPlaying, restart, decide } = useDemoRun(scenarioId);
  const typed = phase.at === "typing" ? s.task.slice(0, phase.chars) : s.task;
  const shownReads = phase.at === "typing" || phase.at === "thinking" ? 0 : phase.at === "read" ? phase.i + 1 : s.reads.length;
  const showAsk = phase.at === "waiting" || phase.at === "deciding" || phase.at === "done";
  const decision = phase.at === "deciding" || phase.at === "done" ? phase.approved : null;

  return (
    <div className={cn("overflow-hidden rounded-xl border border-line-strong bg-surface shadow-[var(--shadow-pop)]", className)}>
      {/* window chrome */}
      <div className="flex h-10 items-center gap-3 border-b border-line bg-canvas px-3.5">
        <div className="flex gap-1.5" aria-hidden>
          <span className="size-2.5 rounded-full bg-white/15" />
          <span className="size-2.5 rounded-full bg-white/15" />
          <span className="size-2.5 rounded-full bg-white/15" />
        </div>
        <span className="truncate text-[12.5px] text-faint">switchboard / agents / {s.agent.toLowerCase().replace(/ /g, "-")}</span>
        <div className="ml-auto flex gap-0.5">
          <button
            onClick={() => setPlaying((p) => !p)}
            disabled={phase.at === "done" || phase.at === "waiting"}
            aria-label={playing ? "Pause demo" : "Play demo"}
            className="grid size-7 place-items-center rounded-md text-faint hover:bg-white/5 hover:text-fg disabled:opacity-30"
          >
            {playing ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
          </button>
          <button onClick={restart} aria-label="Restart demo" className="grid size-7 place-items-center rounded-md text-faint hover:bg-white/5 hover:text-fg">
            <RotateCcw className="size-3.5" />
          </button>
        </div>
      </div>

      <div className="grid md:grid-cols-[200px_minmax(0,1fr)]">
        {/* mini sidebar */}
        <aside className="hidden border-r border-line bg-canvas/60 p-2.5 md:block" aria-hidden>
          <div className="px-2 pt-1 pb-2 text-[11.5px] text-faint">Agents</div>
          {SCENARIOS.map((x) => (
            <div key={x.id} className={cn("flex items-center gap-2 rounded-md px-2 py-1.5 text-[13px]", x.id === s.id ? "bg-white/[0.06] text-fg" : "text-muted")}>
              <span className="grid size-5 place-items-center rounded bg-white/[0.08] text-[10px] font-semibold">{x.agent[0]}</span>
              {x.agent}
            </div>
          ))}
          <div className="mt-4 px-2 pb-2 text-[11.5px] text-faint">Connected</div>
          {[...new Map([...s.reads, s.ask].map((t) => [t.system, t.color])).entries()].map(([sys, color]) => (
            <div key={sys} className="flex items-center gap-2 px-2 py-1 text-[12.5px] text-muted">
              <span className="size-1.5 rounded-full" style={{ background: color }} />
              {sys}
            </div>
          ))}
        </aside>

        {/* run */}
        <div className="flex min-h-[440px] flex-col">
          <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5 sm:px-5">
            <span className="text-[13.5px] font-medium">{s.agent}</span>
            <StatusPill phase={phase} />
          </div>
          <div className="flex-1 space-y-3 px-4 py-4 sm:px-5" aria-live="polite">
            <div className="flex justify-end">
              <p className="max-w-[85%] rounded-2xl rounded-br-sm bg-surface-3 px-3.5 py-2 text-[14px] leading-snug">
                {typed}
                {phase.at === "typing" && <span className="lamp-blink ml-0.5 inline-block h-3.5 w-px translate-y-0.5 bg-fg" />}
              </p>
            </div>

            {phase.at !== "typing" && (
              <p className="animate-in text-[13.5px] text-muted">
                {phase.at === "thinking" ? <span className="lamp-blink">Planning the steps…</span> : `I'll check ${s.reads.map((r) => r.system).filter((v, i, a) => a.indexOf(v) === i).join(", ")} first.`}
              </p>
            )}

            {shownReads > 0 && (
              <ol className="overflow-hidden rounded-lg border border-line">
                {s.reads.slice(0, shownReads).map((r, i) => {
                  const running = phase.at === "read" && phase.i === i && !phase.done;
                  return (
                    <li key={i} className="animate-in flex items-center gap-3 border-b border-line bg-canvas/50 px-3 py-2.5 last:border-b-0">
                      {running ? <Loader2 className="size-3.5 shrink-0 animate-spin text-faint" /> : <Check className="size-3.5 shrink-0 text-ok" />}
                      <span className="size-1.5 shrink-0 rounded-full" style={{ background: r.color }} aria-hidden />
                      <code className="shrink-0 font-mono text-[12.5px]">{r.name}</code>
                      <span className="min-w-0 truncate text-[12.5px] text-muted">{running ? "…" : r.result}</span>
                    </li>
                  );
                })}
              </ol>
            )}

            {showAsk && (
              <div className={cn("animate-in overflow-hidden rounded-lg border", decision === null ? "border-warn/35" : decision ? "border-ok/30" : "border-danger/30")}>
                <div className={cn("flex items-center gap-2 px-3.5 py-2.5 text-[13px] font-medium", decision === null ? "bg-warn-dim text-warn" : decision ? "bg-ok-dim text-ok" : "bg-danger-dim text-danger")}>
                  {decision === null ? <ShieldAlert className="size-4" /> : decision ? <Check className="size-4" /> : <X className="size-4" />}
                  {decision === null ? `Approval needed · ${s.ask.reason}` : decision ? `You approved · ${s.ask.done}` : "You rejected · nothing was sent"}
                </div>
                <div className="px-3.5 py-3">
                  <div className="mb-1.5 flex items-center gap-2">
                    <span className="size-1.5 rounded-full" style={{ background: s.ask.color }} aria-hidden />
                    <code className="font-mono text-[12.5px]">{s.ask.name}</code>
                  </div>
                  <pre className="overflow-x-auto rounded-md bg-canvas px-3 py-2 font-mono text-[12px] leading-relaxed text-muted">
                    {Object.entries(s.ask.input)
                      .map(([k, v]) => `${k}: ${v}`)
                      .join("\n")}
                  </pre>
                  {decision === null && (
                    <div className="mt-3 flex gap-2">
                      <button onClick={() => decide(true)} className="inline-flex h-8 items-center gap-1.5 rounded-md bg-ink px-3 text-[13px] font-medium text-on-ink hover:bg-ink-hover">
                        <Check className="size-3.5" /> Approve
                      </button>
                      <button onClick={() => decide(false)} className="inline-flex h-8 items-center gap-1.5 rounded-md border border-line-strong bg-surface-2 px-3 text-[13px] hover:bg-surface-3">
                        <X className="size-3.5" /> Reject
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}

            {phase.at === "done" && <p className="animate-in text-[14px] leading-relaxed">{phase.approved ? s.answer : s.rejected}</p>}
          </div>
          {phase.at === "done" && (
            <div className="border-t border-line px-4 py-2.5 sm:px-5">
              <button onClick={restart} className="inline-flex h-8 items-center gap-1.5 rounded-md px-2 text-[13px] text-muted hover:bg-white/5 hover:text-fg">
                <RotateCcw className="size-3.5" /> Run again
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
