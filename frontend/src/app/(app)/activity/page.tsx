"use client";

import type { ReactNode } from "react";

import { useActivity } from "@/features/activity/api";
import { CancelAllQueued } from "@/features/activity/cancel-all-queued";
import { RunsTable } from "@/features/activity/runs-table";
import { CompanyScheduleTable, ScheduleTable } from "@/features/activity/schedule-table";
import { WorkerStatus } from "@/features/activity/worker-status";
import { SchedulesOffBanner } from "@/features/settings/schedules-off";
import { SpendCard } from "@/features/spend/spend-card";
import { useMe } from "@/lib/auth";

type SectionProps = { title: string; hint: string; action?: ReactNode; children: ReactNode };

function Section({ title, hint, action, children }: SectionProps) {
  return (
    <section className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold">{title}</h2>
          <p className="text-sm text-muted-foreground">{hint}</p>
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export default function ActivityPage() {
  const activity = useActivity();
  const me = useMe(true);
  const queued = activity.data?.active.filter((run) => run.status === "queued").length ?? 0;

  return (
    <div className="flex flex-col gap-8">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">Activity</h1>
        <p className="text-sm text-muted-foreground">
          Background runs across every project: what is queued or running, what failed lately and
          when each project&apos;s discovery and vacancy refresh are next due.
        </p>
      </div>
      <SchedulesOffBanner />
      {activity.isPending && <p className="text-muted-foreground">Loading activity…</p>}
      {activity.error && <p className="text-destructive">{activity.error.message}</p>}
      {activity.data && (
        <>
          <WorkerStatus
            worker={activity.data.worker}
            lastSystemRunAt={activity.data.last_system_run_at}
            checkSeconds={activity.data.schedule_check_seconds}
            schedulesEnabled={activity.data.schedules_enabled}
          />
          <Section
            title="Exa spend"
            hint="Searches, company details and news on Exa this month, against the organisation's cap. An admin sets the cap in Settings."
          >
            <SpendCard />
          </Section>
          <Section title="Queue" hint="Running runs, then queued ones oldest first. The worker takes them one at a time. Cancel stops a queued run; the schedule treats it as done until the next slot."
            action={me.data?.role === "admin" && <CancelAllQueued count={queued} />}
          >
            {activity.data.active.length === 0 ? (
              <p className="text-sm text-muted-foreground">Nothing queued or running.</p>
            ) : (
              <RunsTable runs={activity.data.active} />
            )}
          </Section>
          <Section title="Recent failures" hint="Failed runs in the last 7 days. The schedule retries a failed project once per interval.">
            {activity.data.recent_failures.length === 0 ? (
              <p className="text-sm text-muted-foreground">No failures in the last 7 days.</p>
            ) : (
              <RunsTable runs={activity.data.recent_failures} failures />
            )}
          </Section>
          <Section title="Schedule" hint="Active projects. Due times count from each project's last run of that kind, by anyone.">
            {activity.data.schedule.length === 0 ? (
              <p className="text-sm text-muted-foreground">No active projects.</p>
            ) : (
              <ScheduleTable
                schedule={activity.data.schedule}
                paused={!activity.data.schedules_enabled}
              />
            )}
          </Section>
          {activity.data.company_schedule.length > 0 && (
            <Section
              title="Companies on their own schedule"
              hint="Refreshed more often than their projects. Each run refreshes just these companies and scores their new roles in every project monitoring them."
            >
              <CompanyScheduleTable
                schedule={activity.data.company_schedule}
                paused={!activity.data.schedules_enabled}
              />
            </Section>
          )}
        </>
      )}
    </div>
  );
}
