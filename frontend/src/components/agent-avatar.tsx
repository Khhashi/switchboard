import { cn } from "@/lib/utils";

// Muted, accessible tints. Chosen deterministically from the agent id so an agent keeps its colour.
const TINTS = ["#6e72f0", "#2f9e5a", "#e0762b", "#9a5cf0", "#2f86e0", "#e04a7f"];

export function tintFor(id: string): string {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) >>> 0;
  return TINTS[h % TINTS.length];
}

function tintStyle(color: string): React.CSSProperties {
  return { color, background: `color-mix(in srgb, ${color} 14%, transparent)` };
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (parts[1]?.[0] ?? "")).toUpperCase();
}

export function AgentAvatar({ id, name, size = "md" }: { id: string; name: string; size?: "sm" | "md" | "lg" }) {
  return (
    <span
      aria-hidden
      className={cn(
        "grid shrink-0 place-items-center rounded-md font-semibold ring-1 ring-line ring-inset",
        size === "sm" && "size-6 text-[10.5px]",
        size === "md" && "size-8 text-[12px]",
        size === "lg" && "size-10 text-[14px]",
      )}
      style={tintStyle(tintFor(id))}
    >
      {initials(name)}
    </span>
  );
}
