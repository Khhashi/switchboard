"use client";

import { Bot, History, LogOut, Plug, Search, Settings } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

import { initials } from "@/components/agent-avatar";
import { CommandPalette } from "@/components/command-palette";
import { ROLE_LABEL, useSession } from "@/components/session";
import { ThemeToggle } from "@/components/theme-toggle";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/hooks";
import { cn } from "@/lib/utils";

/**
 * A patch cable shaped as an "S": from an open socket (a system waiting to be connected)
 * to a plug (the agent). Inner shapes use the accent's contrast colour so it works in both themes.
 */
export function LogoMark({ className }: { className?: string }) {
  const ink = "var(--color-on-accent, #fff)";
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden>
      <rect x="1" y="1" width="22" height="22" rx="6.5" fill="currentColor" />
      <path d="M15 7.4h-4.2a2.3 2.3 0 0 0 0 4.6h2.4a2.3 2.3 0 0 1 0 4.6H7.4" fill="none" stroke={ink} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="17" cy="7.4" r="2.1" fill="none" stroke={ink} strokeWidth="1.7" />
      <circle cx="7" cy="16.6" r="2" fill={ink} />
    </svg>
  );
}

function UserBlock() {
  const { me, signOut } = useSession();
  if (!me) return null;
  return (
    <div className="mb-1 flex items-center gap-2.5 rounded-md border border-line bg-surface px-2 py-2">
      <span aria-hidden className="grid size-7 shrink-0 place-items-center rounded-full bg-accent-dim text-[11px] font-semibold text-accent-fg">
        {initials(me.user.name || me.user.email)}
      </span>
      <span className="min-w-0 flex-1 leading-tight">
        <span className="block truncate text-[12.5px] font-medium">{me.user.name || me.user.email}</span>
        <span className="block truncate text-[11.5px] text-muted">
          {ROLE_LABEL[me.role]} · {me.org.name}
        </span>
      </span>
      <button
        onClick={() => void signOut()}
        aria-label="Sign out"
        title="Sign out"
        className="grid size-7 shrink-0 place-items-center rounded-md text-faint transition-colors hover:bg-hover-strong hover:text-fg"
      >
        <LogOut className="size-3.5" />
      </button>
    </div>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2 text-fg">
      <LogoMark className="size-[22px] text-accent" />
      <span className="text-[15px] font-semibold tracking-[-0.01em]">Switchboard</span>
    </span>
  );
}

export function Sidebar() {
  const path = usePathname();
  const [cmd, setCmd] = useState(false);
  const runs = useAsync(() => api.runs(), [], () => 5000);
  const health = useAsync(() => api.health(), []);
  const pending = runs.data?.filter((r) => r.status === "awaiting_approval").length ?? 0;

  const nav = [
    { href: "/app", label: "Agents", icon: Bot },
    { href: "/app/integrations", label: "Integrations", icon: Plug },
    { href: "/app/runs", label: "Runs", icon: History, count: pending, countLabel: `${pending} awaiting approval` },
    { href: "/app/settings", label: "Settings", icon: Settings },
  ];
  const isActive = (href: string) => (href === "/app" ? path === "/app" || path.startsWith("/app/agents") : path === href || path.startsWith(`${href}/`));
  const mode = health.data?.mode;

  return (
    <>
      <CommandPalette open={cmd} onOpenChange={setCmd} />
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-line bg-bg px-3 py-3.5 text-fg md:flex">
        <Link href="/" className="flex h-8 items-center rounded-md px-2" aria-label="Switchboard home">
          <Logo />
        </Link>
        <button
          onClick={() => setCmd(true)}
          className="mt-4 mb-3 flex h-8 items-center gap-2 rounded-md border border-line bg-surface px-2.5 text-[13px] text-faint transition-colors hover:border-line-strong hover:text-fg"
        >
          <Search className="size-3.5" />
          Search
          <kbd className="ml-auto font-sans text-[11px] text-faint">⌘K</kbd>
        </button>
        <nav aria-label="Main" className="flex flex-col gap-px">
          {nav.map(({ href, label, icon: Icon, count, countLabel }) => {
            const active = isActive(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative flex h-8 items-center gap-2.5 rounded-md px-2 text-[13px] text-muted transition-colors hover:bg-hover-strong hover:text-fg",
                  active && "bg-hover-strong font-medium text-fg before:absolute before:top-2 before:-left-2 before:h-4 before:w-[3px] before:rounded-r before:bg-accent",
                )}
              >
                <Icon className={cn("size-4", active ? "text-accent" : "text-faint")} />
                {label}
                {!!count && (
                  <span aria-label={countLabel} className="tabular ml-auto rounded-full bg-cable-yellow px-1.5 text-[11px] leading-[18px] font-semibold text-panel">
                    {count}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
        <ThemeToggle className="mt-auto mb-2" />
        <UserBlock />
        <Link
          href="/app/settings"
          className=" flex items-center gap-2 rounded-md px-2 py-2 text-[12.5px] text-muted transition-colors hover:bg-hover-strong hover:text-fg"
        >
          <span className={cn("size-2 rounded-full", mode === "claude" ? "bg-cable-green shadow-[0_0_6px_var(--color-cable-green)]" : mode === "demo" ? "bg-cable-yellow shadow-[0_0_6px_var(--color-cable-yellow)]" : "bg-faint")} aria-hidden />
          {mode === "claude" ? "Claude connected" : mode === "demo" ? "Demo model" : "Connecting…"}
        </Link>
      </aside>

      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-20 flex justify-around border-t border-line bg-bg/90 pt-1.5 pb-[max(6px,env(safe-area-inset-bottom))] backdrop-blur md:hidden">
        {nav.map(({ href, label, icon: Icon, count }) => (
          <Link
            key={href}
            href={href}
            aria-current={isActive(href) ? "page" : undefined}
            className={cn("relative flex flex-col items-center gap-0.5 rounded-md px-3 py-1 text-[10.5px] text-muted", isActive(href) && "text-fg")}
          >
            <Icon className="size-5" />
            {label}
            {!!count && <span className="absolute top-0.5 right-2 size-2 rounded-full bg-warn" />}
          </Link>
        ))}
      </nav>
    </>
  );
}
