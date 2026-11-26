"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { DemoBanner } from "@/features/demo/demo-banner";
import { SchedulesOffBadge } from "@/features/settings/schedules-off";
import { AuthGate, signOut } from "@/lib/auth";

// Header and sign-in gate for every signed-in page.
export function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  return (
    <AuthGate>
      {(me) => (
        <>
          <DemoBanner on={me.demo_mode} liveAi={me.demo_live_llm} />
          <header className="border-b">
            <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-6">
              <Link href="/projects" className="font-semibold whitespace-nowrap">
                Hiring Radar
              </Link>
              <nav className="flex gap-4 text-sm whitespace-nowrap">
                <Link href="/projects" className="text-muted-foreground hover:text-foreground">
                  Projects
                </Link>
                <Link href="/exclusions" className="text-muted-foreground hover:text-foreground">
                  Exclusions
                </Link>
                <Link href="/templates" className="text-muted-foreground hover:text-foreground">
                  Templates
                </Link>
                {me.people_features && (
                  <Link href="/candidates" className="text-muted-foreground hover:text-foreground">
                    Candidates
                  </Link>
                )}
                {me.people_features && (
                  <Link href="/outreach" className="text-muted-foreground hover:text-foreground">
                    Outreach
                  </Link>
                )}
                {me.people_features && (
                  <Link href="/tasks" className="text-muted-foreground hover:text-foreground">
                    Tasks
                  </Link>
                )}
                <Link href="/activity" className="text-muted-foreground hover:text-foreground">
                  Activity
                </Link>
                <Link href="/settings" className="text-muted-foreground hover:text-foreground">
                  Settings
                </Link>
              </nav>
              <div className="ml-auto flex items-center gap-3 text-sm">
                <SchedulesOffBadge />
                {/* The name only, so the header stays on one line with every link;
                    the workspace shows on hover. */}
                <span className="whitespace-nowrap text-muted-foreground" title={me.org_name}>
                  {me.full_name}
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => signOut().then(() => router.replace("/login"))}
                >
                  Sign out
                </Button>
              </div>
            </div>
          </header>
          <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-8">{children}</main>
        </>
      )}
    </AuthGate>
  );
}
