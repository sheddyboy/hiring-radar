"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { DEMO_SIGN_IN, DemoSignIn } from "@/features/demo/demo-sign-in";
import { useSession } from "@/lib/auth";
import { getSupabase } from "@/lib/supabase";

import { PasswordForm } from "./password-form";

const DEV_PASSWORD_LOGIN = process.env.NEXT_PUBLIC_DEV_PASSWORD_LOGIN === "true";

export default function LoginPage() {
  const router = useRouter();
  const session = useSession();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (session) router.replace("/projects");
  }, [session, router]);

  async function signIn() {
    setBusy(true);
    setError(null);
    const { error } = await getSupabase().auth.signInWithOAuth({
      provider: "azure",
      options: { scopes: "email", redirectTo: `${window.location.origin}/auth/callback` },
    });
    if (error) {
      setError(error.message);
      setBusy(false);
    }
  }

  return (
    <main className="flex flex-1 items-center justify-center p-8">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle>Hiring Radar</CardTitle>
          <CardDescription>
            {DEMO_SIGN_IN
              ? "Find the companies to talk to, and see when they start hiring senior people."
              : "Sign in with your work account."}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {DEMO_SIGN_IN ? (
            <DemoSignIn />
          ) : (
            <Button onClick={signIn} disabled={busy}>
              {busy ? "Redirecting…" : "Sign in with Microsoft"}
            </Button>
          )}
          {error && <p className="text-sm text-destructive">{error}</p>}
          {DEV_PASSWORD_LOGIN && <PasswordForm />}
        </CardContent>
      </Card>
    </main>
  );
}
