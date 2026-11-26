"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { when } from "@/features/history/format";
import type { OpportunityDetail } from "@/features/opportunities/api";
import { ApprovalActions } from "@/features/outreach/approval-actions";
import {
  MAILPIT_URL,
  useEditDraft,
  useRetrySend,
  useSubmitDraft,
  type Draft,
} from "@/features/outreach/api";
import { flagLine, submitBlocker } from "@/features/outreach/format";


function Flags({ draft }: { draft: Draft }) {
  if (draft.flags.length === 0) {
    return (
      <p className="text-xs text-muted-foreground">Every fact checked against what we hold.</p>
    );
  }
  return (
    <div
      role="alert"
      className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200"
    >
      <p className="font-medium">Check before sending</p>
      <ul className="mt-1 flex list-disc flex-col gap-0.5 pl-5">
        {draft.flags.map((flag) => (
          <li key={`${flag.reason}-${flag.text}`}>{flagLine(flag)}</li>
        ))}
      </ul>
    </div>
  );
}

function Facts({ draft }: { draft: Draft }) {
  return (
    <details className="text-xs text-muted-foreground">
      <summary className="cursor-pointer">
        What it was allowed to use ({draft.facts.length})
      </summary>
      <ul className="mt-1 flex flex-col gap-0.5">
        {draft.facts.map((fact) => (
          <li key={fact.id}>
            <span className="tabular-nums">{fact.id}</span> {fact.text}
          </li>
        ))}
      </ul>
    </details>
  );
}

// Keyed by the draft's id and last change, so a new or edited draft reloads it.
function Editor({ draft }: { draft: Draft }) {
  const edit = useEditDraft(draft.id);
  const [subject, setSubject] = useState(draft.subject);
  const [body, setBody] = useState(draft.body);
  const changed = subject !== draft.subject || body !== draft.body;

  function save() {
    edit.mutate(
      { subject, body },
      {
        onSuccess: (saved) =>
          toast.success(
            saved.flags.length === 0
              ? "Draft saved"
              : `Draft saved, ${saved.flags.length} to check`,
          ),
        onError: (error) => toast.error(error.message),
      },
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`subject-${draft.id}`}>Subject</Label>
        <Input id={`subject-${draft.id}`} value={subject} onChange={(e) => setSubject(e.target.value)} />
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`body-${draft.id}`}>Email</Label>
        <Textarea
          id={`body-${draft.id}`}
          rows={12}
          value={body}
          onChange={(e) => setBody(e.target.value)}
          className="font-sans leading-relaxed"
        />
      </div>
      <div className="flex items-center gap-2">
        <Button size="sm" disabled={!changed || edit.isPending} onClick={save}>
          {edit.isPending ? "Saving…" : "Save changes"}
        </Button>
        {changed && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setSubject(draft.subject);
              setBody(draft.body);
            }}
          >
            Discard
          </Button>
        )}
        {draft.edited_at && !changed && (
          <span className="text-xs text-muted-foreground">Edited by a consultant</span>
        )}
      </div>
    </div>
  );
}

function ReadOnly({ draft }: { draft: Draft }) {
  return (
    <div className="flex flex-col gap-1">
      <p className="font-medium">{draft.subject}</p>
      <pre className="whitespace-pre-wrap rounded-md bg-muted/40 p-3 font-sans leading-relaxed">
        {draft.body}
      </pre>
    </div>
  );
}

function SubmitBar({ draft, o }: { draft: Draft; o: OpportunityDetail }) {
  const submit = useSubmitDraft(draft.id);
  const blocker = submitBlocker(draft, o.contact_blocked);
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button
        size="sm"
        disabled={Boolean(blocker) || submit.isPending}
        title={blocker ?? "Sends it to the Outreach queue for approval"}
        onClick={() =>
          submit.mutate(undefined, {
            onSuccess: () => toast.success("Submitted for approval"),
            onError: (error) => toast.error(error.message),
          })
        }
      >
        {submit.isPending ? "Submitting…" : "Submit for approval"}
      </Button>
      <span className="text-xs text-muted-foreground">
        {blocker ??
          (o.contact ? "Saved changes go with it." : "Find a contact before it can be approved.")}
      </span>
    </div>
  );
}

function RetrySend({ draft }: { draft: Draft }) {
  const retry = useRetrySend(draft.id);
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center gap-3 rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2"
    >
      <span>Approved, but the send failed: {draft.send_error}</span>
      <Button
        size="sm"
        variant="outline"
        disabled={retry.isPending}
        onClick={() =>
          retry.mutate(undefined, {
            onSuccess: (saved) =>
              saved.status === "sent"
                ? toast.success("Sent to the local inbox")
                : toast.error(`Still failing: ${saved.send_error ?? "unknown error"}`),
            onError: (error) => toast.error(error.message),
          })
        }
      >
        {retry.isPending ? "Sending…" : "Retry send"}
      </Button>
    </div>
  );
}

// One email (a first email or a follow-up) in whatever state it is in: the
// editor and Submit while a draft or sent back, Approve or Reject while
// waiting, Retry send after a failed send, read-only once sent or stopped.
export function MessageBody({ draft, o }: { draft: Draft; o: OpportunityDetail }) {
  const editable = draft.status === "draft" || draft.status === "rejected";
  return (
    <>
        {draft.status === "rejected" && (
          <p className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200">
            Sent back: {draft.decision_comment}. Edit and save it, then submit again.
          </p>
        )}
        {editable && (
          <>
            <Flags draft={draft} />
            <Editor key={`${draft.id}-${draft.updated_at}`} draft={draft} />
            {draft.status === "draft" && <SubmitBar draft={draft} o={o} />}
          </>
        )}
        {draft.status === "pending" && (
          <>
            <p className="text-muted-foreground">
              Waiting for approval
              {draft.submitted_at ? ` since ${when(draft.submitted_at)}` : ""}.
              {!o.contact && " Find a contact above before approving: there is no one to send to."}
            </p>
            <ReadOnly draft={draft} />
            <ApprovalActions draftId={draft.id} />
          </>
        )}
        {draft.status === "approved" && (
          <>
            {draft.send_error && <RetrySend draft={draft} />}
            <ReadOnly draft={draft} />
          </>
        )}
        {draft.status === "sent" && (
          <>
            <p>
              Sent to{" "}
              {o.contact
                ? `${o.contact.full_name}, ${o.contact.job_title}`
                : "a contact since removed"}
              {draft.sent_at ? ` on ${when(draft.sent_at)}` : ""}.{" "}
              <a
                href={MAILPIT_URL}
                target="_blank"
                rel="noreferrer"
                className="underline underline-offset-4"
              >
                Open the local inbox
              </a>
            </p>
            <ReadOnly draft={draft} />
          </>
        )}
        {draft && <Facts draft={draft} />}
      {draft.status === "stopped" && (
        <>
          <p className="text-muted-foreground">Not sent: the follow-ups were stopped.</p>
          <ReadOnly draft={draft} />
        </>
      )}
    </>
  );
}
