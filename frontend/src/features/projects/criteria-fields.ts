import type { ProjectCriteria } from "@/features/projects/api";

export type ChoiceField = "workplace_models" | "ownership";
export type ListField = Exclude<keyof ProjectCriteria, "description" | ChoiceField>;
export type CriteriaGroup = "Geography" | "Companies" | "Roles";

export const GROUPS: CriteriaGroup[] = ["Geography", "Companies", "Roles"];

// The free-text list fields of ProjectCriteria, in form order, with help text.
export const LIST_FIELDS: { key: ListField; label: string; hint: string; group: CriteriaGroup }[] = [
  { key: "locations", label: "Locations", hint: "countries, e.g. UK", group: "Geography" },
  { key: "regions", label: "Cities or regions", hint: "optional, e.g. London, Manchester", group: "Geography" },
  { key: "sectors", label: "Sectors", hint: "e.g. fintech, payments", group: "Companies" },
  { key: "company_sizes", label: "Company sizes", hint: "e.g. 50-200, 200-1000", group: "Companies" },
  { key: "funding_stages", label: "Funding stages", hint: "e.g. Series B, Series C", group: "Companies" },
  { key: "revenue_ranges", label: "Estimated revenue", hint: "e.g. £10m-£50m", group: "Companies" },
  {
    key: "growth_signals",
    label: "Growth signals",
    hint: "e.g. recent funding, new office, hiring sales",
    group: "Companies",
  },
  {
    key: "competitors",
    label: "Competitors or peers of",
    hint: "names or domains; finds similar companies",
    group: "Companies",
  },
  { key: "keywords", label: "Keywords", hint: "words that describe good targets", group: "Companies" },
  { key: "exclude_keywords", label: "Exclude companies", hint: "words that rule a company out", group: "Companies" },
  {
    key: "example_companies",
    label: "Example companies",
    hint: "names or domains of good leads",
    group: "Companies",
  },
  {
    key: "target_roles",
    label: "Target roles",
    hint: "include synonyms, e.g. CRO, Chief Revenue Officer",
    group: "Roles",
  },
  {
    key: "exclude_role_keywords",
    label: "Exclude roles",
    hint: "whole words in titles that rule a role out, e.g. SDR, Intern",
    group: "Roles",
  },
  {
    key: "seniority_levels",
    label: "Seniority levels",
    hint: "lowest level wanted: junior, mid, senior, director, vp, executive",
    group: "Roles",
  },
];

// Fields with fixed values, edited as checkboxes. Nothing ticked means any.
export const CHOICE_FIELDS: {
  key: ChoiceField;
  label: string;
  hint: string;
  group: CriteriaGroup;
  options: Record<string, string>;
}[] = [
  {
    key: "workplace_models",
    label: "Workplace",
    hint: "Roles with another known model are left out; none ticked means any",
    group: "Geography",
    options: { onsite: "On-site", hybrid: "Hybrid", remote: "Remote" },
  },
  {
    key: "ownership",
    label: "Ownership",
    hint: "Weighed only where evidence states it; none ticked means any",
    group: "Companies",
    options: {
      founder_owned: "Founder-owned",
      vc_backed: "VC-backed",
      pe_backed: "PE-backed",
      public: "Public",
      subsidiary: "Subsidiary",
    },
  },
];

export function splitList(text: string): string[] {
  return text
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}
