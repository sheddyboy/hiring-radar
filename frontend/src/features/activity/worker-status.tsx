"use client";

import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { useScheduleCheck, type Activity } from "@/features/activity/api";
import { checkEvery, checkSummary, timeAgo } from "@/features/activity/format";
import { formatTime } from "@/features/runs/format";
import { cn } from "@/lib/utils";

type Props = {
  worker: Activity["worker"];
  lastSystemRunAt: string | null;
  checkSeconds: number;
  schedulesEnabled: boolean;
};

export function WorkerStatus({ worker, lastSystemRunAt, checkSeconds, schedulesEnabled }: Props) {
  const check = useScheduleCheck();

  function runCheck() {
    check.mutate(undefined, {
      onSuccess: (counts) => toast.success(checkSummary(counts)),
      onError: (error) => toast.error(error.message),
    });
  }

  return (
    <Card>
      <CardContent className="flex flex-col gap-2 text-sm">
        <div className="flex items-center gap-2">
          <span
            aria-hidden
            className={cn(
              "size-2.5 rounded-full",
              worker.online ? "bg-emerald-500" : "bg-destructive",
            )}
          />
          {worker.online ? (
            <span className="font-medium">
              Worker online
              {worker.last_seen_at && (
                <span className="font-normal text-muted-foreground">
                  {" "}
                  · last seen {timeAgo(worker.last_seen_at)}
                </span>
              )}
            </span>
          ) : (
            <span className="font-medium text-destructive">
              No worker running: queued runs will not start
            </span>
          )}
        </div>
        {!worker.online && (
          <p className="text-muted-foreground">
            Start one from backend/ with <code>uv run python -m app.worker</code>.
            {worker.last_seen_at && ` Last seen ${formatTime(worker.last_seen_at)}.`}
          </p>
        )}
        <p className="text-muted-foreground">
          {checkEvery(checkSeconds, schedulesEnabled)}{" "}
          {lastSystemRunAt
            ? `A scheduled run was last queued ${timeAgo(lastSystemRunAt)} (${formatTime(lastSystemRunAt)}).`
            : "No scheduled run has been queued yet."}
        </p>
        <div>
          <Button variant="outline" size="sm" onClick={runCheck} disabled={check.isPending}>
            {check.isPending ? "Checking…" : "Run schedule check now"}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
