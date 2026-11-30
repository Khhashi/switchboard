"use client";

import { Loader2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { AuthShell, Field, FormError } from "@/components/auth/auth-shell";
import { ROLE_HELP, ROLE_LABEL } from "@/components/session";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import type { Role } from "@/lib/types";

function InviteInner() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const [info, setInfo] = useState<{ email: string; role: Role; org_name: string } | null>(null);
  const [error, setError] = useState<string | null>(token ? null : "This invite link is incomplete.");
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");

  useEffect(() => {
    if (!token) return;
    api
      .inviteInfo(token)
      .then(setInfo)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Backend unreachable"));
  }, [token]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.acceptInvite(token, name, password);
      router.replace("/app");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
      setBusy(false);
    }
  }

  if (!info) {
    return <AuthShell title="Join your team">{error ? <FormError message={error} /> : <p className="text-[13px] text-muted">Checking invite…</p>}</AuthShell>;
  }
  return (
    <AuthShell title={`Join ${info.org_name}`} sub={`You're invited as ${ROLE_LABEL[info.role].toLowerCase()}: ${ROLE_HELP[info.role].toLowerCase()}.`}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="E-mail">
          <Input value={info.email} disabled readOnly />
        </Field>
        <Field label="Your name">
          <Input required autoFocus autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Choose a password" hint="At least 12 characters.">
          <Input required type="password" autoComplete="new-password" minLength={12} value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <FormError message={error} />
        <Button type="submit" variant="primary" size="lg" className="w-full" disabled={busy}>
          {busy && <Loader2 className="animate-spin" />}
          Join {info.org_name}
        </Button>
      </form>
    </AuthShell>
  );
}

export default function InvitePage() {
  return (
    <Suspense>
      <InviteInner />
    </Suspense>
  );
}
