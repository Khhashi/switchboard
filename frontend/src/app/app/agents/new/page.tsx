"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { AgentForm } from "@/components/agent-form";
import { useSession } from "@/components/session";
import { EmptyState, ErrorNote, PageHeader } from "@/components/shell";
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError } from "@/lib/api";
import { useAsync } from "@/lib/hooks";

export default function NewAgentPage() {
  const router = useRouter();
  const isAdmin = useSession().can("admin");
  const integrations = useAsync(() => api.integrations(), []);
  const health = useAsync(() => api.health(), []);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isAdmin) return <EmptyState title="Only admins can create agents" description="Ask an admin in your organisation to set this agent up." />;
  if (integrations.error) return <ErrorNote message={`Backend: ${integrations.error}`} />;
  if (!integrations.data || !health.data) return <Skeleton className="h-96" />;

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Agents", href: "/app" }, { label: "New agent" }]}
        title="New agent"
        description="Give the agent a job, pick its tools, and decide which actions need your approval."
      />
      <div className="max-w-4xl">
        <AgentForm
          initial={{ name: "", description: "", instructions: "", model: health.data.default_model, tools: [], auto_approve: [], max_steps: 8 }}
          integrations={integrations.data}
          models={health.data.models}
          saving={saving}
          error={error}
          submitLabel="Create agent"
          onCancel={() => router.push("/app")}
          onSave={async (a) => {
            setSaving(true);
            setError(null);
            try {
              const created = await api.createAgent(a);
              router.push(`/app/agents/${created.id}`);
            } catch (e) {
              setError(e instanceof ApiError ? e.message : "Could not save");
              setSaving(false);
            }
          }}
        />
      </div>
    </>
  );
}
