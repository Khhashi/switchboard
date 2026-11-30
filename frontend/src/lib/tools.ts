import type { Integration } from "./types";

export type ToolMeta = { writes: boolean; integration: string; integrationName: string; connected: boolean };

/** Index of every tool name → metadata, derived from the integrations catalog (single source of truth). */
export function toolIndex(integrations: Integration[] | undefined): Map<string, ToolMeta> {
  const m = new Map<string, ToolMeta>();
  for (const i of integrations ?? []) {
    for (const t of i.tools) m.set(t.name, { writes: t.writes, integration: i.id, integrationName: i.name, connected: i.connected });
  }
  return m;
}
