import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/lib/api";
import type { AuditEntry } from "@/features/history/format";

// Who changed what, newest first. Edits elsewhere invalidate ["history"].
export function useHistory(scope: "projects" | "companies", id: string) {
  return useQuery({
    queryKey: ["history", scope, id],
    queryFn: () => apiFetch<AuditEntry[]>(`/${scope}/${id}/history`),
  });
}
