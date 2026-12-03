"use client";

import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { WriteBadge } from "@/components/run-trace";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { fieldClass, Input } from "@/components/ui/input";
import { cableColor } from "@/lib/cables";
import type { AgentInput, Integration } from "@/lib/types";
import { cn } from "@/lib/utils";

function FormSection({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-4 border-b border-line py-7 first:pt-0 last:border-b-0 lg:grid-cols-[220px_minmax(0,1fr)] lg:gap-10">
      <div>
        <h2 className="text-[14px] font-semibold">{title}</h2>
        <p className="mt-1 text-[13px] leading-relaxed text-muted">{description}</p>
      </div>
      <div className="space-y-4">{children}</div>
    </section>
  );
}

function Field({ id, label, hint, children }: { id: string; label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-[13px] font-medium">
        {label}
      </label>
      {children}
      {hint && <p className="mt-1.5 text-[12.5px] text-muted">{hint}</p>}
    </div>
  );
}

export function AgentForm({
  initial,
  integrations,
  models,
  onSave,
  saving,
  error,
  submitLabel = "Save changes",
  onCancel,
}: {
  initial: AgentInput;
  integrations: Integration[];
  models: string[];
  onSave: (a: AgentInput) => void;
  saving: boolean;
  error: string | null;
  submitLabel?: string;
  onCancel?: () => void;
}) {
  const [a, setA] = useState<AgentInput>(initial);
  const set = <K extends keyof AgentInput>(k: K, v: AgentInput[K]) => setA((p) => ({ ...p, [k]: v }));
  const dirty = JSON.stringify(a) !== JSON.stringify(initial);

  function toggleTool(name: string, on: boolean) {
    setA((p) => ({
      ...p,
      tools: on ? [...p.tools, name] : p.tools.filter((t) => t !== name),
      auto_approve: on ? p.auto_approve : p.auto_approve.filter((t) => t !== name),
    }));
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSave(a);
      }}
    >
      <FormSection title="Basics" description="How the agent appears to your team, and which Claude model it uses.">
        <Field id="name" label="Name">
          <Input id="name" value={a.name} maxLength={80} required onChange={(e) => set("name", e.target.value)} placeholder="e.g. Support triage" />
        </Field>
        <Field id="desc" label="Description" hint="Shown in the agent list.">
          <Input id="desc" value={a.description} maxLength={500} onChange={(e) => set("description", e.target.value)} placeholder="What this agent is for" />
        </Field>
        <Field id="model" label="Model">
          <select id="model" value={a.model} onChange={(e) => set("model", e.target.value)} className={cn(fieldClass, "h-9 max-w-xs")}>
            {models.map((m) => (
              <option key={m}>{m}</option>
            ))}
          </select>
        </Field>
      </FormSection>

      <FormSection title="Instructions" description="The agent's job, tone and rules. Platform safety rules are always applied on top and take priority.">
        <Field id="instructions" label="Instructions" hint={`${a.instructions.length.toLocaleString("en")} / 8,000 characters`}>
          <textarea
            id="instructions"
            value={a.instructions}
            maxLength={8000}
            rows={8}
            onChange={(e) => set("instructions", e.target.value)}
            placeholder={"You triage incoming GitHub issues.\n- Group them by theme\n- Suggest labels\n- Only create issues when asked"}
            className={cn(fieldClass, "py-2 leading-relaxed")}
          />
        </Field>
      </FormSection>

      <FormSection
        title="Tools"
        description="The agent can only call the tools you enable. Tools marked Writes change data and pause for approval unless you allow them to run automatically."
      >
        {integrations.map((integ) => (
          <fieldset key={integ.id} className="overflow-hidden rounded-lg border border-line">
            <legend className="sr-only">{integ.name}</legend>
            <div className="flex items-center justify-between border-b border-line bg-surface-2 px-3.5 py-2 text-[13px]">
              <span className="flex items-center gap-2 font-medium">
                <span aria-hidden className="size-2.5 rounded-full" style={{ background: cableColor(integ.id) }} />
                {integ.name}
              </span>
              {integ.connected ? (
                <span className="text-[12.5px] text-muted">{integ.category === "mcp" ? "MCP server" : integ.requires_connection ? integ.connection?.identity || "Connected" : "No account needed"}</span>
              ) : (
                <Link href="/app/integrations" className="text-[12.5px] font-medium text-accent hover:underline">
                  Connect
                </Link>
              )}
            </div>
            <div className="divide-y divide-line">
              {integ.tools.map((t) => {
                const on = a.tools.includes(t.name);
                const auto = a.auto_approve.includes(t.name);
                return (
                  <div key={t.name} className="flex flex-col gap-2 px-3.5 py-3 sm:flex-row sm:items-center">
                    <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-3">
                      <Checkbox checked={on} onCheckedChange={(v) => toggleTool(t.name, v === true)} aria-describedby={`${t.name}-desc`} />
                      <span className="min-w-0">
                        <span className="flex items-center gap-2 font-mono text-[12.5px]">
                          {t.name}
                          {t.writes && <WriteBadge />}
                        </span>
                        <span id={`${t.name}-desc`} className="block text-[12.5px] text-muted">
                          {t.description}
                        </span>
                      </span>
                    </label>
                    {t.writes && on && (
                      <label className="flex shrink-0 cursor-pointer items-center gap-2 pl-7 text-[12.5px] text-muted sm:pl-0">
                        <Checkbox
                          checked={auto}
                          onCheckedChange={(v) => set("auto_approve", v === true ? [...a.auto_approve, t.name] : a.auto_approve.filter((x) => x !== t.name))}
                        />
                        Run without approval
                      </label>
                    )}
                  </div>
                );
              })}
            </div>
          </fieldset>
        ))}
        {a.auto_approve.length > 0 && (
          <p className="rounded-md border border-warn/20 bg-warn-dim px-3 py-2 text-[12.5px] text-warn">
            Auto-approved tools still pause if earlier tool output in the same run looks like a prompt-injection attempt.
          </p>
        )}
      </FormSection>

      <FormSection title="Limits" description="Caps how many model calls a single run may make. The server enforces its own maximum as well.">
        <Field id="steps" label="Max model calls per run">
          <Input
            id="steps"
            type="number"
            min={1}
            max={50}
            value={a.max_steps}
            onChange={(e) => set("max_steps", Math.max(1, Math.min(50, Number(e.target.value) || 1)))}
            className="tabular max-w-[120px]"
          />
        </Field>
      </FormSection>

      <div className="sticky bottom-0 -mx-4 flex items-center justify-end gap-2 border-t border-line bg-bg/90 px-4 py-3 backdrop-blur sm:mx-0 sm:px-0">
        {error && (
          <p role="alert" className="mr-auto text-[13px] text-danger">
            {error}
          </p>
        )}
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        )}
        <Button type="submit" variant="primary" disabled={saving || !a.name.trim() || (!dirty && submitLabel === "Save changes")}>
          {saving && <Loader2 className="animate-spin" />} {submitLabel}
        </Button>
      </div>
    </form>
  );
}
