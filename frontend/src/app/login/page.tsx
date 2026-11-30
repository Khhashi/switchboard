"use client";

import { Loader2, ShieldCheck } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { AuthShell, Field, FormError } from "@/components/auth/auth-shell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import { safeNext } from "@/lib/safe-next";
import type { AuthState } from "@/lib/types";

function LoginInner() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [state, setState] = useState<AuthState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState({ org_name: "", name: "", email: "", password: "", setup_token: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  useEffect(() => {
    api
      .authState()
      .then(setState)
      .catch((e) => setError(e instanceof ApiError ? e.message : "Backend unreachable"));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (state?.needs_setup) await api.setup(f);
      else await api.login(f.email, f.password);
      router.replace(next);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong");
      setBusy(false);
    }
  }

  if (!state) {
    return (
      <AuthShell title="Sign in">
        {error ? <FormError message={error} /> : <p className="text-[13px] text-muted">Loading…</p>}
      </AuthShell>
    );
  }

  const setup = state.needs_setup;
  return (
    <AuthShell
      title={setup ? "Set up your organisation" : "Sign in"}
      sub={setup ? "You'll be its admin. You can invite your team afterwards." : "Welcome back."}
      footer={
        <span className="inline-flex items-center gap-1.5">
          <ShieldCheck className="size-3.5 shrink-0 text-accent" /> Passwords are hashed. Sessions expire automatically.
        </span>
      }
    >
      <form onSubmit={submit} className="space-y-4" noValidate>
        {setup && (
          <>
            <Field label="Organisation">
              <Input required autoFocus value={f.org_name} onChange={set("org_name")} placeholder="Acme AS" />
            </Field>
            <Field label="Your name">
              <Input required autoComplete="name" value={f.name} onChange={set("name")} />
            </Field>
          </>
        )}
        <Field label="Work e-mail">
          <Input required autoFocus={!setup} type="email" autoComplete="email" value={f.email} onChange={set("email")} placeholder="you@company.com" />
        </Field>
        <Field label="Password" hint={setup ? `At least ${state.password_min_length} characters. A short sentence works well.` : undefined}>
          <Input
            required
            type="password"
            autoComplete={setup ? "new-password" : "current-password"}
            minLength={setup ? state.password_min_length : undefined}
            value={f.password}
            onChange={set("password")}
          />
        </Field>
        {setup && state.setup_token_required && (
          <Field label="Setup token" hint="Set as SETUP_TOKEN on the server. Stops anyone else from claiming a new installation.">
            <Input required type="password" autoComplete="off" value={f.setup_token} onChange={set("setup_token")} />
          </Field>
        )}
        <FormError message={error} />
        <Button type="submit" variant="primary" size="lg" className="w-full" disabled={busy}>
          {busy && <Loader2 className="animate-spin" />}
          {setup ? "Create organisation" : "Sign in"}
        </Button>
      </form>
    </AuthShell>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginInner />
    </Suspense>
  );
}
