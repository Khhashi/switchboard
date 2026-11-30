/** Each integration is a "cable" with its own colour, used consistently across the product. */
export const CABLE: Record<string, { color: string; label: string }> = {
  builtin: { color: "var(--color-cable-grey)", label: "Built-in" },
  weather: { color: "var(--color-cable-teal)", label: "Weather" },
  github: { color: "var(--color-cable-red)", label: "GitHub" },
  slack: { color: "var(--color-cable-yellow)", label: "Slack" },
  http_api: { color: "var(--color-cable-blue)", label: "Custom API" },
};

export function cableColor(integrationId: string): string {
  return CABLE[integrationId]?.color ?? "var(--color-cable-grey)";
}
