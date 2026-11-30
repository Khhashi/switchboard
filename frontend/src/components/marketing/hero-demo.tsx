"use client";

import { useState } from "react";

import { cn } from "@/lib/utils";

import { ProductDemo, SCENARIOS } from "./product-demo";

export function HeroDemo() {
  const [id, setId] = useState(SCENARIOS[0].id);
  return (
    <div>
      <div role="tablist" aria-label="Choose an example" className="mx-auto mb-5 flex w-fit gap-1 rounded-full border border-line bg-surface/80 p-1 backdrop-blur">
        {SCENARIOS.map((s) => (
          <button
            key={s.id}
            role="tab"
            aria-selected={s.id === id}
            onClick={() => setId(s.id)}
            className={cn("h-8 rounded-full px-3.5 text-[13px] transition-colors sm:px-4", s.id === id ? "bg-ink text-on-ink shadow-sm" : "text-muted hover:text-fg")}
          >
            {s.label}
          </button>
        ))}
      </div>
      <div className="relative">
        <div aria-hidden className="pointer-events-none absolute -inset-x-10 -top-16 bottom-0 bg-[radial-gradient(50%_55%_at_50%_30%,var(--glow),transparent_70%)] blur-2xl" />
        <div data-theme="dark" className="relative mx-auto max-w-[980px] rounded-xl">
          <ProductDemo scenarioId={id} />
        </div>
      </div>
    </div>
  );
}
