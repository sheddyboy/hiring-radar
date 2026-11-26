"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { OpportunityDetail } from "@/features/opportunities/api";
import { STATUS_LABELS, useStartDraft } from "@/features/outreach/api";
import { draftBlocker } from "@/features/outreach/format";
import { MessageBody } from "@/features/outreach/message-body";
import { isApiError } from "@/lib/api";
import { useMe } from "@/lib/auth";

// The first email to the hiring manager, led by the picked candidate. People
// features only. A draft is written by the outreach_draft run, edited here,
// submitted, then approved (which sends it to the local inbox) or sent back.
export function DraftCard({ o, drafting }: { o: OpportunityDetail; drafting: boolean }) {
  const me = useMe(true);
  const start = useStartDraft(o.id, o.project_id);
  const [armed, setArmed] = useState(false);
  if (!me.data?.people_features) return null;

  const draft = o.draft;
  const editable = !draft || draft.status === "draft" || draft.status === "rejected";
  const blocker = draftBlocker(o);
  const busy = drafting || start.isPending;
  // Drafting again replaces the draft; ask twice when that loses an edit.
  const needsConfirm = Boolean(draft?.edited_at) && !armed;

  function write() {
    if (needsConfirm) {
      setArmed(true);
      return;
    }
    setArmed(false);
    start.mutate(undefined, {
      onError: (error) =>
        toast.error(
          isApiError(error) && error.status === 409 ? String(error.message) : error.message,
        ),
    });
  }

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          Outreach email
          {draft && <Badge variant="outline">{STATUS_LABELS[draft.status]}</Badge>}
        </CardTitle>
        {editable && (
          <Button
            size="sm"
            variant={draft ? (armed ? "destructive" : "outline") : "default"}
            disabled={busy || Boolean(blocker)}
            onClick={write}
            title={blocker ?? "Writes a first email from what we hold, then checks every fact"}
          >
            {busy
              ? "Drafting…"
              : armed
                ? "Replace my edits"
                : draft
                  ? "Draft again"
                  : "Draft email"}
          </Button>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {blocker && !draft && <p className="text-muted-foreground">{blocker}.</p>}
        {!draft && !blocker && (
          <p className="text-muted-foreground">
            {busy
              ? "Writing a first email from what we hold, then checking every fact…"
              : "Draft a first email to the hiring manager, led by the candidate. Nothing is sent without approval."}
          </p>
        )}
        {draft && <MessageBody draft={draft} o={o} />}
      </CardContent>
    </Card>
  );
}
