"use client";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { isActive, KIND_LABELS, type Run } from "@/features/runs/api";
import { CancelRunButton } from "@/features/runs/cancel-run-button";
import { formatDuration, formatTime } from "@/features/runs/format";
import { RunStatus } from "@/features/runs/run-status";
import { cn } from "@/lib/utils";

type Props = { runs: Run[]; selectedId: string | null; onSelect: (id: string) => void };

export function RunsList({ runs, selectedId, onSelect }: Props) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Run</TableHead>
          <TableHead>Status</TableHead>
          <TableHead>Started</TableHead>
          <TableHead>Took</TableHead>
          <TableHead />
        </TableRow>
      </TableHeader>
      <TableBody>
        {runs.map((run) => (
          <TableRow
            key={run.id}
            onClick={() => onSelect(run.id)}
            className={cn("cursor-pointer", run.id === selectedId && "bg-muted")}
            aria-selected={run.id === selectedId}
          >
            <TableCell>
              <button type="button" className="text-left font-medium" onClick={() => onSelect(run.id)}>
                {KIND_LABELS[run.kind] ?? run.kind}
              </button>
            </TableCell>
            <TableCell>
              <RunStatus status={run.status} />
            </TableCell>
            <TableCell>{formatTime(run.created_at)}</TableCell>
            <TableCell>
              {run.status === "queued"
                ? "waiting…"
                : isActive(run)
                  ? "running…"
                  : formatDuration(run.started_at, run.finished_at)}
            </TableCell>
            <TableCell className="text-right">
              <CancelRunButton run={run} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
