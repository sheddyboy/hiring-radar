import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type SpendSummary = Schemas["SpendSummaryOut"];
export type ExaCall = Schemas["ExaCallOut"];
export type ExaBudget = Schemas["ExaBudgetOut"];

export function useSpendSummary() {
  return useQuery({
    queryKey: ["spend-summary"],
    queryFn: () => apiFetch<SpendSummary>("/spend/summary"),
    // Spend moves only when runs finish, so slower than the Activity queue.
    refetchInterval: 30000,
  });
}

export function useExaBudget() {
  return useQuery({
    queryKey: ["exa-budget"],
    queryFn: () => apiFetch<ExaBudget>("/settings/exa-budget"),
  });
}

// Admins only. null goes back to the default cap.
export function useSaveExaBudget() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (dollars: number | null) =>
      apiFetch<ExaBudget>("/settings/exa-budget", {
        method: "PUT",
        ...jsonBody({ monthly_budget_dollars: dollars }),
      }),
    onSuccess: (saved) => {
      client.setQueryData(["exa-budget"], saved);
      client.invalidateQueries({ queryKey: ["spend-summary"] });
    },
  });
}
