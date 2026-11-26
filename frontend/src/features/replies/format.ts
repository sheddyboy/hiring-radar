import { STAGE_LABELS, type Stage } from "@/features/opportunities/api";
import type { Reply, ReplyClass } from "@/features/replies/api";

export const CLASS_LABELS: Record<ReplyClass, string> = {
  interested: "Interested",
  meeting: "Meeting",
  referral: "Referral",
  not_now: "Not now",
  out_of_office: "Out of office",
  not_interested: "Not interested",
  unsubscribe: "Unsubscribe",
};

// The order classes are offered in when a consultant changes one.
export const CLASSES = Object.keys(CLASS_LABELS) as ReplyClass[];

const GOOD = "border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200";
const BLUE = "border-sky-300 bg-sky-50 text-sky-900 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-200";
const GREY = "border-zinc-300 bg-zinc-50 text-zinc-800 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200";
const BAD = "border-red-300 bg-red-50 text-red-900 dark:border-red-800 dark:bg-red-950/40 dark:text-red-200";

export const CLASS_CLASSES: Record<ReplyClass, string> = {
  interested: GOOD,
  meeting: GOOD,
  referral: BLUE,
  not_now: GREY,
  out_of_office: GREY,
  not_interested: BAD,
  unsubscribe: BAD,
};

function day(value: string): string {
  const [y, m, d] = value.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

// What the class did, in one line: "Moved to Meeting · follow-ups stopped".
export function effectsLine(r: Reply): string | null {
  if (!r.reply_class) return null;
  const parts: string[] = [];
  if (r.stage_after && r.stage_before && r.stage_after !== r.stage_before) {
    parts.push(`Moved to ${STAGE_LABELS[r.stage_after as Stage] ?? r.stage_after}`);
  }
  if (r.stopped_tasks > 0) {
    parts.push(`${r.stopped_tasks === 1 ? "follow-up" : "follow-ups"} stopped`);
  }
  if (r.reply_class === "unsubscribe") parts.push("no more emails to this contact");
  if (r.paused_until) parts.push(`follow-ups wait until ${day(r.paused_until)}`);
  if (parts.length === 0) return null;
  const line = parts.join(" · ");
  return line[0].toUpperCase() + line.slice(1);
}

// How long a just-pasted reply counts as being read, even before the page
// sees its run (a fast run can start and finish between two polls).
export const READING_SECONDS = 90;

export function isFresh(
  r: Pick<Reply, "reply_class" | "created_at">,
  now: Date = new Date(),
): boolean {
  if (r.reply_class) return false;
  return now.getTime() - new Date(r.created_at).getTime() < READING_SECONDS * 1000;
}

// True when a person should look again before relying on the class.
export function needsCheck(r: Pick<Reply, "reply_class" | "confidence" | "source">): boolean {
  if (!r.reply_class) return true;
  return r.source === "llm" && r.confidence === "low";
}

function addWorkingDays(from: Date, n: number): Date {
  const d = new Date(from);
  while (n > 0) {
    d.setDate(d.getDate() + 1);
    if (d.getDay() !== 0 && d.getDay() !== 6) n -= 1;
  }
  return d;
}

function iso(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

// A call task the class suggests, editable before it is added; null when
// the class suggests none.
export function suggestedCall(
  r: Pick<Reply, "reply_class" | "referral_role">,
  today: Date = new Date(),
): { due_on: string; note: string } | null {
  switch (r.reply_class) {
    case "meeting":
      return { due_on: iso(addWorkingDays(today, 1)), note: "Agree the call time they offered" };
    case "referral":
      return {
        due_on: iso(addWorkingDays(today, 5)),
        note: `Reach the ${r.referral_role ?? "person they pointed to"}`,
      };
    case "not_now": {
      const later = new Date(today);
      later.setMonth(later.getMonth() + 3);
      return { due_on: iso(later), note: "Check in again, as they asked" };
    }
    default:
      return null;
  }
}
