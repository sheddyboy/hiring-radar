import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useKindActive } from "@/features/runs/api";
import { apiFetch, jsonBody, type Schemas } from "@/lib/api";

export type Reply = Schemas["ReplyOut"];
export type ReplyClass = NonNullable<Reply["reply_class"]>;
export type ExampleReply = Schemas["ExampleReply"];

const CLASSIFY_RELOAD = [["opportunity"], ["tasks"]];

// True while a reply is being read in the project; reloads when it ends.
export function useClassifyRun(projectId: string): boolean {
  return useKindActive(projectId, "reply_classify", CLASSIFY_RELOAD);
}

// A reply changes the opportunity, its follow-ups, the task list and History.
function useRefresh(projectId: string) {
  const client = useQueryClient();
  return () => {
    for (const key of [["opportunity"], ["tasks"], ["history"], ["runs", projectId]]) {
      client.invalidateQueries({ queryKey: key });
    }
  };
}

export function useExamples(enabled: boolean) {
  return useQuery({
    queryKey: ["reply-examples"],
    queryFn: () => apiFetch<ExampleReply[]>("/replies/examples"),
    enabled,
    staleTime: Infinity,
  });
}

export function usePasteReply(opportunityId: string, projectId: string) {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (body: Schemas["ReplyIn"]) =>
      apiFetch<Reply>(`/opportunities/${opportunityId}/replies`, {
        method: "POST",
        ...jsonBody(body),
      }),
    onSuccess: refresh,
  });
}

export function useClassifyAgain(replyId: string, projectId: string) {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: () => apiFetch<Reply>(`/replies/${replyId}/classify`, { method: "POST" }),
    onSuccess: refresh,
  });
}

export function useSetClass(replyId: string, projectId: string) {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: (reply_class: ReplyClass) =>
      apiFetch<Reply>(`/replies/${replyId}/class`, {
        method: "PUT",
        ...jsonBody({ reply_class }),
      }),
    onSuccess: refresh,
  });
}

export function useDeleteReply(replyId: string, projectId: string) {
  const refresh = useRefresh(projectId);
  return useMutation({
    mutationFn: () => apiFetch<void>(`/replies/${replyId}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
}
