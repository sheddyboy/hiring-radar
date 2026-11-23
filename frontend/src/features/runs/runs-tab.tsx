"use client";

import { useState } from "react";

import { isActive, KIND_LABELS, useRuns } from "@/features/runs/api";
import { RunControls } from "@/features/runs/run-controls";
import { RunLog } from "@/features/runs/run-log";
import { RunStatus } from "@/features/runs/run-status";
import { RunsList } from "@/features/runs/runs-list";

type Props = { projectId: string; defaultTarget: number; initialRunId?: string | null };

export function RunsTab({ projectId, defaultTarget, initialRunId = null }: Props) {
  const runs = useRuns(projectId);
  const [chosen, setChosen] = useState<string | null>(initialRunId);
  const list = runs.data ?? [];
  // Until a run is chosen, follow the newest active run, else the newest run.
  const selected =
    list.find((run) => run.id === chosen) ?? list.find(isActive) ?? list[0] ?? null;

  return (
    <div className="flex flex-col gap-6">
      <RunControls
        projectId={projectId}
        defaultTarget={defaultTarget}
        runs={list}
        onStarted={(run) => setChosen(run.id)}
      />
      {runs.isPending && <p className="text-muted-foreground">Loading runs…</p>}
      {runs.error && <p className="text-destructive">{runs.error.message}</p>}
      {runs.data?.length === 0 && <p className="text-muted-foreground">No runs yet.</p>}
      {selected && (
        <div className="grid gap-6 lg:grid-cols-2">
          <RunsList runs={list} selectedId={selected.id} onSelect={setChosen} />
          <div className="flex flex-col gap-3">
            <div className="flex items-center gap-2">
              <h3 className="font-medium">{KIND_LABELS[selected.kind] ?? selected.kind}</h3>
              <RunStatus status={selected.status} />
            </div>
            <RunLog key={selected.id} runId={selected.id} projectId={projectId} />
          </div>
        </div>
      )}
    </div>
  );
}
