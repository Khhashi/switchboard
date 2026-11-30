import Link from "next/link";

import { Logo } from "@/components/sidebar";

/** Centered card used by sign-in, first-time setup and invite pages. */
export function AuthShell({ title, sub, children, footer }: { title: string; sub?: string; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <div className="relative grid min-h-screen place-items-center overflow-hidden bg-canvas px-4 py-12">
      <div aria-hidden className="cable-stripe absolute inset-x-0 top-0 h-[3px]" />
      <div aria-hidden className="pointer-events-none absolute top-[-260px] left-1/2 h-[520px] w-[820px] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,var(--glow),transparent)]" />
      <div className="relative w-full max-w-[400px]">
        <Link href="/" className="mb-8 flex justify-center" aria-label="Switchboard home">
          <Logo />
        </Link>
        <main className="rounded-2xl border border-line bg-surface p-7 shadow-[var(--shadow-pop)]">
          <h1 className="text-[20px] font-semibold tracking-[-0.02em]">{title}</h1>
          {sub && <p className="mt-1.5 text-[13.5px] leading-relaxed text-muted">{sub}</p>}
          <div className="mt-6">{children}</div>
        </main>
        {footer && <div className="mt-5 text-center text-[12.5px] text-muted">{footer}</div>}
      </div>
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-[13px] font-medium">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[12px] text-muted">{hint}</span>}
    </label>
  );
}

export function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-md border border-danger/25 bg-danger-dim px-3 py-2 text-[13px] text-danger">
      {message}
    </p>
  );
}
