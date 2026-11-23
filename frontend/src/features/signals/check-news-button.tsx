"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { isActive, useRuns, useStartRun } from "@/features/runs/api";
import { signalsKey } from "@/features/signals/api";
import { isApiError } from "@/lib/api";

type Props = { projectId: string; companyId: string };

// Starts a 'signals' run for one company and reloads its signals when it ends.
export function CheckNewsButton({ projectId, companyId }: Props) {
  const client = useQueryClient();
  const start = useStartRun(projectId);
  const runs = useRuns(projectId);
  const [runId, setRunId] = useState<string | null>(null);
  const handled = useRef<string | null>(null);
  const run = runs.data?.find((r) => r.id === runId);
  // Waiting until our run shows up in the list and finishes.
  const waiting = run ? isActive(run) : runId !== null;
  const busy = runs.data?.some((r) => r.kind === "signals" && isActive(r)) ?? false;

  useEffect(() => {
    if (!run || isActive(run) || handled.current === run.id) return;
    handled.current = run.id;
    client.invalidateQueries({ queryKey: signalsKey(companyId) });
    client.invalidateQueries({ queryKey: ["company", companyId] });
    if (run.status === "failed") toast.error("Checking news failed");
    else if (run.status === "cancelled") toast.info("Checking news was cancelled");
    else {
      const found = Number(run.stats?.signals ?? 0);
      toast.success(found ? `Found ${found} new signals` : "No new signals");
    }
  }, [run, client, companyId]);

  function check() {
    start.mutate(
      { kind: "signals", payload: { company_ids: [companyId] } },
      {
        onSuccess: (started) => setRunId(started.id),
        onError: (error) =>
          toast.error(
            isApiError(error) && error.status === 409
              ? "News is already being checked for this project"
              : error.message,
          ),
      },
    );
  }

  return (
    <Button variant="outline" disabled={start.isPending || waiting || busy} onClick={check}>
      {waiting || busy ? "Checking news…" : "Check news"}
    </Button>
  );
}
