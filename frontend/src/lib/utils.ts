import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function timeAgo(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "—";
  const then = new Date(iso);
  const s = Math.max(0, Math.round((now.getTime() - then.getTime()) / 1000));
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h}h ago`;
  const d = Math.round(h / 24);
  if (d < 30) return `${d}d ago`;
  return then.toLocaleDateString("en", { month: "short", day: "numeric", year: "numeric" });
}

export function duration(start: string | null, end: string | null): string {
  if (!start || !end) return "—";
  const s = Math.round((new Date(end).getTime() - new Date(start).getTime()) / 1000);
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`;
}

/** Client-side mirror of the backend validator, for instant feedback only. The server re-validates. */
export function isGithubRepoUrl(value: string): boolean {
  try {
    const u = new URL(value.trim());
    if (u.protocol !== "https:" || !["github.com", "www.github.com"].includes(u.hostname)) return false;
    if (u.port || u.username || u.password || u.search || u.hash) return false;
    const parts = u.pathname.split("/").filter(Boolean);
    return (
      parts.length === 2 &&
      /^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$/.test(parts[0]) &&
      /^[A-Za-z0-9._-]{1,100}$/.test(parts[1]) &&
      !["." , ".."].includes(parts[1])
    );
  } catch {
    return false;
  }
}
