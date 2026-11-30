"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";

import { cn } from "@/lib/utils";

export type ThemeChoice = "system" | "light" | "dark";
const KEY = "switchboard-theme";
const listeners = new Set<() => void>();

function read(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

export function applyTheme(choice: ThemeChoice) {
  try {
    if (choice === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, choice);
  } catch {
    /* storage unavailable */
  }
  const root = document.documentElement;
  if (choice === "system") delete root.dataset.theme;
  else root.dataset.theme = choice;
  listeners.forEach((l) => l());
}

/** Runs before first paint (inlined in <head>) so there is no flash of the wrong theme. */
export const THEME_BOOT = `try{var t=localStorage.getItem("${KEY}");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}`;

const OPTIONS: { v: ThemeChoice; label: string; icon: typeof Sun }[] = [
  { v: "system", label: "System", icon: Monitor },
  { v: "light", label: "Light", icon: Sun },
  { v: "dark", label: "Dark", icon: Moon },
];

export function ThemeToggle({ className }: { className?: string }) {
  const choice = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    read,
    () => "system" as ThemeChoice,
  );
  return (
    <div role="radiogroup" aria-label="Theme" className={cn("flex rounded-md border border-line bg-surface p-0.5", className)}>
      {OPTIONS.map(({ v, label, icon: Icon }) => (
        <button
          key={v}
          role="radio"
          aria-checked={choice === v}
          aria-label={label}
          title={label}
          onClick={() => applyTheme(v)}
          className={cn("grid h-6 flex-1 place-items-center rounded-[5px] text-faint transition-colors hover:text-fg", choice === v && "bg-hover-strong text-fg")}
        >
          <Icon className="size-3.5" />
        </button>
      ))}
    </div>
  );
}
