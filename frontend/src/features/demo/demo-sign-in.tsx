"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { getSupabase } from "@/lib/supabase";

// Hosted demo only: a shared account whose password is public by design
// (fictional data, reset nightly). Set both env values to show the button.
const DEMO_EMAIL = process.env.NEXT_PUBLIC_DEMO_EMAIL;
const DEMO_PASSWORD = process.env.NEXT_PUBLIC_DEMO_PASSWORD;

export const DEMO_SIGN_IN = Boolean(DEMO_EMAIL && DEMO_PASSWORD);

export function DemoSignIn() {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function signIn() {
    setBusy(true);
    setError(null);
    const { error } = await getSupabase().auth.signInWithPassword({
      email: DEMO_EMAIL ?? "",
      password: DEMO_PASSWORD ?? "",
    });
    // On success the login page sees the session and moves on to /projects.
    if (error) {
      setError(error.message);
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <Button onClick={signIn} disabled={busy}>
        {busy ? "Opening the demo…" : "Try the demo"}
      </Button>
      <p className="text-xs text-muted-foreground">
        Fictional companies and recorded results. Changes reset every night.
      </p>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </div>
  );
}
