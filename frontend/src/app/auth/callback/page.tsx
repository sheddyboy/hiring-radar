"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { getSupabase } from "@/lib/supabase";

function Callback() {
  const router = useRouter();
  const params = useSearchParams();
  const urlError = params.get("error_description") ?? params.get("error");
  const [sessionError, setSessionError] = useState<string | null>(null);
  const error = urlError ?? sessionError;

  useEffect(() => {
    if (urlError) return;
    // The Supabase client exchanges the ?code itself; getSession waits for that.
    getSupabase()
      .auth.getSession()
      .then(({ data, error }) => {
        if (error || !data.session) {
          setSessionError(error?.message ?? "Sign-in did not complete");
        } else {
          router.replace("/projects");
        }
      });
  }, [urlError, router]);

  if (!error) return <p className="text-muted-foreground">Signing you in…</p>;
  return (
    <>
      <p className="text-destructive">Sign-in failed: {error}</p>
      <a className="underline" href="/login">
        Back to sign in
      </a>
    </>
  );
}

export default function AuthCallbackPage() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
      <Suspense>
        <Callback />
      </Suspense>
    </main>
  );
}
