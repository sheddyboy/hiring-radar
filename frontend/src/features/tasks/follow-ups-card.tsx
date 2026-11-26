"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { when } from "@/features/history/format";
import type { OpportunityDetail } from "@/features/opportunities/api";
import { STATUS_LABELS } from "@/features/outreach/api";
import { MessageBody } from "@/features/outreach/message-body";
import {
  useAddCall,
  useDraftFollowUp,
  useMarkDone,
  useMarkOpportunity,
  useSkipTask,
  type Task,
} from "@/features/tasks/api";
import { closedLabel, draftFollowUpBlocker, dueLabel, taskLabel } from "@/features/tasks/format";
import { useMe } from "@/lib/auth";

function TaskRow({ task, o, writing }: { task: Task; o: OpportunityDetail; writing: boolean }) {
  const draft = useDraftFollowUp(task.id, o.project_id);
  const skip = useSkipTask(task.id);
  const done = useMarkDone(task.id);
  const email = o.follow_ups.find((m) => m.task_id === task.id);
  const closed = closedLabel(task);
  const blocker = draftFollowUpBlocker(task, o.tasks);
  const editable = !email || email.status === "draft" || email.status === "rejected";
  // The run is project-wide, so only a row that could be drafted shows it.
  const busy = (writing && !blocker) || draft.isPending;
  const onError = (error: Error) => toast.error(error.message);

  return (
    <li className="flex flex-col gap-3 rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{taskLabel(task)}</span>
        {email && <Badge variant="outline">{STATUS_LABELS[email.status]}</Badge>}
        <span
          className={
            task.status === "stopped" ? "text-amber-800 dark:text-amber-200" : "text-muted-foreground"
          }
        >
          {closed ?? dueLabel(task)}
        </span>
        {task.note && <span className="text-muted-foreground">· {task.note}</span>}
        {task.status === "open" && (
          <div className="ml-auto flex gap-2">
            {task.kind === "email" && editable && (
              <Button
                size="sm"
                variant={email ? "outline" : "default"}
                disabled={busy || Boolean(blocker)}
                title={blocker ?? "Writes the follow-up from what we hold, then checks every fact"}
                onClick={() => draft.mutate(undefined, { onError })}
              >
                {busy ? "Drafting…" : email ? "Draft again" : "Draft follow-up"}
              </Button>
            )}
            {task.kind === "call" && (
              <Button
                size="sm"
                disabled={done.isPending}
                onClick={() => done.mutate(undefined, { onError })}
              >
                Mark done
              </Button>
            )}
            <Button
              size="sm"
              variant="ghost"
              disabled={skip.isPending}
              onClick={() => skip.mutate(undefined, { onError })}
            >
              Skip
            </Button>
          </div>
        )}
      </div>
      {email && <MessageBody draft={email} o={o} />}
    </li>
  );
}

function AddCall({ o }: { o: OpportunityDetail }) {
  const add = useAddCall(o.id);
  const [open, setOpen] = useState(false);
  const [due, setDue] = useState("");
  const [note, setNote] = useState("");
  if (!open) {
    return (
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
        Add call task
      </Button>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Input
        type="date"
        aria-label="Call due on"
        className="w-40"
        value={due}
        onChange={(e) => setDue(e.target.value)}
      />
      <Input
        aria-label="Note for yourself"
        placeholder="Note for yourself (never sent)"
        className="w-64"
        maxLength={200}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <Button
        size="sm"
        disabled={!due || add.isPending}
        onClick={() =>
          add.mutate(
            { due_on: due, note: note.trim() || null },
            {
              onSuccess: () => {
                toast.success("Call task added");
                setOpen(false);
                setDue("");
                setNote("");
              },
              onError: (error) => toast.error(error.message),
            },
          )
        }
      >
        Add
      </Button>
      <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
        Cancel
      </Button>
    </div>
  );
}

// Two clicks, since it stops every follow-up and cannot be undone here.
function MarkButton({
  o,
  mark,
  label,
  done,
}: {
  o: OpportunityDetail;
  mark: "replied" | "unsubscribed";
  label: string;
  done: string;
}) {
  const action = useMarkOpportunity(o.id, mark);
  const [armed, setArmed] = useState(false);
  return (
    <Button
      size="sm"
      variant={armed ? "destructive" : "outline"}
      disabled={action.isPending}
      onBlur={() => setArmed(false)}
      onClick={() => {
        if (!armed) return setArmed(true);
        setArmed(false);
        action.mutate(undefined, {
          onSuccess: () => toast.success(done),
          onError: (error) => toast.error(error.message),
        });
      }}
    >
      {armed ? "Click again to confirm" : label}
    </Button>
  );
}

// Follow-ups after the first email (3 and 7 working days), calls a consultant
// adds, and the manual reply and unsubscribe marks that stop them. People
// features only. Replies are read in slice 34; until then a consultant marks them.
export function FollowUpsCard({ o, writing }: { o: OpportunityDetail; writing: boolean }) {
  const me = useMe(true);
  if (!me.data?.people_features || !o.draft) return null;
  const sent = o.draft.status === "sent";
  const unsubscribed = o.contact?.unsubscribed_at;

  return (
    <Card>
      <CardHeader>
        <CardTitle>Follow-ups</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {o.tasks.length === 0 && (
          <p className="text-muted-foreground">
            {sent
              ? "No follow-ups scheduled."
              : "Two follow-ups are scheduled when the first email is sent: at 3 and 7 working days. They stop by themselves on a reply, an unsubscribe, an exclusion, the role closing or the touch limit."}
          </p>
        )}
        {o.tasks.length > 0 && (
          <ul className="flex flex-col gap-2">
            {o.tasks.map((task) => (
              <TaskRow key={task.id} task={task} o={o} writing={writing} />
            ))}
          </ul>
        )}
        {(o.replied_at || unsubscribed) && (
          <p className="text-muted-foreground">
            {o.replied_at && `Replied on ${when(o.replied_at)}. `}
            {unsubscribed && `The contact unsubscribed on ${when(unsubscribed)}.`}
          </p>
        )}
        {sent && (
          <div className="flex flex-wrap items-center gap-2">
            <AddCall o={o} />
            {!o.replied_at && (
              <MarkButton o={o} mark="replied" label="Mark as replied" done="Marked as replied" />
            )}
            {o.contact && !unsubscribed && (
              <MarkButton
                o={o}
                mark="unsubscribed"
                label="Mark as unsubscribed"
                done="Marked as unsubscribed"
              />
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
