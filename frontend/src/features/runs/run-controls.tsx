"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { previewRunPayload } from "@/features/discovery/format";
import { PreviewDialog } from "@/features/discovery/preview-dialog";
import { isActive, useStartRun, type Run } from "@/features/runs/api";
import { isApiError } from "@/lib/api";

type Props = {
  projectId: string;
  defaultTarget: number;
  runs: Run[];
  onStarted: (run: Run) => void;
};

export function RunControls({ projectId, defaultTarget, runs, onStarted }: Props) {
  const start = useStartRun(projectId);
  const [target, setTarget] = useState(String(defaultTarget));
  const busy = (kind: string) => runs.some((run) => run.kind === kind && isActive(run));

  function startRun(kind: string, payload?: Record<string, unknown>) {
    start.mutate(
      { kind, payload },
      {
        onSuccess: onStarted,
        onError: (error) =>
          toast.error(
            isApiError(error) && error.status === 409
              ? "A run of this kind is already running"
              : error.message,
          ),
      },
    );
  }

  const targetNumber = Number(target);
  const validTarget = Number.isInteger(targetNumber) && targetNumber > 0;
  const canDiscover = !start.isPending && !busy("discovery") && validTarget;

  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="run-target">Companies to find</Label>
        <Input
          id="run-target"
          type="number"
          min={1}
          className="w-28"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
        />
      </div>
      <Button
        disabled={!canDiscover}
        onClick={() => startRun("discovery", { target: targetNumber })}
      >
        {busy("discovery") ? "Discovery running…" : "Find companies"}
      </Button>
      <PreviewDialog
        projectId={projectId}
        target={targetNumber}
        canRun={canDiscover}
        onRun={(previewId) => startRun("discovery", previewRunPayload(targetNumber, previewId))}
      />
      <Button
        variant="outline"
        disabled={start.isPending || busy("refresh")}
        onClick={() => startRun("refresh")}
      >
        {busy("refresh") ? "Refresh running…" : "Refresh vacancies"}
      </Button>
      <Button
        variant="outline"
        disabled={start.isPending || busy("enrich")}
        onClick={() => startRun("enrich")}
      >
        {busy("enrich") ? "Filling details…" : "Fill company details"}
      </Button>
      <Button
        variant="outline"
        disabled={start.isPending || busy("signals")}
        onClick={() => startRun("signals")}
      >
        {busy("signals") ? "Checking news…" : "Check news"}
      </Button>
      <p className="basis-full text-xs text-muted-foreground">
        Discovery searches for new companies; refresh checks live roles at Monitoring and Priority
        companies; filling details looks up LinkedIn, size, funding and locations, each with a
        source; checking news looks for funding, expansion and leadership news at monitored companies
        not checked this week. Runs are processed by the worker.
      </p>
    </div>
  );
}
