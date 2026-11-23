import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { apiFetch, type Schemas } from "@/lib/api";

export type Signal = Schemas["SignalOut"];
export type SignalKind = Signal["kind"];

export const SIGNAL_KIND_LABELS: Record<SignalKind, string> = {
  funding: "Funding",
  expansion: "Expansion",
  leadership_hire: "Leadership",
  acquisition: "Acquisition",
  product_launch: "Product launch",
  headcount_growth: "Hiring growth",
  restructuring: "Restructuring",
  other: "Other news",
};

export function signalsKey(companyId: string) {
  return ["company-signals", companyId];
}

export function useCompanySignals(companyId: string) {
  return useQuery({
    queryKey: signalsKey(companyId),
    queryFn: () => apiFetch<Signal[]>(`/companies/${companyId}/signals`),
  });
}

export type ProjectSignal = Schemas["ProjectSignalOut"];
export type SignalPeriod = 30 | 90 | 365;
export type ProjectSignalFilters = {
  days: SignalPeriod;
  kind: SignalKind | null;
  withoutRoles: boolean;
};

export function useProjectSignals(projectId: string, filters: ProjectSignalFilters) {
  const query = new URLSearchParams({ days: String(filters.days) });
  if (filters.kind) query.set("kind", filters.kind);
  if (filters.withoutRoles) query.set("without_roles", "true");
  return useQuery({
    queryKey: ["project-signals", projectId, filters],
    queryFn: () => apiFetch<ProjectSignal[]>(`/projects/${projectId}/signals?${query}`),
    // Keep the last list on screen while a filter change loads.
    placeholderData: keepPreviousData,
  });
}
