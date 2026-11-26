import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, type Schemas } from "@/lib/api";

export type Activity = Schemas["ActivityOut"];
export type ActivityRun = Schemas["ActivityRunOut"];
export type ScheduleItem = Schemas["ScheduleItemOut"];
export type ProjectSchedule = Schemas["ProjectScheduleOut"];
export type CompanySchedule = Schemas["CompanyScheduleOut"];
export type ScheduleCheck = Schemas["ScheduleCheckOut"];
export type CancelQueued = Schemas["CancelQueuedOut"];
export type CheckPreview = Schemas["CheckPreviewOut"];

export function useActivity() {
  return useQuery({
    queryKey: ["activity"],
    queryFn: () => apiFetch<Activity>("/activity"),
    // A live view: keep statuses, the worker check and due times moving.
    refetchInterval: 5000,
  });
}

// What the schedule check would queue and its Exa estimate; queues nothing.
// Fetched fresh each time the confirm dialog opens.
export function useCheckPreview(enabled: boolean) {
  return useQuery({
    queryKey: ["activity", "check-preview"],
    queryFn: () => apiFetch<CheckPreview>("/activity/schedule-check"),
    enabled,
    staleTime: 0,
  });
}

// Queue the org's due discovery and refresh runs now, as the worker does on its own.
export function useScheduleCheck() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<ScheduleCheck>("/activity/schedule-check", { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["activity"] }),
  });
}

// Admins only: cancel every queued run in the org. Running runs carry on.
export function useCancelQueued() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<CancelQueued>("/activity/cancel-queued", { method: "POST" }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["activity"] });
      client.invalidateQueries({ queryKey: ["runs"] });
    },
  });
}

export function runHref(run: { project_id: string; id: string }): string {
  return `/projects/${run.project_id}?tab=runs&run=${run.id}`;
}
