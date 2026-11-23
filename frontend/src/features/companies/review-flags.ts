import type { ProjectCompany } from "@/features/companies/api";

type ReviewFlag = ProjectCompany["review_flags"][number];

// Flags stay as history, but only ask for review while the company is untriaged.
const UNTRIAGED: ProjectCompany["status"][] = ["new", "researching"];

const FLAG_LABELS: Record<string, string> = {
  funding_stage_conflict: "Funding stage disputed",
  funding_date_conflict: "Funding date disputed",
  hq_conflict: "HQ disputed",
  size_conflict: "Headcount disputed",
  ownership_conflict: "Ownership disputed",
  possible_duplicate: "Possible duplicate",
};

const VALUE_LABELS: Record<string, string> = {
  exa_check: "Exa's check",
  profile: "Exa's profile",
  funding_stage: "Funding stage",
  funding_date: "Funding date",
  hq_country: "HQ country",
  employees: "Headcount",
  ownership: "Ownership",
  other_domain: "Other domain",
  locations: "Project locations",
  company_sizes: "Project sizes",
};

export function needsReview(company: ProjectCompany): boolean {
  return company.review_flags.length > 0 && UNTRIAGED.includes(company.status);
}

export function flagLabel(code: string): string {
  if (FLAG_LABELS[code]) return FLAG_LABELS[code];
  if (code.startsWith("unclear_")) return "Exa could not tell";
  return code.replaceAll("_", " ");
}

export function flagValues(flag: ReviewFlag): { label: string; value: string }[] {
  // Internal ids are not for consultants.
  return Object.entries(flag.values)
    .filter(([key]) => key !== "exa_item_id")
    .map(([key, value]) => ({
      label: VALUE_LABELS[key] ?? key.replaceAll("_", " "),
      value: Array.isArray(value) ? value.join(", ") : String(value),
    }));
}
