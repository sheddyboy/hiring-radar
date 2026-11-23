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
import { useCancelQueued } from "@/features/activity/api";

// Admins only: cancels every queued run in the org after a confirm.
export function CancelAllQueued({ count }: { count: number }) {
  const [open, setOpen] = useState(false);
  const cancel = useCancelQueued();
  if (count === 0) return null;

  function confirm() {
    cancel.mutate(undefined, {
      onSuccess: ({ cancelled }) => {
        setOpen(false);
        toast.success(`Cancelled ${cancelled} queued ${cancelled === 1 ? "run" : "runs"}`);
      },
      onError: (error) => toast.error(error.message),
    });
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" size="sm" />}>
        Cancel all queued ({count})
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Cancel all queued runs?</DialogTitle>
          <DialogDescription>
            Every queued run in your organisation is cancelled. Running runs carry on. The
            schedule treats cancelled runs as done until each project&apos;s next slot.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>
            Keep them
          </Button>
          <Button variant="destructive" onClick={confirm} disabled={cancel.isPending}>
            {cancel.isPending ? "Cancelling…" : "Cancel all queued"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
