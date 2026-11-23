import { createClient, type SupabaseClient } from "@supabase/supabase-js";

// Supabase is used only for sign-in. All data goes through FastAPI.
let client: SupabaseClient | undefined;

export function getSupabase(): SupabaseClient {
  client ??= createClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    // PKCE keeps tokens out of the redirect URL; the client exchanges the code
    // on /auth/callback by itself.
    { auth: { flowType: "pkce", detectSessionInUrl: true, persistSession: true } },
  );
  return client;
}

export async function getAccessToken(): Promise<string | null> {
  // getSession refreshes an expired token before returning it.
  const { data } = await getSupabase().auth.getSession();
  return data.session?.access_token ?? null;
}
