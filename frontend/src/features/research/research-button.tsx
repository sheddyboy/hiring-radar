"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { researchKey } from "@/features/research/api";
import { isActive, useRuns, useStartRun } from "@/features/runs/api";
import { isApiError } from "@/lib/api";

type Props = { projectId: string; companyId: string };

// Starts a 'research' run for one company and reloads its notes when it ends.
export function ResearchButton({ projectId, companyId }: Props) {
  const client = useQueryClient();
  const start = useStartRun(projectId);
  const runs = useRuns(projectId);
  const [runId, setRunId] = useState<string | null>(null);
  const handled = useRef<string | null>(null);
  const run = runs.data?.find((r) => r.id === runId);
  const waiting = run ? isActive(run) : runId !== null;
  const busy = runs.data?.some((r) => r.kind === "research" && isActive(r)) ?? false;

  useEffect(() => {
    if (!run || isActive(run) || handled.current === run.id) return;
    handled.current = run.id;
    client.invalidateQueries({ queryKey: researchKey(companyId) });
    client.invalidateQueries({ queryKey: ["spend-summary"] });
    if (run.status === "failed") toast.error(`Research failed: ${run.error ?? "unknown error"}`);
    else if (run.status === "cancelled") toast.info("Research was cancelled");
    else if (run.stats?.stop_reason === "monthly_budget")
      toast.error("The Exa monthly budget is reached, so research did not run");
    else toast.success("Research notes saved");
  }, [run, client, companyId]);

  function research() {
    start.mutate(
      { kind: "research", payload: { company_id: companyId } },
      {
        onSuccess: (started) => setRunId(started.id),
        onError: (error) =>
          toast.error(
            isApiError(error) && error.status === 409
              ? "Research is already running for this project"
              : error.message,
          ),
      },
    );
  }

  return (
    <Button
      variant="outline"
      disabled={start.isPending || waiting || busy}
      onClick={research}
      title="One Exa agent run, about $0.10"
    >
      {waiting || busy ? "Researching…" : "Research this company"}
    </Button>
  );
}
