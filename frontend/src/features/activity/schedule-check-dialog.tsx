"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { useCheckPreview, useScheduleCheck } from "@/features/activity/api";
import { checkSummary, dollars, previewLines } from "@/features/activity/format";

// "Run schedule check now": shows what would be queued and its Exa estimate
// first, so one click never starts paid runs unseen (25 Nov review, finding 8).
export function ScheduleCheckDialog() {
  const [open, setOpen] = useState(false);
  const preview = useCheckPreview(open);
  const check = useScheduleCheck();
  const data = preview.data;
  const lines = data ? previewLines(data) : [];
  const left = data ? Math.max(0, data.monthly_cap - data.month_spent) : 0;

  function confirm() {
    check.mutate(undefined, {
      onSuccess: (counts) => {
        setOpen(false);
        toast.success(checkSummary(counts));
      },
      onError: (error) => toast.error(error.message),
    });
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" size="sm" />}>
        Run schedule check now
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Run the schedule check?</DialogTitle>
          <DialogDescription>
            Queues every run that is due by its project&apos;s schedule. Discovery and news
            checks use Exa credits.
          </DialogDescription>
        </DialogHeader>
        {preview.isPending && <p className="text-sm text-muted-foreground">Checking what is due…</p>}
        {preview.isError && <p className="text-sm text-destructive">{preview.error.message}</p>}
        {data && lines.length === 0 && (
          <p className="text-sm">Nothing is due, so nothing would be queued.</p>
        )}
        {data && lines.length > 0 && (
          <div className="flex flex-col gap-3 text-sm">
            <p className="font-medium">This will queue:</p>
            <ul className="flex flex-col gap-2">
              {lines.map((line) => (
                <li key={line.label}>
                  <span className="font-medium">{line.label}</span>
                  <span className="text-muted-foreground"> · about {dollars(line.dollars)} of Exa</span>
                  <p className="text-xs text-muted-foreground">{line.projects.join(", ")}</p>
                </li>
              ))}
            </ul>
            <p>
              About <span className="font-medium">{dollars(data.exa_estimate)}</span> of Exa in all;{" "}
              {dollars(left)} of the {dollars(data.monthly_cap)} monthly cap is left. Runs stop
              at the cap.
            </p>
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          {data && data.runs_to_queue > 0 && (
            <Button onClick={confirm} disabled={check.isPending}>
              {check.isPending
                ? "Queueing…"
                : `Queue ${data.runs_to_queue} ${data.runs_to_queue === 1 ? "run" : "runs"}`}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
