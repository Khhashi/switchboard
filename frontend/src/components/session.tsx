"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";

import { api, ApiError } from "@/lib/api";
import type { Me, Role } from "@/lib/types";

const RANK: Record<Role, number> = { member: 0, approver: 1, admin: 2 };

export const ROLE_LABEL: Record<Role, string> = { admin: "Admin", approver: "Approver", member: "Member" };
export const ROLE_HELP: Record<Role, string> = {
  member: "Runs agents and reads runs",
  approver: "Also approves or rejects actions",
  admin: "Also manages agents, integrations, members and settings",
};

export function can(me: Me | null | undefined, role: Role): boolean {
  return !!me && RANK[me.role] >= RANK[role];
}

interface SessionValue {
  me: Me | null;
  can: (role: Role) => boolean;
  refresh: () => Promise<void>;
  signOut: () => Promise<void>;
}

const SessionContext = createContext<SessionValue>({
  me: null,
  can: () => false,
  refresh: async () => {},
  signOut: async () => {},
});

export function useSession(): SessionValue {
  return useContext(SessionContext);
}

/** Loads the signed-in user; sends anyone without a valid session to /login. */
export function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const toLogin = useCallback(() => router.replace(`/login?next=${encodeURIComponent(path || "/app")}`), [router, path]);

  const refresh = useCallback(async () => {
    try {
      setMe(await api.me());
      setFailed(null);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) toLogin();
      else setFailed(e instanceof ApiError ? e.message : "Could not load your account");
    }
  }, [toLogin]);

  useEffect(() => {
    let live = true;
    api
      .me()
      .then((m) => live && setMe(m))
      .catch((e) => {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) toLogin();
        else setFailed(e instanceof ApiError ? e.message : "Could not load your account");
      });
    const onSignedOut = () => toLogin();
    window.addEventListener("switchboard:signed-out", onSignedOut);
    return () => {
      live = false;
      window.removeEventListener("switchboard:signed-out", onSignedOut);
    };
  }, [toLogin]);

  const signOut = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setMe(null);
      router.replace("/login");
    }
  }, [router]);

  if (!me) {
    return (
      <div role="status" className="grid min-h-screen place-items-center text-[13px] text-muted">
        {failed ? (
          <span>
            {failed}.{" "}
            <button className="underline" onClick={() => void refresh()}>
              Try again
            </button>
          </span>
        ) : (
          "Loading…"
        )}
      </div>
    );
  }
  return <SessionContext.Provider value={{ me, can: (r) => can(me, r), refresh, signOut }}>{children}</SessionContext.Provider>;
}
