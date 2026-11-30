"use client";

import { Bot, CornerDownLeft, History, Plug, Plus, Search, Settings } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { api } from "@/lib/api";
import type { Agent } from "@/lib/types";
import { cn } from "@/lib/utils";

type Item = { id: string; label: string; hint: string; href: string; icon: typeof Bot; group: string };

const STATIC: Item[] = [
  { id: "new", label: "Create new agent", hint: "Agents", href: "/app/agents/new", icon: Plus, group: "Actions" },
  { id: "int", label: "Connect an integration", hint: "Integrations", href: "/app/integrations", icon: Plug, group: "Actions" },
  { id: "agents", label: "Agents", hint: "Go to", href: "/app", icon: Bot, group: "Navigate" },
  { id: "runs", label: "Runs", hint: "Go to", href: "/app/runs", icon: History, group: "Navigate" },
  { id: "settings", label: "Settings", hint: "Go to", href: "/app/settings", icon: Settings, group: "Navigate" },
];

export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onOpenChange(!open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);
  return open ? <PaletteDialog onClose={() => onOpenChange(false)} /> : null;
}

function PaletteDialog({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const [agents, setAgents] = useState<Agent[]>([]);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api.agents().then(setAgents, () => setAgents([]));
    input.current?.focus();
  }, []);

  const items = useMemo(() => {
    const all: Item[] = [
      ...agents.map((a) => ({ id: a.id, label: a.name, hint: `${a.tools.length} tools`, href: `/app/agents/${a.id}`, icon: Bot, group: "Agents" })),
      ...STATIC,
    ];
    const t = q.trim().toLowerCase();
    return t ? all.filter((i) => i.label.toLowerCase().includes(t) || i.group.toLowerCase().includes(t)) : all;
  }, [agents, q]);

  const go = (i: Item | undefined) => {
    if (!i) return;
    onClose();
    router.push(i.href);
  };
  let lastGroup = "";

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 px-4 pt-[14vh]" onMouseDown={onClose}>
      <div
        role="dialog"
        aria-label="Command menu"
        className="animate-pop w-full max-w-lg overflow-hidden rounded-xl border border-line-strong bg-surface shadow-[var(--shadow-pop)]"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-line px-4">
          <Search className="size-4 text-faint" />
          <input
            ref={input}
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setActive(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setActive((a) => Math.min(a + 1, items.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActive((a) => Math.max(a - 1, 0));
              } else if (e.key === "Enter") go(items[active]);
              else if (e.key === "Escape") onClose();
            }}
            placeholder="Search agents or jump to…"
            aria-label="Search"
            className="h-12 flex-1 bg-transparent text-[14px] outline-none placeholder:text-faint focus-visible:outline-none"
          />
          <kbd className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-sans text-[11px] text-muted">Esc</kbd>
        </div>
        <div className="max-h-80 overflow-y-auto p-2">
          {items.length === 0 && <p className="px-3 py-6 text-center text-[13px] text-muted">No results</p>}
          {items.map((it, idx) => {
            const header = it.group !== lastGroup ? ((lastGroup = it.group), it.group) : null;
            const Icon = it.icon;
            return (
              <div key={it.id + it.group}>
                {header && <div className="px-2.5 pt-2 pb-1 text-[11px] font-medium text-faint">{header}</div>}
                <button
                  onMouseEnter={() => setActive(idx)}
                  onClick={() => go(it)}
                  className={cn("flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-[13px]", idx === active && "bg-surface-2")}
                >
                  <Icon className={cn("size-4", idx === active ? "text-fg" : "text-faint")} />
                  <span className="flex-1 truncate">{it.label}</span>
                  <span className="text-[11.5px] text-faint">{it.hint}</span>
                  {idx === active && <CornerDownLeft className="size-3.5 text-muted" />}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
