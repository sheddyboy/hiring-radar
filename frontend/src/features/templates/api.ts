import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Template = Schemas["TemplateOut"];
export type TemplateCreate = Schemas["TemplateCreate"];
export type TemplateUpdate = Schemas["TemplateUpdate"];

export function useTemplates() {
  return useQuery({
    queryKey: ["templates"],
    queryFn: () => apiFetch<Template[]>("/templates"),
  });
}

function useInvalidate() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: ["templates"] });
}

export function useCreateTemplate() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: TemplateCreate) =>
      apiFetch<Template>("/templates", { method: "POST", ...jsonBody(body) }),
    onSuccess: invalidate,
  });
}

export function useUpdateTemplate() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: TemplateUpdate }) =>
      apiFetch<Template>(`/templates/${id}`, { method: "PATCH", ...jsonBody(body) }),
    onSuccess: invalidate,
  });
}

export function useDeleteTemplate() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) => apiFetch<void>(`/templates/${id}`, { method: "DELETE" }),
    onSuccess: invalidate,
  });
}

// The creator or an admin may rename, replace or delete a template.
export function canChange(template: Template, me: { user_id: string; role: string } | undefined) {
  return Boolean(me && (me.role === "admin" || template.created_by === me.user_id));
}
