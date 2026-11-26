import {
  CONFIDENCE_LABELS,
  STAGE_LABELS,
  type Opportunity,
  type OpportunityEvent,
  type Stage,
} from "@/features/opportunities/api";
import type { ReplyClass } from "@/features/replies/api";
import { CLASS_LABELS } from "@/features/replies/format";
import { SIGNAL_KIND_LABELS, type SignalKind } from "@/features/signals/api";

// Open with no role yet and none set by a consultant: the run has not answered.
export function awaitingRole(
  o: Pick<Opportunity, "stage" | "hiring_manager_role" | "hiring_manager_source">,
): boolean {
  return o.stage === "open" && !o.hiring_manager_role && !o.hiring_manager_source;
}

// The AI's other likely hiring managers. Once a consultant has set the role
// they are no longer "could also be", but Find contact still looks for them,
// so they stay listed and say so (25 Nov review).
export function alternativesLabel(
  o: Pick<Opportunity, "hiring_manager_alternatives" | "hiring_manager_source">,
): string {
  const list = o.hiring_manager_alternatives.join(", ");
  if (o.hiring_manager_source === "consultant") {
    return `The AI also suggested: ${list} (Find contact looks for these too)`;
  }
  return `Could also be: ${list}`;
}

// What the opportunity is about: the role, or the news for a signal lead.
export function pursuedLabel(
  o: Pick<Opportunity, "vacancy_title" | "signal_kind" | "signal_summary">,
): string {
  if (o.vacancy_title) return o.vacancy_title;
  const kind = o.signal_kind ? SIGNAL_KIND_LABELS[o.signal_kind as SignalKind] : "News";
  return `${kind}: ${o.signal_summary ?? "news lead"}`;
}

export function title(o: Pick<Opportunity, "vacancy_title" | "company_name">): string {
  return o.vacancy_title
    ? `${o.vacancy_title} at ${o.company_name}`
    : `${o.company_name}: news lead`;
}

// "2026-11-30" as "30 Nov".
function shortDate(value: string): string {
  const [y, m, d] = value.split("-").map(Number);
  if (!y || !m || !d) return value;
  return new Date(y, m - 1, d).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

function replyClass(value: unknown): string {
  return CLASS_LABELS[value as ReplyClass]?.toLowerCase() ?? "unclassified";
}

function stage(value: unknown): string {
  return STAGE_LABELS[value as Stage] ?? String(value);
}

// One readable line per timeline step.
export function describeEvent(event: Pick<OpportunityEvent, "kind" | "data">): string {
  const data = event.data as Record<string, unknown>;
  switch (event.kind) {
    case "created":
      return data.vacancy_title
        ? `Pursued the role ${String(data.vacancy_title)}`
        : `Pursued the news: ${String(data.signal_summary ?? "")}`.trim();
    case "hiring_manager_set": {
      const confidence = CONFIDENCE_LABELS[String(data.confidence)];
      return `Likely hiring manager: ${String(data.role)}${confidence ? ` (${confidence.toLowerCase()})` : ""}`;
    }
    case "hiring_manager_corrected":
      return data.before
        ? `Hiring manager corrected from ${String(data.before)} to ${String(data.after)}`
        : `Hiring manager set to ${String(data.after)}`;
    case "contact_found": {
      const found = Number(data.found ?? 1);
      return `Found ${found} ${found === 1 ? "person" : "people"}; best match: ${String(data.job_title)}`;
    }
    case "contact_not_found":
      return `Nobody found holding ${(data.roles as string[] | undefined)?.join(" or ") ?? "the role"}`;
    case "contact_chosen":
      return `Contact set to the ${String(data.job_title)}`;
    case "contact_unlinked":
      return "Contact unlinked";
    case "contact_removed":
      return `Contact removed (${String(data.job_title)})`;
    case "candidate_picked":
      return `Lead with: ${String(data.headline)}${data.score != null ? ` (${String(data.score)} fit)` : ""}`;
    case "candidate_chosen":
      return `Candidate chosen: ${String(data.headline)}`;
    case "draft_created": {
      const flags = Number(data.flags ?? 0);
      const what = data.step ? `Follow-up ${String(data.step)} drafted` : "Email drafted";
      return flags === 0 ? what : `${what}, ${flags} to check`;
    }
    case "draft_edited": {
      const flags = Number(data.flags ?? 0);
      return flags === 0 ? "Draft edited" : `Draft edited, ${flags} to check`;
    }
    case "draft_submitted":
      return "Submitted for approval";
    case "draft_approved":
      return "Approved";
    case "draft_rejected":
      return "Sent back for changes";
    case "email_sent":
      return `${data.follow_up ? "Follow-up" : "Email"} sent to the ${String(data.job_title ?? "contact")}`;
    case "follow_ups_scheduled": {
      const due = (data.due as string[] | undefined) ?? [];
      return `Follow-ups scheduled${due.length ? ` for ${due.map(shortDate).join(" and ")}` : ""}`;
    }
    case "follow_ups_stopped":
      return `Follow-ups stopped: ${String(data.detail ?? data.reason ?? "a stop rule applied")}`;
    case "follow_ups_finished":
      return "Follow-ups finished with no reply";
    case "reply_marked":
      return "Marked as replied";
    case "unsubscribed":
      return `The ${String(data.job_title ?? "contact")} unsubscribed`;
    case "task_skipped":
      return data.kind === "call" ? "Call skipped" : `Follow-up ${String(data.step ?? "")} skipped`.replace("  ", " ");
    case "call_task_added":
      return `Call task added for ${shortDate(String(data.due_on))}`;
    case "task_done":
      return "Call done";
    case "reply_added":
      return "Reply pasted";
    case "reply_classified":
      return `Reply read as ${replyClass(data.class)}`;
    case "reply_overridden":
      return `Reply changed from ${replyClass(data.before)} to ${replyClass(data.after)}`;
    case "reply_deleted":
      return "Reply deleted";
    case "follow_ups_paused":
      return `Follow-ups paused until ${shortDate(String(data.until))}`;
    case "follow_ups_resumed":
      return "Follow-ups resumed";
    case "send_failed":
      return `Send failed: ${String(data.error ?? "unknown error")}`;
    case "stage_changed":
      return `Stage moved from ${stage(data.before)} to ${stage(data.after)}${data.reply_class ? ` (reply: ${replyClass(data.reply_class)})` : ""}`;
    default:
      return event.kind.replaceAll("_", " ");
  }
}
