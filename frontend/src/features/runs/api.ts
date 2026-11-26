import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Run = Schemas["RunOut"];

export const KIND_LABELS: Record<string, string> = {
  discovery: "Discovery",
  refresh: "Vacancy refresh",
  enrich: "Company details",
  signals: "News signals",
  hiring_manager: "Hiring manager",
  candidate_match: "Candidate match",
  outreach_draft: "Outreach draft",
};

export function isActive(run: Run): boolean {
  return run.status === "queued" || run.status === "running";
}

export function useRuns(projectId: string) {
  return useQuery({
    queryKey: ["runs", projectId],
    queryFn: () => apiFetch<Run[]>(`/runs?project_id=${projectId}`),
    // Poll only while something is running, so statuses move without a reload.
    refetchInterval: (query) => (query.state.data?.some(isActive) ? 1500 : false),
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

// True while the project has a run of this kind queued or running. When the
// last one ends, the given queries reload once to show what it wrote.
export function useKindActive(projectId: string, kind: string, reload: string[][]): boolean {
  const client = useQueryClient();
  const runs = useRuns(projectId);
  const working = runs.data?.some((r) => r.kind === kind && isActive(r)) ?? false;
  // Stays true until the reload after a run has landed, so a card never
  // flashes back to its empty state between "working" and the result.
  const [settling, setSettling] = useState(false);
  const was = useRef(working);
  useEffect(() => {
    if (was.current && !working) {
      setSettling(true);
      Promise.all(reload.map((queryKey) => client.invalidateQueries({ queryKey }))).finally(() =>
        setSettling(false),
      );
    }
    was.current = working;
  }, [working, client, reload]);
  return working || settling;
}
