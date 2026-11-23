"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { isActive, useRuns, useStartRun } from "@/features/runs/api";
import { isApiError } from "@/lib/api";

type Props = { projectId: string; companyId: string };

// Starts an 'enrich' run for one company and reloads the company when it ends.
export function FillDetailsButton({ projectId, companyId }: Props) {
  const client = useQueryClient();
  const start = useStartRun(projectId);
  const runs = useRuns(projectId);
  const [runId, setRunId] = useState<string | null>(null);
  const handled = useRef<string | null>(null);
  const run = runs.data?.find((r) => r.id === runId);
  // Waiting until our run shows up in the list and finishes.
  const waiting = run ? isActive(run) : runId !== null;
  const enrichBusy = runs.data?.some((r) => r.kind === "enrich" && isActive(r)) ?? false;

  useEffect(() => {
    if (!run || isActive(run) || handled.current === run.id) return;
    handled.current = run.id;
    client.invalidateQueries({ queryKey: ["company", companyId] });
    if (run.status === "failed") toast.error("Filling details failed");
    else if (run.status === "cancelled") toast.info("Filling details was cancelled");
    else toast.success("Company details updated");
  }, [run, client, companyId]);

  function fill() {
    start.mutate(
      { kind: "enrich", payload: { company_ids: [companyId] } },
      {
        onSuccess: (started) => setRunId(started.id),
        onError: (error) =>
          toast.error(
            isApiError(error) && error.status === 409
              ? "Details are already being filled for this project"
              : error.message,
          ),
      },
    );
  }

  return (
    <Button variant="outline" disabled={start.isPending || waiting || enrichBusy} onClick={fill}>
      {waiting || enrichBusy ? "Filling details…" : "Fill details"}
    </Button>
  );
}
