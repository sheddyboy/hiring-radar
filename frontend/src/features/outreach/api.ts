import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useKindActive } from "@/features/runs/api";
import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Draft = Schemas["DraftOut"];
export type DraftFlag = Draft["flags"][number];
export type DraftUpdate = Schemas["DraftUpdate"];
export type QueueItem = Schemas["QueueItem"];
export type MessageStatus = Draft["status"];
export type QueueStatus = "pending" | "sent" | "rejected" | "approved";

export const STATUS_LABELS: Record<MessageStatus, string> = {
  draft: "Draft",
  pending: "Waiting for approval",
  rejected: "Rejected",
  approved: "Approved",
  sent: "Sent",
  stopped: "Stopped",
};

// "Follow-up 1" or "First email", for queue rows and cards.
export function messageLabel(m: { kind: string; step?: number | null }): string {
  return m.kind === "follow_up" ? `Follow-up${m.step ? ` ${m.step}` : ""}` : "First email";
}

// Mailpit's inbox, where the local sandbox delivers every email.
export const MAILPIT_URL = "http://localhost:8025";

export const FLAG_LABELS: Record<DraftFlag["reason"], string> = {
  not_in_facts: "Not in what we hold",
  uncited: "Not tied to a fact",
  unknown_fact: "Cites a fact we did not give",
  contact_details: "Contact details",
};

const DRAFT_RELOAD = [["opportunity"]];

// True while a draft is being written in the project; the page reloads when it ends.
export function useDraftRun(projectId: string): boolean {
  return useKindActive(projectId, "outreach_draft", DRAFT_RELOAD);
}

export function useStartDraft(opportunityId: string, projectId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiFetch<Schemas["RunOut"]>(`/opportunities/${opportunityId}/draft`, { method: "POST" }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["runs", projectId] }),
  });
}

export function useEditDraft(draftId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: DraftUpdate) =>
      apiFetch<Draft>(`/drafts/${draftId}`, { method: "PATCH", ...jsonBody(body) }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ["opportunity"] });
      client.invalidateQueries({ queryKey: ["history"] });
    },
  });
}

// Every approval step changes the opportunity, the queue and History.
function useRefreshOutreach() {
  const client = useQueryClient();
  return () => {
    for (const key of ["opportunity", "outreach", "history"]) {
      client.invalidateQueries({ queryKey: [key] });
    }
  };
}

export function useQueue(status: QueueStatus, enabled: boolean) {
  return useQuery({
    queryKey: ["outreach", status],
    queryFn: () => apiFetch<QueueItem[]>(`/outreach?status=${status}`),
    enabled,
  });
}

function useDraftAction(draftId: string, action: "submit" | "approve" | "send") {
  const refresh = useRefreshOutreach();
  return useMutation({
    mutationFn: () => apiFetch<Draft>(`/drafts/${draftId}/${action}`, { method: "POST" }),
    onSuccess: refresh,
  });
}

export function useSubmitDraft(draftId: string) {
  return useDraftAction(draftId, "submit");
}

export function useApproveDraft(draftId: string) {
  return useDraftAction(draftId, "approve");
}

export function useRetrySend(draftId: string) {
  return useDraftAction(draftId, "send");
}

export function useRejectDraft(draftId: string) {
  const refresh = useRefreshOutreach();
  return useMutation({
    mutationFn: (comment: string) =>
      apiFetch<Draft>(`/drafts/${draftId}/reject`, { method: "POST", ...jsonBody({ comment }) }),
    onSuccess: refresh,
  });
}
