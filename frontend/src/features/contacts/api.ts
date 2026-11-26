import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Contact = Schemas["ContactOut"];
export type Lookup = Schemas["LookupOut"];

export const SOURCE_LABELS: Record<string, string> = { fake: "Fictional contact" };

export function useCompanyContacts(companyId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["company-contacts", companyId],
    queryFn: () => apiFetch<Contact[]>(`/companies/${companyId}/contacts`),
    enabled,
  });
}

// A contact change shows on the opportunity, its company's people and History.
function useRefresh(companyId: string) {
  const client = useQueryClient();
  return () => {
    client.invalidateQueries({ queryKey: ["opportunity"] });
    client.invalidateQueries({ queryKey: ["opportunities"] });
    client.invalidateQueries({ queryKey: ["company-contacts", companyId] });
    client.invalidateQueries({ queryKey: ["history"] });
  };
}

export function useFindContact(opportunityId: string, companyId: string) {
  const refresh = useRefresh(companyId);
  return useMutation({
    mutationFn: () =>
      apiFetch<Lookup>(`/opportunities/${opportunityId}/contact/lookup`, { method: "POST" }),
    onSuccess: refresh,
  });
}

export function useChooseContact(opportunityId: string, companyId: string) {
  const refresh = useRefresh(companyId);
  return useMutation({
    mutationFn: (contactId: string | null) =>
      apiFetch<Lookup>(`/opportunities/${opportunityId}/contact`, {
        method: "PUT",
        ...jsonBody({ contact_id: contactId }),
      }),
    onSuccess: refresh,
  });
}

export function useRemoveContact(companyId: string) {
  const refresh = useRefresh(companyId);
  return useMutation({
    mutationFn: (contactId: string) =>
      apiFetch<void>(`/contacts/${contactId}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
}
