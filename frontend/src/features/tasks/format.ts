import type { Task } from "@/features/tasks/api";

// What a task is, for lists and cards.
export function taskLabel(t: Pick<Task, "kind" | "step">): string {
  if (t.kind === "call") return "Call";
  return `Follow-up ${t.step ?? ""}`.trim();
}

function dayOf(value: string): number {
  // due_on is a plain date ("2026-11-24"): compare as local calendar days.
  const [y, m, d] = value.split("-").map(Number);
  return new Date(y, m - 1, d).getTime();
}

function today(now: Date): number {
  return new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
}

export function isDue(t: Pick<Task, "due_on">, now: Date = new Date()): boolean {
  return dayOf(t.due_on) <= today(now);
}

// "Due today", "Overdue by 2 days", "Due in 3 days" or "Due 30 Nov".
export function dueLabel(t: Pick<Task, "due_on">, now: Date = new Date()): string {
  const days = Math.round((dayOf(t.due_on) - today(now)) / 86_400_000);
  if (days === 0) return "Due today";
  if (days < 0) return `Overdue by ${-days} ${days === -1 ? "day" : "days"}`;
  if (days <= 7) return `Due in ${days} ${days === 1 ? "day" : "days"}`;
  const date = new Date(dayOf(t.due_on));
  return `Due ${date.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}`;
}

// The status line for a task that is no longer open.
export function closedLabel(t: Pick<Task, "status" | "stop_detail">): string | null {
  switch (t.status) {
    case "done":
      return "Done";
    case "skipped":
      return "Skipped";
    case "stopped":
      return `Stopped: ${t.stop_detail ?? "a stop rule applied"}`;
    default:
      return null;
  }
}

// Why Draft follow-up is off for an open email task, or null when it can run.
export function draftFollowUpBlocker(
  t: Pick<Task, "kind" | "step" | "status" | "due_on">,
  all: Pick<Task, "step" | "status">[],
  now: Date = new Date(),
): string | null {
  if (t.kind !== "email" || t.status !== "open") return "Not an open follow-up";
  if (!isDue(t, now)) return dueLabel(t, now);
  if (t.step && t.step > 1 && all.some((o) => o.step === t.step! - 1 && o.status === "open")) {
    return "Send or skip the earlier follow-up first";
  }
  return null;
}
