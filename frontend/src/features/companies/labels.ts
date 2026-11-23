import type { CompanyStatus } from "@/features/companies/api";

export const COMPANY_STATUS_LABELS: Record<CompanyStatus, string> = {
  new: "New",
  researching: "Researching",
  monitoring: "Monitoring",
  priority: "Priority",
  excluded: "Excluded",
  archived: "Archived",
};
