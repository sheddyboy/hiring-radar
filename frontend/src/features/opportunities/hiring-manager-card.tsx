"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useStartRun } from "@/features/runs/api";
import { useUpdateOpportunity, type OpportunityDetail } from "@/features/opportunities/api";
import { alternativesLabel, awaitingRole } from "@/features/opportunities/format";
import { HiringManagerSummary } from "@/features/opportunities/hiring-manager";

const MAX_ROLE = 60;

function EditRole({ o }: { o: OpportunityDetail }) {
  const update = useUpdateOpportunity(o.id, o.project_id);
  const [open, setOpen] = useState(false);
  const [role, setRole] = useState(o.hiring_manager_role ?? "");

  function change(next: boolean) {
    if (next) setRole(o.hiring_manager_role ?? "");
    setOpen(next);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    update.mutate(
      { hiring_manager_role: role.trim() },
      {
        onSuccess: () => {
          toast.success("Hiring manager saved");
          setOpen(false);
        },
        onError: (error) => toast.error(error.message),
      },
    );
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger render={<Button variant="outline" size="sm" />}>
        {o.hiring_manager_role ? "Correct" : "Set role"}
      </DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Likely hiring manager</DialogTitle>
            <DialogDescription>
              A job title only, such as CEO or Chair of the board. Never a name or contact details.
              Your role replaces the suggestion.
            </DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="hiring-manager-role">Job title</Label>
            <Input
              id="hiring-manager-role"
              value={role}
              maxLength={MAX_ROLE}
              onChange={(e) => setRole(e.target.value)}
              autoFocus
            />
          </div>
          <DialogFooter>
            <Button type="submit" disabled={update.isPending || role.trim() === ""}>
              {update.isPending ? "Saving…" : "Save"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function TryAgain({ projectId }: { projectId: string }) {
  const start = useStartRun(projectId);
  return (
    <Button
      variant="outline"
      size="sm"
      disabled={start.isPending}
      onClick={() =>
        start.mutate({ kind: "hiring_manager" }, { onError: (error) => toast.error(error.message) })
      }
    >
      Work it out
    </Button>
  );
}

// The suggested hiring manager with its reasoning and alternatives, and the
// consultant's correction.
export function HiringManagerCard({ o, working }: { o: OpportunityDetail; working: boolean }) {
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle>Likely hiring manager</CardTitle>
        <div className="flex gap-2">
          {awaitingRole(o) && !working && <TryAgain projectId={o.project_id} />}
          <EditRole o={o} />
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-2 text-sm">
        <HiringManagerSummary opportunity={o} working={working} />
        {o.hiring_manager_reason && <p>{o.hiring_manager_reason}</p>}
        {o.hiring_manager_alternatives.length > 0 && (
          <p className="text-muted-foreground">{alternativesLabel(o)}</p>
        )}
        <p className="text-xs text-muted-foreground">
          A role, not a person: who usually owns a hire like this at a company of this size and
          stage.
        </p>
      </CardContent>
    </Card>
  );
}
