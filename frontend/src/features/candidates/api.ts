import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useKindActive } from "@/features/runs/api";
import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Candidate = Schemas["CandidateOut"];
export type CandidateCreate = Schemas["CandidateCreate"];
export type CandidateUpdate = Schemas["CandidateUpdate"];
export type CandidatePick = Schemas["CandidatePickOut"];
export type Availability = Candidate["availability"];

export const AVAILABILITY_LABELS: Record<Availability, string> = {
  available: "Available",
  open_to_offers: "Open to offers",
  not_looking: "Not looking",
};

export function useCandidates(status: "active" | "archived", enabled: boolean) {
  return useQuery({
    queryKey: ["candidates", status],
    queryFn: () => apiFetch<Candidate[]>(`/candidates?status=${status}`),
    enabled,
  });
}

function useRefresh() {
  const client = useQueryClient();
  return () => {
    client.invalidateQueries({ queryKey: ["candidates"] });
    client.invalidateQueries({ queryKey: ["opportunity"] });
    client.invalidateQueries({ queryKey: ["history"] });
  };
}

export function useCreateCandidate() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: CandidateCreate) =>
      apiFetch<Candidate>("/candidates", { method: "POST", ...jsonBody(body) }),
    onSuccess: refresh,
  });
}

export function useUpdateCandidate(id: string) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (body: CandidateUpdate) =>
      apiFetch<Candidate>(`/candidates/${id}`, { method: "PATCH", ...jsonBody(body) }),
    onSuccess: refresh,
  });
}

export function useSetCandidateStatus(id: string) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (action: "archive" | "restore") =>
      apiFetch<Candidate>(`/candidates/${id}/${action}`, { method: "POST" }),
    onSuccess: refresh,
  });
}

const MATCH_RELOAD = [["opportunity"]];

// True while a candidate match runs in the project; the page reloads when it ends.
export function useCandidateMatchRun(projectId: string): boolean {
  return useKindActive(projectId, "candidate_match", MATCH_RELOAD);
}

export function useMatchCandidate(opportunityId: string, projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<Schemas["RunOut"]>(`/opportunities/${opportunityId}/candidate/match`, {
        method: "POST",
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["runs", projectId] }),
  });
}

export function useChooseCandidate(opportunityId: string) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (candidateId: string) =>
      apiFetch<CandidatePick>(`/opportunities/${opportunityId}/candidate`, {
        method: "PUT",
        ...jsonBody({ candidate_id: candidateId }),
      }),
    onSuccess: refresh,
  });
}
