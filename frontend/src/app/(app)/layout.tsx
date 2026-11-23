import { AppShell } from "@/components/app-shell";

// Signed-in pages wait for the browser to load the session and GET /me, so
// navigations into them are allowed to block instead of showing instant UI.
export const instant = false;

export default function AppLayout({ children }: LayoutProps<"/">) {
  return <AppShell>{children}</AppShell>;
}
