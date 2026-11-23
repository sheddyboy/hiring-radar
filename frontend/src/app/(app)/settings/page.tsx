"use client";

import { useOrgSchedule } from "@/features/settings/api";
import { ScheduleForm } from "@/features/settings/schedule-form";
import { SchedulesOffBanner } from "@/features/settings/schedules-off";
import { useExaBudget } from "@/features/spend/api";
import { BudgetForm } from "@/features/spend/budget-form";
import { useMe } from "@/lib/auth";

export default function SettingsPage() {
  const me = useMe(true);
  const schedule = useOrgSchedule();
  const budget = useExaBudget();

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">Default schedule</h1>
        <p className="text-sm text-muted-foreground">
          When discovery and vacancy refresh run for projects in{" "}
          {me.data?.org_name ?? "your organisation"} that use the org default. A project can set
          its own frequency and time instead. Times are UK time.
        </p>
      </div>
      <SchedulesOffBanner />
      {schedule.isPending && <p className="text-muted-foreground">Loading settings…</p>}
      {schedule.error && <p className="text-destructive">{schedule.error.message}</p>}
      {schedule.data && (
        <ScheduleForm
          // Remounted when saved settings arrive, so the form shows them.
          key={schedule.data.updated_at ?? "defaults"}
          initial={schedule.data}
          canEdit={me.data?.role === "admin"}
        />
      )}
      <div className="flex flex-col gap-1 border-t pt-6">
        <h2 className="text-xl font-semibold">Exa monthly budget</h2>
        <p className="text-sm text-muted-foreground">
          The most {me.data?.org_name ?? "your organisation"} spends on Exa in a calendar month.
          Runs that would pass it stop before calling Exa, and a running search is stopped when it
          reaches what is left. Spend so far is on the Activity page.
        </p>
      </div>
      {budget.isPending && <p className="text-muted-foreground">Loading budget…</p>}
      {budget.error && <p className="text-destructive">{budget.error.message}</p>}
      {budget.data && (
        <BudgetForm
          key={budget.data.is_default ? "default" : budget.data.monthly_budget_dollars}
          initial={budget.data}
          canEdit={me.data?.role === "admin"}
        />
      )}
    </div>
  );
}
