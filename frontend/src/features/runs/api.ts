import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Run = Schemas["RunOut"];

export const KIND_LABELS: Record<string, string> = {
  discovery: "Discovery",
  refresh: "Vacancy refresh",
  enrich: "Company details",
  signals: "News signals",
};

export function isActive(run: Run): boolean {
  return run.status === "queued" || run.status === "running";
}

export function useRuns(projectId: string) {
  return useQuery({
    queryKey: ["runs", projectId],
    queryFn: () => apiFetch<Run[]>(`/runs?project_id=${projectId}`),
    // Poll only while something is running, so statuses move without a reload.
    refetchInterval: (query) => (query.state.data?.some(isActive) ? 3000 : false),
  });
}

export function useCancelRun(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => apiFetch<Run>(`/runs/${runId}/cancel`, { method: "POST" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["runs", projectId] });
      client.invalidateQueries({ queryKey: ["activity"] });
    },
  });
}

export function useStartRun(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ kind, payload }: { kind: string; payload?: Record<string, unknown> }) =>
      apiFetch<Run>("/runs", {
        method: "POST",
        ...jsonBody({ project_id: projectId, kind, payload: payload ?? {} }),
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["runs", projectId] }),
  });
}
