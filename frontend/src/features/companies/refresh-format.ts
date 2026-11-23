import { timeAgo } from "@/features/activity/format";
import { formatTime } from "@/features/runs/format";

type RefreshSchedule = {
  refresh_state: string;
  next_refresh_at: string | null;
  last_refreshed_at?: string | null;
};

// When a company is next refreshed on its own schedule, in words.
export function refreshStatus(company: RefreshSchedule): string {
  switch (company.refresh_state) {
    case "follows_projects":
      return "Refreshed with its projects, on their schedules.";
    case "not_monitored":
      return "Not refreshed on its own: no active project monitors it yet.";
    case "due":
      return "Due on the next schedule check.";
    default:
      return company.next_refresh_at
        ? `Next refresh ${formatTime(company.next_refresh_at)}.`
        : "Scheduled.";
  }
}

// "Last checked 2h ago", or that it never has been.
export function lastChecked(value: string | null | undefined, now: Date = new Date()): string {
  return value ? `Last checked ${timeAgo(value, now)}` : "Not checked yet";
}
