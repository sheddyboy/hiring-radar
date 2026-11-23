"use client";

import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useCancelRun, type Run } from "@/features/runs/api";

// Cancels a queued run; a run a worker has started carries on.
export function CancelRunButton({ run }: { run: Pick<Run, "id" | "project_id" | "status"> }) {
  const cancel = useCancelRun(run.project_id);
  if (run.status !== "queued") return null;
  return (
    <Button
      variant="ghost"
      size="sm"
      disabled={cancel.isPending}
      onClick={(event) => {
        // Inside a clickable row: don't also select it.
        event.stopPropagation();
        cancel.mutate(run.id, {
          onSuccess: () => toast.success("Run cancelled"),
          onError: (error) => toast.error(error.message),
        });
      }}
    >
      {cancel.isPending ? "Cancelling…" : "Cancel"}
    </Button>
  );
}
