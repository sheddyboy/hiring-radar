import type { OrgSchedule } from "@/features/settings/api";

export const DEFAULT = "default";

export const DISCOVERY_LABELS: Record<string, string> = {
  daily: "Daily",
  weekly: "Weekly",
  manual: "Manual only",
};

// Discovery costs LLM calls, so only refresh runs more often than daily.
export const REFRESH_LABELS: Record<string, string> = {
  every_4_hours: "Every 4 hours",
  every_12_hours: "Every 12 hours",
  ...DISCOVERY_LABELS,
};

export const WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

// "Daily at 07:00", "Weekly on Monday at 07:00", "Every 4 hours from 07:00".
export function describeSchedule(frequency: string, runTime: string, weeklyDay: number): string {
  switch (frequency) {
    case "manual":
      return "Manual only";
    case "daily":
      return `Daily at ${runTime}`;
    case "weekly":
      return `Weekly on ${WEEKDAYS[weeklyDay]} at ${runTime}`;
    default:
      return `${REFRESH_LABELS[frequency] ?? frequency} from ${runTime}`;
  }
}

type ProjectSchedule = { search_frequency: string; refresh_frequency: string; run_time: string };

// A project's effective schedule: its own values, else the org's.
export function effectiveSchedule(project: ProjectSchedule, org: OrgSchedule) {
  const runTime = project.run_time === DEFAULT ? org.run_time : project.run_time;
  const pick = (own: string, orgValue: string) => (own === DEFAULT ? orgValue : own);
  return {
    discovery: describeSchedule(
      pick(project.search_frequency, org.discovery_frequency),
      runTime,
      org.weekly_day,
    ),
    refresh: describeSchedule(
      pick(project.refresh_frequency, org.refresh_frequency),
      runTime,
      org.weekly_day,
    ),
  };
}

// One line for project cards and headers.
export function scheduleText(project: ProjectSchedule, org: OrgSchedule | undefined): string {
  if (!org) return "Schedule loading…";
  const { discovery, refresh } = effectiveSchedule(project, org);
  return `Discovery: ${discovery.toLowerCase()} · Vacancy refresh: ${refresh.toLowerCase()}`;
}
