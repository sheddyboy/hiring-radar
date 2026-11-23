import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Project = Schemas["ProjectOut"];
export type ProjectCreate = Schemas["ProjectCreate"];
export type ProjectUpdate = Schemas["ProjectUpdate"];
export type ProjectCriteria = Schemas["ProjectCriteria"];
export type ProjectStatus = Project["status"];
export type SearchFrequency = Project["search_frequency"];
export type RefreshFrequency = Project["refresh_frequency"];

export const STATUS_LABELS: Record<ProjectStatus, string> = {
  active: "Active",
  paused: "Paused",
  archived: "Archived",
};

export function useProjects(status: ProjectStatus | null) {
  return useQuery({
    queryKey: ["projects", status],
    queryFn: () => apiFetch<Project[]>(status ? `/projects?status=${status}` : "/projects"),
  });
}

export function useProject(id: string) {
  return useQuery({
    queryKey: ["project", id],
    queryFn: () => apiFetch<Project>(`/projects/${id}`),
  });
}

function useSaved() {
  // After any write, refresh the list and cache the saved project.
  const client = useQueryClient();
  return (project: Project) => {
    client.setQueryData(["project", project.id], project);
    client.invalidateQueries({ queryKey: ["projects"] });
  };
}

export function useCreateProject() {
  const saved = useSaved();
  return useMutation({
    mutationFn: (body: ProjectCreate) =>
      apiFetch<Project>("/projects", { method: "POST", ...jsonBody(body) }),
    onSuccess: saved,
  });
}

export function useUpdateProject(id: string) {
  const saved = useSaved();
  return useMutation({
    mutationFn: (body: ProjectUpdate) =>
      apiFetch<Project>(`/projects/${id}`, { method: "PATCH", ...jsonBody(body) }),
    onSuccess: saved,
  });
}

export function useCloneProject(id: string) {
  const saved = useSaved();
  return useMutation({
    mutationFn: () => apiFetch<Project>(`/projects/${id}/clone`, { method: "POST" }),
    onSuccess: saved,
  });
}
