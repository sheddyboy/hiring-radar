import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type ProjectCompany = Schemas["ProjectCompanyOut"];
export type CompanyStatus = ProjectCompany["status"];
export type CompanyIn = Schemas["CompanyIn"];

export function useProjectCompanies(projectId: string, status: CompanyStatus | null) {
  const query = status ? `?status=${status}` : "";
  return useQuery({
    queryKey: ["companies", projectId, status],
    queryFn: () => apiFetch<ProjectCompany[]>(`/projects/${projectId}/companies${query}`),
  });
}

function useInvalidate(projectId: string) {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: ["companies", projectId] });
}

export function useAddCompany(projectId: string) {
  const invalidate = useInvalidate(projectId);
  return useMutation({
    mutationFn: (body: CompanyIn) =>
      apiFetch<ProjectCompany>(`/projects/${projectId}/companies`, {
        method: "POST",
        ...jsonBody(body),
      }),
    onSuccess: invalidate,
  });
}

export type ImportStatus = Schemas["CompanyImport"]["status"];
export type ImportResult = Schemas["ImportResult"];

export function useImportCompanies(projectId: string) {
  const invalidate = useInvalidate(projectId);
  return useMutation({
    mutationFn: (body: { csv: string; status: ImportStatus }) =>
      apiFetch<ImportResult>(`/projects/${projectId}/companies/import`, {
        method: "POST",
        ...jsonBody(body),
      }),
    onSuccess: invalidate,
  });
}

export function useSetCompanyStatus(projectId: string) {
  const invalidate = useInvalidate(projectId);
  return useMutation({
    mutationFn: ({ companyId, status }: { companyId: string; status: CompanyStatus }) =>
      apiFetch<ProjectCompany>(`/projects/${projectId}/companies/${companyId}`, {
        method: "PATCH",
        ...jsonBody({ status }),
      }),
    onSuccess: invalidate,
  });
}

export type CompanyDetail = Schemas["CompanyDetail"];
export type Vacancy = Schemas["CompanyVacancyOut"];
export type AtsUpdate = Schemas["CompanyAtsUpdate"];
export type AtsProvider = NonNullable<AtsUpdate["ats_provider"]>;

export const ATS_LABELS: Record<AtsProvider, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
  teamtailor: "Teamtailor",
  workable: "Workable",
};

export function useCompany(id: string) {
  return useQuery({
    queryKey: ["company", id],
    queryFn: () => apiFetch<CompanyDetail>(`/companies/${id}`),
  });
}

// With a project, each role also carries its score for that project.
export function useCompanyVacancies(
  id: string,
  status: Vacancy["status"] | null,
  projectId: string | null,
) {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (projectId) params.set("project_id", projectId);
  const query = params.size ? `?${params}` : "";
  return useQuery({
    queryKey: ["company-vacancies", id, status, projectId],
    queryFn: () => apiFetch<Vacancy[]>(`/companies/${id}/vacancies${query}`),
  });
}

export function useSetAts(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: AtsUpdate) =>
      apiFetch<Schemas["CompanyOut"]>(`/companies/${id}`, { method: "PATCH", ...jsonBody(body) }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["company", id] });
      client.invalidateQueries({ queryKey: ["history", "companies", id] });
      // Project company lists include the ATS fields too.
      client.invalidateQueries({ queryKey: ["companies"] });
    },
  });
}

export type CompanyRefreshFrequency = CompanyDetail["refresh_frequency"];

// A company's own refresh schedule. Every 2 hours is for single companies
// only, so these are not the project or org refresh options.
export const COMPANY_REFRESH_LABELS: Record<CompanyRefreshFrequency, string> = {
  default: "Follow its projects",
  every_2_hours: "Every 2 hours",
  every_4_hours: "Every 4 hours",
  every_12_hours: "Every 12 hours",
  daily: "Daily",
};

export function useSetRefreshSchedule(id: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (refresh_frequency: CompanyRefreshFrequency) =>
      apiFetch<Schemas["CompanyOut"]>(`/companies/${id}/refresh-schedule`, {
        method: "PATCH",
        ...jsonBody({ refresh_frequency }),
      }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["company", id] });
      client.invalidateQueries({ queryKey: ["history", "companies", id] });
      client.invalidateQueries({ queryKey: ["activity"] });
    },
  });
}

export type Alias = CompanyDetail["aliases"][number];
export type AliasIn = Schemas["AliasIn"];
export type AliasKind = AliasIn["kind"];

export const ALIAS_KIND_LABELS: Record<Alias["kind"], string> = {
  brand: "Brand",
  subsidiary: "Subsidiary",
  redirect: "Redirect",
};

function useInvalidateCompany(id: string) {
  const client = useQueryClient();
  return () => {
    client.invalidateQueries({ queryKey: ["company", id] });
    client.invalidateQueries({ queryKey: ["history", "companies", id] });
  };
}

export function useAddAlias(id: string) {
  const invalidate = useInvalidateCompany(id);
  return useMutation({
    mutationFn: (body: AliasIn) =>
      apiFetch<Alias[]>(`/companies/${id}/aliases`, { method: "POST", ...jsonBody(body) }),
    onSuccess: invalidate,
  });
}

export function useRemoveAlias(id: string) {
  const invalidate = useInvalidateCompany(id);
  return useMutation({
    mutationFn: (domain: string) =>
      apiFetch<void>(`/companies/${id}/aliases/${encodeURIComponent(domain)}`, {
        method: "DELETE",
      }),
    onSuccess: invalidate,
  });
}
