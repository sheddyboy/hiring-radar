import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type OrgSchedule = Schemas["OrgScheduleOut"];
export type OrgScheduleIn = Schemas["OrgScheduleIn"];

export function useOrgSchedule() {
  return useQuery({
    queryKey: ["org-schedule"],
    queryFn: () => apiFetch<OrgSchedule>("/settings/schedule"),
  });
}

export function useSaveOrgSchedule() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (values: OrgScheduleIn) =>
      apiFetch<OrgSchedule>("/settings/schedule", { method: "PUT", ...jsonBody(values) }),
    onSuccess: (saved) => {
      client.setQueryData(["org-schedule"], saved);
      // Projects on the org default now run on the new schedule.
      client.invalidateQueries({ queryKey: ["activity"] });
    },
  });
}
