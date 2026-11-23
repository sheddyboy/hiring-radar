import { useQuery } from "@tanstack/react-query";

import { apiFetch, type Schemas } from "@/lib/api";

export type Research = Schemas["ResearchOut"];
export type ResearchNotes = Research["notes"];

export function researchKey(companyId: string) {
  return ["company-research", companyId];
}

// Notes from Exa's agent, newest first. The 'research' run writes them.
export function useCompanyResearch(companyId: string) {
  return useQuery({
    queryKey: researchKey(companyId),
    queryFn: () => apiFetch<Research[]>(`/companies/${companyId}/research`),
  });
}
