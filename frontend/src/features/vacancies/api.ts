import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type ProjectVacancy = Schemas["ProjectVacancyOut"];
export type ReviewStatus = ProjectVacancy["review_status"];
export type VacancyStatus = ProjectVacancy["status"];
export type VacancyUpdate = Schemas["ProjectVacancyUpdate"];
export type VacancyCorrection = Schemas["VacancyCorrection"];
export type ManualVacancyIn = Schemas["ManualVacancyIn"];
export type VacancyEvent = Schemas["VacancyEventOut"];
export type ScoreDimension = Schemas["ScoreDimension"];
export type VacancySummary = Schemas["VacancySummaryOut"];
export type Seniority = NonNullable<VacancyCorrection["seniority"]>;
export type WorkplaceModel = NonNullable<VacancyCorrection["workplace_model"]>;
// "open" is live, possibly live or unverified, so manual and search roles show too.
export type StatusFilter = VacancyStatus | "open";
// Where roles came from: confirmed is the company's own feed or a consultant.
export type SourceFilter = "all" | "confirmed" | "search";

export const REVIEW_LABELS: Record<ReviewStatus, string> = {
  new: "New",
  reviewed: "Reviewed",
  dismissed: "Dismissed",
};

export const DIMENSION_LABELS: Record<ScoreDimension["dimension"], string> = {
  sector: "Sector",
  role_fit: "Role fit",
  location: "Location",
  seniority: "Seniority",
  commercial: "Commercial relevance",
  agency_demand: "Agency demand",
};

export const VACANCY_STATUS_LABELS: Record<VacancyStatus, string> = {
  verified_live: "Live",
  possibly_live: "Possibly live",
  closed: "Closed",
  unverified: "Unverified",
};

export const SENIORITY_LABELS: Record<Seniority, string> = {
  junior: "Junior",
  mid: "Mid",
  senior: "Senior",
  director: "Director",
  vp: "VP",
  executive: "Executive",
};

export const WORKPLACE_LABELS: Record<WorkplaceModel, string> = {
  onsite: "On site",
  hybrid: "Hybrid",
  remote: "Remote",
};

// Roles that come from no feed; only a consultant changes their status.
export const MANUAL_SOURCE = "manual";
// Roles found through web search: never confirmed live (slice 19).
export const SEARCH_SOURCE = "search";

type Filters = {
  lowScores: boolean;
  status: StatusFilter;
  reviewStatus: ReviewStatus | null;
  source: SourceFilter;
};

export function useProjectVacancies(projectId: string, filters: Filters) {
  const params = new URLSearchParams({ status: filters.status });
  // Without min_score the API hides roles scored below its threshold.
  if (filters.lowScores) params.set("min_score", "0");
  if (filters.reviewStatus) params.set("review_status", filters.reviewStatus);
  if (filters.source !== "all") params.set("source", filters.source);
  return useQuery({
    queryKey: ["vacancies", projectId, filters],
    queryFn: () => apiFetch<ProjectVacancy[]>(`/projects/${projectId}/vacancies?${params}`),
  });
}

// Under the "vacancies" key, so a finished refresh run reloads it too.
export function useVacancySummary(projectId: string) {
  return useQuery({
    queryKey: ["vacancies", projectId, "summary"],
    queryFn: () => apiFetch<VacancySummary>(`/projects/${projectId}/vacancies/summary`),
  });
}

export function useUpdateVacancy(projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ vacancyId, ...body }: VacancyUpdate & { vacancyId: string }) =>
      apiFetch<ProjectVacancy>(`/projects/${projectId}/vacancies/${vacancyId}`, {
        method: "PATCH",
        ...jsonBody(body),
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["vacancies", projectId] }),
  });
}

// A vacancy is shared by every project and the company page, so edits refresh
// all of them, plus the history lists that record the change.
function useRefreshVacancies() {
  const client = useQueryClient();
  return (vacancyId: string) => {
    for (const key of ["vacancies", "company-vacancies", "history"]) {
      client.invalidateQueries({ queryKey: [key] });
    }
    client.invalidateQueries({ queryKey: ["vacancy-events", vacancyId] });
  };
}

export function useAddVacancy(projectId: string) {
  const refresh = useRefreshVacancies();
  return useMutation({
    mutationFn: (body: ManualVacancyIn) =>
      apiFetch<ProjectVacancy>(`/projects/${projectId}/vacancies`, {
        method: "POST",
        ...jsonBody(body),
      }),
    onSuccess: (vacancy) => refresh(vacancy.id),
  });
}

export function useCorrectVacancy() {
  const refresh = useRefreshVacancies();
  return useMutation({
    mutationFn: ({ vacancyId, ...body }: VacancyCorrection & { vacancyId: string }) =>
      apiFetch<Schemas["VacancyOut"]>(`/vacancies/${vacancyId}`, {
        method: "PATCH",
        ...jsonBody(body),
      }),
    onSuccess: (vacancy) => refresh(vacancy.id),
  });
}

export function useResetCorrections() {
  const refresh = useRefreshVacancies();
  return useMutation({
    mutationFn: (vacancyId: string) =>
      apiFetch<Schemas["VacancyOut"]>(`/vacancies/${vacancyId}/corrections`, {
        method: "DELETE",
      }),
    onSuccess: (vacancy) => refresh(vacancy.id),
  });
}

export function useVacancyEvents(vacancyId: string) {
  return useQuery({
    queryKey: ["vacancy-events", vacancyId],
    queryFn: () => apiFetch<VacancyEvent[]>(`/vacancies/${vacancyId}/events`),
  });
}
