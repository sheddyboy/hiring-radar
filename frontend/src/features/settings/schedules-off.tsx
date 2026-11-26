"use client";

import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { useOrgSchedule } from "@/features/settings/api";
import { useMe } from "@/lib/auth";

// SCHEDULES_ENABLED=false on the API: the worker queues no scheduled runs.
function useSchedulesOff(): boolean {
  return useOrgSchedule().data?.schedules_enabled === false;
}

export function SchedulesOffBadge() {
  const off = useSchedulesOff();
  const me = useMe(true);
  // In the replay demo the banner already says nothing runs live.
  if (!off || me.data?.demo_mode) return null;
  return (
    <Link href="/activity" title="Scheduled runs are off in this environment">
      <Badge variant="outline" className="border-amber-500 text-amber-700 dark:text-amber-400">
        Schedules off
      </Badge>
    </Link>
  );
}

export function SchedulesOffBanner() {
  if (!useSchedulesOff()) return null;
  return (
    <div
      role="status"
      className="rounded-md border border-amber-500/60 bg-amber-50 p-3 text-sm text-amber-900 dark:bg-amber-950/40 dark:text-amber-200"
    >
      <p className="font-medium">Schedules are off in this environment</p>
      <p>
        Nothing runs on its own (SCHEDULES_ENABLED=false). Runs start only when someone starts one
        or clicks Run schedule check now.
      </p>
    </div>
  );
}
