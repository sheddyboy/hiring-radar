import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useKindActive } from "@/features/runs/api";
import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Task = Schemas["TaskOut"];
export type TaskListItem = Schemas["TaskListItem"];
export type TaskStatus = Task["status"];

const FOLLOW_UP_RELOAD = [["opportunity"], ["tasks"]];

// True while a follow-up is being written in the project; reloads when it ends.
export function useFollowUpRun(projectId: string): boolean {
  return useKindActive(projectId, "follow_up_draft", FOLLOW_UP_RELOAD);
}

export function useTasks(status: TaskStatus, enabled: boolean) {
  return useQuery({
    queryKey: ["tasks", status],
    queryFn: () => apiFetch<TaskListItem[]>(`/tasks?status=${status}`),
    enabled,
  });
}

// Tasks change the opportunity, the task list, the queue and History.
function useRefreshTasks() {
  const client = useQueryClient();
  return () => {
    for (const key of ["opportunity", "tasks", "outreach", "history"]) {
      client.invalidateQueries({ queryKey: [key] });
    }
  };
}

export function useDraftFollowUp(taskId: string, projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<Schemas["RunOut"]>(`/tasks/${taskId}/draft`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["runs", projectId] }),
    // A refusal may have stopped the task; show that too.
    onError: () => client.invalidateQueries({ queryKey: ["opportunity"] }),
  });
}

function useTaskAction(taskId: string, action: "skip" | "done") {
  const refresh = useRefreshTasks();
  return useMutation({
    mutationFn: () => apiFetch<Task>(`/tasks/${taskId}/${action}`, { method: "POST" }),
    onSuccess: refresh,
  });
}

export function useSkipTask(taskId: string) {
  return useTaskAction(taskId, "skip");
}

export function useMarkDone(taskId: string) {
  return useTaskAction(taskId, "done");
}

export function useAddCall(opportunityId: string) {
  const refresh = useRefreshTasks();
  return useMutation({
    mutationFn: (body: Schemas["CallTaskIn"]) =>
      apiFetch<Task>(`/opportunities/${opportunityId}/tasks`, {
        method: "POST",
        ...jsonBody(body),
      }),
    onSuccess: refresh,
  });
}

export function useMarkOpportunity(opportunityId: string, mark: "replied" | "unsubscribed") {
  const refresh = useRefreshTasks();
  return useMutation({
    mutationFn: () =>
      apiFetch<Task[]>(`/opportunities/${opportunityId}/${mark}`, { method: "POST" }),
    onSuccess: refresh,
  });
}
