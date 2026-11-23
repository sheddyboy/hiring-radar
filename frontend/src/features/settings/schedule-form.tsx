"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useSaveOrgSchedule, type OrgSchedule } from "@/features/settings/api";
import { ChoiceSelect } from "@/features/settings/choice-select";
import { DISCOVERY_LABELS, REFRESH_LABELS, WEEKDAYS } from "@/features/settings/format";

const WEEKDAY_OPTIONS = Object.fromEntries(WEEKDAYS.map((day, index) => [String(index), day]));

function Field({ id, label, hint, children }: {
  id: string;
  label: string;
  hint: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
      <p className="text-xs text-muted-foreground">{hint}</p>
    </div>
  );
}

// The org's default schedule. Read-only unless canEdit (admins).
export function ScheduleForm({ initial, canEdit }: { initial: OrgSchedule; canEdit: boolean }) {
  const save = useSaveOrgSchedule();
  const [discovery, setDiscovery] = useState(initial.discovery_frequency);
  const [refresh, setRefresh] = useState(initial.refresh_frequency);
  const [runTime, setRunTime] = useState(initial.run_time);
  const [weeklyDay, setWeeklyDay] = useState(String(initial.weekly_day));

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate(
      {
        discovery_frequency: discovery as OrgSchedule["discovery_frequency"],
        refresh_frequency: refresh as OrgSchedule["refresh_frequency"],
        run_time: runTime,
        weekly_day: Number(weeklyDay),
      },
      {
        onSuccess: () => toast.success("Default schedule saved"),
        onError: (error) => toast.error(error.message),
      },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          id="discovery_frequency"
          label="Discovery"
          hint="How often new companies are searched for. Weekly by default: each run spends Exa credits (about 20 companies, under $1). Never more than daily."
        >
          <ChoiceSelect
            id="discovery_frequency"
            value={discovery}
            options={DISCOVERY_LABELS}
            onChange={(value) => setDiscovery(value as OrgSchedule["discovery_frequency"])}
            disabled={!canEdit}
          />
        </Field>
        <Field
          id="refresh_frequency"
          label="Vacancy refresh"
          hint="How often monitored companies are checked for open roles."
        >
          <ChoiceSelect
            id="refresh_frequency"
            value={refresh}
            options={REFRESH_LABELS}
            onChange={(value) => setRefresh(value as OrgSchedule["refresh_frequency"])}
            disabled={!canEdit}
          />
        </Field>
        <Field
          id="run_time"
          label="Run time (UK)"
          hint="Daily and weekly runs start then; every 4 or 12 hours counts from it."
        >
          <Input
            id="run_time"
            type="time"
            value={runTime}
            onChange={(e) => setRunTime(e.target.value)}
            disabled={!canEdit}
            required
          />
        </Field>
        <Field id="weekly_day" label="Weekly day" hint="The day weekly schedules run.">
          <ChoiceSelect
            id="weekly_day"
            value={weeklyDay}
            options={WEEKDAY_OPTIONS}
            onChange={setWeeklyDay}
            disabled={!canEdit}
          />
        </Field>
      </div>
      {canEdit ? (
        <div>
          <Button type="submit" disabled={save.isPending}>
            {save.isPending ? "Saving…" : "Save default schedule"}
          </Button>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">Only an admin can change these.</p>
      )}
    </form>
  );
}
