"use client";

import type { Session } from "@supabase/supabase-js";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { apiFetch, isApiError, type Schemas } from "@/lib/api";
import { getQueryClient } from "@/lib/query";
import { getSupabase } from "@/lib/supabase";

export type Me = Schemas["MeOut"];

// undefined while Supabase restores the session, null when signed out.
export function useSession(): Session | null | undefined {
  const [session, setSession] = useState<Session | null | undefined>(undefined);
  useEffect(() => {
    const auth = getSupabase().auth;
    auth.getSession().then(({ data }) => setSession(data.session));
    const { data } = auth.onAuthStateChange((_event, next) => setSession(next));
    return () => data.subscription.unsubscribe();
  }, []);
  return session;
}

export function useMe(enabled: boolean) {
  return useQuery({
    queryKey: ["me"],
    queryFn: () => apiFetch<Me>("/me"),
    enabled,
    staleTime: Infinity,
  });
}

export async function signOut(): Promise<void> {
  await getSupabase().auth.signOut();
  getQueryClient().clear();
}

function Centered({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-4 p-8 text-center">
      {children}
    </div>
  );
}

export function AuthGate({ children }: { children: (me: Me) => ReactNode }) {
  const router = useRouter();
  const session = useSession();
  const me = useMe(Boolean(session));
  const status = isApiError(me.error) ? me.error.status : null;

  useEffect(() => {
    if (session === null) router.replace("/login");
  }, [session, router]);

  useEffect(() => {
    // A token the API rejects is no use: sign out and start again.
    if (status === 401) signOut().then(() => router.replace("/login"));
  }, [status, router]);

  if (status === 403) {
    return (
      <Centered>
        <h1 className="text-lg font-semibold">No access yet</h1>
        <p className="max-w-md text-muted-foreground">
          You are signed in, but your account has not been added to an organisation.
          Ask an admin to add you, then sign in again.
        </p>
        <Button variant="outline" onClick={() => signOut().then(() => router.replace("/login"))}>
          Sign out
        </Button>
      </Centered>
    );
  }
  if (me.error && status !== 401) {
    return (
      <Centered>
        <p className="text-muted-foreground">Could not reach the API: {me.error.message}</p>
        <Button variant="outline" onClick={() => me.refetch()}>
          Try again
        </Button>
      </Centered>
    );
  }
  if (!me.data) {
    return (
      <Centered>
        <p className="text-muted-foreground">Loading…</p>
      </Centered>
    );
  }
  return <>{children(me.data)}</>;
}
