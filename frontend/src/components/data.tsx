import { CABLE, cableColor } from "@/lib/cables";
import { cn } from "@/lib/utils";

/** A metric tile: label, large value, optional hint. */
export function Metric({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint?: React.ReactNode; tone?: "warn" | "ok" }) {
  return (
    <div className="card-glass rounded-xl px-4 py-3.5">
      <div className="text-[12.5px] text-muted">{label}</div>
      <div className={cn("tabular mt-1.5 text-[24px] leading-none font-semibold tracking-[-0.02em]", tone === "warn" && "text-warn", tone === "ok" && "text-ok")}>{value}</div>
      {hint && <div className="mt-1.5 text-[12px] text-faint">{hint}</div>}
    </div>
  );
}

/** Coloured dots for the integrations an agent uses. */
export function IntegrationDots({ ids, className }: { ids: string[]; className?: string }) {
  const unique = [...new Set(ids)];
  return (
    <span className={cn("flex items-center gap-1", className)} role="img" aria-label={`Integrations: ${unique.map((id) => CABLE[id]?.label ?? id).join(", ")}`}>
      {unique.map((id) => (
        <span key={id} title={CABLE[id]?.label ?? id} className="size-2 rounded-full" style={{ background: cableColor(id) }} />
      ))}
    </span>
  );
}

/** Key/value facts for side panels. */
export function Facts({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="divide-y divide-line text-[13px]">
      {rows.map(([k, v]) => (
        <div key={k} className="flex items-center justify-between gap-4 py-2.5">
          <dt className="text-muted">{k}</dt>
          <dd className="min-w-0 truncate text-right">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Panel({ title, children, className, action }: { title?: string; children: React.ReactNode; className?: string; action?: React.ReactNode }) {
  return (
    <section className={cn("card-glass rounded-xl", className)}>
      {title && (
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <h2 className="text-[13px] font-semibold">{title}</h2>
          {action}
        </div>
      )}
      <div className="px-4 py-1.5">{children}</div>
    </section>
  );
}
