import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useKindActive } from "@/features/runs/api";
import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Opportunity = Schemas["OpportunityOut"];
export type OpportunityDetail = Schemas["OpportunityDetail"];
export type OpportunityEvent = Schemas["OpportunityEventOut"];
export type OpportunityUpdate = Schemas["OpportunityUpdate"];
export type Stage = Opportunity["stage"];

export const STAGE_LABELS: Record<Stage, string> = {
  open: "Open",
  contacted: "Contacted",
  engaged: "Engaged",
  meeting: "Meeting",
  nurture: "Nurture",
  won: "Won",
  lost: "Lost",
};

// Pipeline order, for filters and lists.
export const STAGES: Stage[] = ["open", "contacted", "engaged", "meeting", "nurture", "won", "lost"];

export const CONFIDENCE_LABELS: Record<string, string> = {
  high: "High confidence",
  medium: "Medium confidence",
  low: "Low confidence",
};

// While a run works, so its result shows within a second or two of finishing.
const POLL_MS = 1500;

// True while the project's 'hiring_manager' run is queued or running; when it
// ends, the opportunity lists and pages reload once to show its answers.
const HIRING_MANAGER_RELOAD = [["opportunities"], ["opportunity"]];

export function useHiringManagerRun(projectId: string): boolean {
  return useKindActive(projectId, "hiring_manager", HIRING_MANAGER_RELOAD);
}

export function useProjectOpportunities(projectId: string) {
  const working = useHiringManagerRun(projectId);
  return useQuery({
    queryKey: ["opportunities", projectId],
    queryFn: () => apiFetch<Opportunity[]>(`/projects/${projectId}/opportunities`),
    refetchInterval: working ? POLL_MS : false,
  });
}

// The page learns its project from this query, so it passes `poll` from a
// child that knows the project's runs; both observers share one cache entry.
export function useOpportunity(id: string, poll = false) {
  return useQuery({
    queryKey: ["opportunity", id],
    queryFn: () => apiFetch<OpportunityDetail>(`/opportunities/${id}`),
    refetchInterval: poll ? POLL_MS : false,
  });
}

function useRefreshOpportunities() {
  const client = useQueryClient();
  return (projectId: string) => {
    client.invalidateQueries({ queryKey: ["opportunities", projectId] });
    client.invalidateQueries({ queryKey: ["opportunity"] });
    client.invalidateQueries({ queryKey: ["runs", projectId] });
    client.invalidateQueries({ queryKey: ["history"] });
  };
}

// Pursue a vacancy or a signal. Pursuing again returns the same opportunity.
export function usePursue(projectId: string) {
  const refresh = useRefreshOpportunities();
  return useMutation({
    mutationFn: (body: { vacancy_id: string } | { signal_id: string }) =>
      apiFetch<Opportunity>(`/projects/${projectId}/opportunities`, {
        method: "POST",
        ...jsonBody(body),
      }),
    onSuccess: () => refresh(projectId),
  });
}

export function useUpdateOpportunity(id: string, projectId: string) {
  const client = useQueryClient();
  const refresh = useRefreshOpportunities();
  return useMutation({
    mutationFn: (body: OpportunityUpdate) =>
      apiFetch<OpportunityDetail>(`/opportunities/${id}`, {
        method: "PATCH",
        ...jsonBody(body),
      }),
    // The response is the whole opportunity: show it at once, then refresh
    // the lists around it.
    onSuccess: (saved) => {
      client.setQueryData(["opportunity", id], saved);
      refresh(projectId);
    },
  });
}
