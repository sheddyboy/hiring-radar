import type { Schemas } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/dates";

export type AuditEntry = Schemas["AuditEntryOut"];
type Values = Record<string, unknown> | null | undefined;

// Keys that say where a change happened rather than what changed.
const CONTEXT_KEYS = new Set([
  "project_id",
  "company_id",
  "company_name",
  "vacancy_title",
  "bulk",
]);

const FIELD_LABELS: Record<string, string> = {
  title: "title",
  location: "location",
  workplace_model: "workplace",
  employment_type: "employment type",
  seniority: "seniority",
  closes_at: "closing date",
  status: "status",
  review_status: "review",
  own_role: "Our role",
  relevance_score: "relevance",
  ats_provider: "ATS",
  ats_board: "ATS board",
  target_volume: "target volume",
  search_frequency: "search frequency",
  criteria: "criteria",
  name: "name",
};

export function fieldLabel(key: string): string {
  return FIELD_LABELS[key] ?? key.replaceAll("_", " ");
}

export function formatValue(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return "none";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (key.endsWith("_at") && typeof value === "string") {
    return formatDate(value);
  }
  if (typeof value === "object") return "updated";
  return String(value).replaceAll("_", " ");
}

// "title from A to B; location from X to none", skipping context keys and
// fields whose value did not move.
export function describeChanges(before: Values, after: Values): string {
  const keys = new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})]);
  const parts: string[] = [];
  for (const key of keys) {
    if (CONTEXT_KEYS.has(key)) continue;
    const old = before?.[key];
    const next = after?.[key];
    if (JSON.stringify(old) === JSON.stringify(next)) continue;
    if (!before || !(key in before)) {
      parts.push(`${fieldLabel(key)} ${formatValue(key, next)}`);
    } else {
      parts.push(
        `${fieldLabel(key)} from ${formatValue(key, old)} to ${formatValue(key, next)}`,
      );
    }
  }
  return parts.join("; ");
}

// One readable line per audit row; falls back to the raw entity and action.
export function describeEntry(entry: AuditEntry): string {
  const after = entry.after ?? {};
  const before = entry.before ?? {};
  const name = (after.name ?? before.name ?? after.title ?? before.title) as string | undefined;
  const changes = describeChanges(entry.before, entry.after);
  const role = (after.vacancy_title ?? before.vacancy_title ?? "a role") as string;
  switch (`${entry.entity}.${entry.action}`) {
    case "project.create":
      return `Created the project${name ? ` ${name}` : ""}`;
    case "project.update":
      return `Edited the project: ${changes || "no visible change"}`;
    case "project.clone":
      return "Cloned the project";
    case "project.add_member":
      return "Added a collaborator";
    case "project.remove_member":
      return "Removed a collaborator";
    case "project_company.add":
      return `Added ${name ?? "a company"}${after.bulk ? " from an uploaded list" : ""}${
        after.status ? ` as ${formatValue("status", after.status)}` : ""
      }`;
    case "project_company.update_status":
      return `Changed company status from ${formatValue("status", before.status)} to ${formatValue(
        "status",
        after.status,
      )}`;
    case "company.update_ats":
      return `Set the ATS board: ${changes || "cleared"}`;
    case "company.add_alias":
      return `Added alias ${after.alias_domain} (${after.kind})`;
    case "company.remove_alias":
      return `Removed alias ${before.alias_domain}`;
    case "project_vacancy.update":
      return `Updated ${role}: ${changes}`;
    case "vacancy.create":
      return `Added the role ${name ?? ""} by hand`.replace("  ", " ");
    case "vacancy.correct":
      return `Corrected ${role}: ${changes}`;
    case "vacancy.reset_corrections":
      return `Reset ${role} to its source values: ${changes}`;
    case "template.create":
      return `Saved the template ${name ?? ""}`.trim();
    case "template.update": {
      const renamed = after.name ? `Renamed the template ${before.name} to ${after.name}` : "";
      if (!after.criteria) return renamed;
      return renamed
        ? `${renamed} and replaced its criteria`
        : `Replaced the criteria of the template ${before.name}`;
    }
    case "template.delete":
      return `Deleted the template ${before.name}`;
    case "opportunity.create":
      if (after.vacancy_title) {
        const at = after.company_name ? ` at ${after.company_name}` : "";
        return `Pursued ${after.vacancy_title}${at}`;
      }
      return after.signal_summary
        ? `Pursued the news "${after.signal_summary}"`
        : "Pursued an opportunity";
    case "opportunity.update": {
      const at = after.company_name ? ` at ${after.company_name}` : "";
      if ("hiring_manager_role" in after) {
        return `Set the hiring manager${at} to ${after.hiring_manager_role}`;
      }
      if ("stage" in after) {
        return `Moved the opportunity${at} from ${formatValue("stage", before.stage)} to ${formatValue("stage", after.stage)}`;
      }
      return `Updated the opportunity${at}: ${changes}`;
    }
    case "opportunity.find_contact": {
      const at = after.company_name ? ` at ${after.company_name}` : "";
      const found = Number(after.found ?? 0);
      return `Looked for the hiring manager${at}: found ${found} ${found === 1 ? "person" : "people"}`;
    }
    case "opportunity.choose_contact":
      return `Changed the contact${after.company_name ? ` at ${after.company_name}` : ""}`;
    case "contact.delete":
      return `Removed a contact (${before.job_title ?? "a person"})`;
    case "candidate.create":
      return `Added the candidate "${after.headline}"`;
    case "candidate.update":
      return `Edited the candidate "${after.headline}"`;
    case "candidate.archive":
      return `Archived the candidate "${after.headline}"`;
    case "candidate.restore":
      return `Restored the candidate "${after.headline}"`;
    case "opportunity.choose_candidate":
      return `Chose the candidate "${after.headline}"${after.company_name ? ` for ${after.company_name}` : ""}`;
    case "opportunity.edit_draft":
      return `Edited the outreach draft${after.company_name ? ` for ${after.company_name}` : ""}`;
    case "opportunity.submit_draft":
      return `Submitted the outreach email${after.company_name ? ` for ${after.company_name}` : ""}`;
    case "opportunity.approve_draft":
      return `Approved the outreach email${after.company_name ? ` for ${after.company_name}` : ""}`;
    case "opportunity.reject_draft":
      return `Sent back the outreach email${after.company_name ? ` for ${after.company_name}` : ""}`;
    case "opportunity.send_email":
      return `Sent the outreach email${after.company_name ? ` for ${after.company_name}` : ""}`;
    case "run.create":
      return `Started a ${formatValue("kind", after.kind)} run`;
    default:
      return `${entry.entity.replaceAll("_", " ")} ${entry.action.replaceAll("_", " ")}${
        changes ? `: ${changes}` : ""
      }`;
  }
}

export function when(value: string): string {
  return formatDateTime(value);
}
