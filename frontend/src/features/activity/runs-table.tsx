import Link from "next/link";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { runHref, type ActivityRun } from "@/features/activity/api";
import { timeAgo } from "@/features/activity/format";
import { KIND_LABELS } from "@/features/runs/api";
import { CancelRunButton } from "@/features/runs/cancel-run-button";
import { formatDuration, formatTime } from "@/features/runs/format";
import { RunStatus } from "@/features/runs/run-status";

// Queued and running runs, or recent failures with their error.
export function RunsTable({ runs, failures }: { runs: ActivityRun[]; failures?: boolean }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Project</TableHead>
          <TableHead>Run</TableHead>
          <TableHead>Status</TableHead>
          <TableHead>Queued</TableHead>
          <TableHead>{failures ? "Error" : "Started"}</TableHead>
          {!failures && <TableHead />}
        </TableRow>
      </TableHeader>
      <TableBody>
        {runs.map((run) => (
          <TableRow key={run.id}>
            <TableCell className="font-medium">
              <Link href={runHref(run)} className="hover:underline">
                {run.project_name}
              </Link>
            </TableCell>
            <TableCell>
              {KIND_LABELS[run.kind] ?? run.kind}
              {!run.created_by && <span className="text-muted-foreground"> · scheduled</span>}
            </TableCell>
            <TableCell>
              <RunStatus status={run.status} />
            </TableCell>
            <TableCell title={formatTime(run.created_at)}>{timeAgo(run.created_at)}</TableCell>
            <TableCell className={failures ? "max-w-sm truncate" : undefined} title={run.error ?? undefined}>
              {failures
                ? (run.error ?? "-")
                : run.started_at
                  ? `${timeAgo(run.started_at)} (waited ${formatDuration(run.created_at, run.started_at)})`
                  : "Waiting for a worker"}
            </TableCell>
            {!failures && (
              <TableCell className="text-right">
                <CancelRunButton run={run} />
              </TableCell>
            )}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
