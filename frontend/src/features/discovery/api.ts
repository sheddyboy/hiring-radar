import { useMutation, useQueryClient } from "@tanstack/react-query";

import { apiFetch, type Schemas } from "@/lib/api";

export type DiscoveryPreview = Schemas["DiscoveryPreviewOut"];
export type PlannedCriterion = Schemas["PlannedCriterion"];

// One fast LLM call and one Exa preview: costs about a cent, so on demand only.
export function useDiscoveryPreview(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<DiscoveryPreview>(`/projects/${projectId}/discovery/preview`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["spend-summary"] }),
  });
}
