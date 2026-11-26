"use client";

import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { MAILPIT_URL, useApproveDraft, useRejectDraft } from "@/features/outreach/api";

// Approve and send, or reject with a comment, for an email waiting for
// approval. The server rechecks everything and says why when it refuses.
export function ApprovalActions({ draftId }: { draftId: string }) {
  const approve = useApproveDraft(draftId);
  const reject = useRejectDraft(draftId);
  const [rejecting, setRejecting] = useState(false);
  const [comment, setComment] = useState("");
  const busy = approve.isPending || reject.isPending;

  function send() {
    approve.mutate(undefined, {
      onSuccess: (saved) =>
        saved.status === "sent"
          ? toast.success("Approved and sent to the local inbox", {
              action: { label: "Open inbox", onClick: () => window.open(MAILPIT_URL, "_blank") },
            })
          : toast.error(`Approved, but the send failed: ${saved.send_error ?? "unknown error"}`),
      onError: (error) => toast.error(error.message),
    });
  }

  function sendBack() {
    reject.mutate(comment.trim(), {
      onSuccess: () => {
        toast.success("Sent back to the author");
        setRejecting(false);
        setComment("");
      },
      onError: (error) => toast.error(error.message),
    });
  }

  if (rejecting) {
    return (
      <div className="flex flex-col gap-2">
        <Textarea
          rows={2}
          placeholder="What should change? The author sees this."
          value={comment}
          maxLength={500}
          onChange={(e) => setComment(e.target.value)}
          aria-label="Reason for rejecting"
        />
        <div className="flex gap-2">
          <Button
            size="sm"
            variant="destructive"
            disabled={busy || comment.trim().length < 2}
            onClick={sendBack}
          >
            {reject.isPending ? "Rejecting…" : "Reject"}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setRejecting(false)}>
            Cancel
          </Button>
        </div>
      </div>
    );
  }
  return (
    <div className="flex gap-2">
      <Button size="sm" disabled={busy} onClick={send}>
        {approve.isPending ? "Sending…" : "Approve and send"}
      </Button>
      <Button size="sm" variant="outline" disabled={busy} onClick={() => setRejecting(true)}>
        Reject
      </Button>
    </div>
  );
}
