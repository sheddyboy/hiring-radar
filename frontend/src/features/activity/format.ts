import { formatTime } from "@/features/runs/format";
import type { CheckPreview, ScheduleCheck, ScheduleItem } from "@/features/activity/api";

export function timeAgo(value: string, now: Date = new Date()): string {
  const seconds = Math.max(0, Math.round((now.getTime() - new Date(value).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

// Enough of a project's or company's schedule to describe it.
type Due = Pick<ScheduleItem, "state" | "next_due_at">;

// What the schedule check will do with this project's discovery or refresh.
export function scheduleLabel(item: Due): string {
  switch (item.state) {
    case "manual":
      return "Manual only";
    case "no_companies":
      return "Waits for a monitored company";
    case "due":
      return "Due on the next schedule check";
    case "scheduled":
      return item.next_due_at ? `Next ${formatTime(item.next_due_at)}` : "Scheduled";
    case "follows_projects":
      return "Follows its projects";
  }
}

// What a due or scheduled item would do if schedules were on.
export function pausedLabel(item: Due): string {
  if (item.state === "due") return "would be due now; Run schedule check now queues it";
  return item.next_due_at ? `would run ${formatTime(item.next_due_at)}` : "would run on schedule";
}

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

// Toast text after "Run schedule check now".
export function checkSummary(check: ScheduleCheck): string {
  const parts = [
    check.refresh.queued && plural(check.refresh.queued, "refresh", "refreshes"),
    check.discovery.queued && plural(check.discovery.queued, "discovery", "discoveries"),
    check.signals.queued && plural(check.signals.queued, "news check", "news checks"),
    check.company_refresh.queued &&
      plural(check.company_refresh.queued, "company refresh", "company refreshes"),
  ].filter(Boolean);
  const active =
    check.refresh.skipped +
    check.discovery.skipped +
    check.signals.skipped +
    check.company_refresh.skipped;
  const already = active ? ` (${plural(active, "due run is", "due runs are")} already queued or running)` : "";
  if (parts.length === 0) return active ? `Nothing new to queue${already}` : "Nothing was due";
  const listed =
    parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts.at(-1)}` : parts[0];
  return `Queued ${listed}${already}`;
}

const KIND_LABELS = {
  discovery: ["discovery", "discoveries"],
  refresh: ["vacancy refresh", "vacancy refreshes"],
  signals: ["news check", "news checks"],
  company_refresh: ["company refresh", "company refreshes"],
} as const;

export type PreviewLine = { label: string; projects: string[]; dollars: number };

// One line per kind of run the check would queue: how many, for which
// projects, and the Exa estimate. Runs already queued or running are left out.
export function previewLines(preview: CheckPreview): PreviewLine[] {
  const lines: PreviewLine[] = [];
  for (const kind of Object.keys(KIND_LABELS) as (keyof typeof KIND_LABELS)[]) {
    const items = preview.items.filter((i) => i.kind === kind && !i.already_active);
    if (items.length === 0) continue;
    const [one, many] = KIND_LABELS[kind];
    lines.push({
      label: plural(items.length, one, many),
      projects: items.map((i) => i.project_name),
      dollars: items.reduce((sum, i) => sum + i.exa_estimate, 0),
    });
  }
  return lines;
}

export function dollars(value: number): string {
  return `$${value.toFixed(2)}`;
}

// How often the worker checks schedules by itself.
export function checkEvery(seconds: number, enabled = true): string {
  if (!enabled) return "The worker queues no scheduled runs here; only this button does.";
  if (seconds <= 0) return "Automatic schedule checks are off; only this button queues scheduled runs.";
  const minutes = Math.round(seconds / 60);
  const every = minutes >= 1 ? plural(minutes, "minute", "minutes") : plural(seconds, "second", "seconds");
  return `A running worker checks schedules every ${every}.`;
}
