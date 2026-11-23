import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Exclusion = Schemas["ExclusionOut"];
export type ExclusionKind = Exclusion["kind"];
export type ExclusionCategory = Exclusion["category"];
export type ExclusionCreate = Schemas["ExclusionCreate"];
export type BulkResult = Schemas["BulkResult"];

export const KIND_LABELS: Record<ExclusionKind, string> = {
  domain: "Domain",
  company: "Company name",
};

export const CATEGORY_LABELS: Record<ExclusionCategory, string> = {
  client: "Existing client",
  live_assignment: "Live assignment",
  do_not_contact: "Do not contact",
  restricted: "Restricted",
  other: "Other",
};

export function useExclusions(kind: ExclusionKind | null, category: ExclusionCategory | null) {
  const params = new URLSearchParams();
  if (kind) params.set("kind", kind);
  if (category) params.set("category", category);
  const query = params.size ? `?${params}` : "";
  return useQuery({
    queryKey: ["exclusions", kind, category],
    queryFn: () => apiFetch<Exclusion[]>(`/exclusions${query}`),
  });
}

function useInvalidate() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: ["exclusions"] });
}

export function useAddExclusion() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: ExclusionCreate) =>
      apiFetch<Exclusion>("/exclusions", { method: "POST", ...jsonBody(body) }),
    onSuccess: invalidate,
  });
}

export function useAddExclusions() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (items: ExclusionCreate[]) =>
      apiFetch<BulkResult>("/exclusions/bulk", { method: "POST", ...jsonBody({ items }) }),
    onSuccess: invalidate,
  });
}

export function useRemoveExclusion() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) => apiFetch<void>(`/exclusions/${id}`, { method: "DELETE" }),
    onSuccess: invalidate,
  });
}
