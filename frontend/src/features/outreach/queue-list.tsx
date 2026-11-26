"use client";

import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { timeAgo } from "@/features/activity/format";
import { when } from "@/features/history/format";
import { ApprovalActions } from "@/features/outreach/approval-actions";
import { MAILPIT_URL, messageLabel, type QueueItem } from "@/features/outreach/api";
import { flagLine } from "@/features/outreach/format";

function recipient(item: QueueItem): string {
  if (item.contact_name)
    return `${item.contact_name}, ${item.contact_title ?? ""}`.replace(/, $/, "");
  return item.status === "sent" ? "Contact removed" : "No contact yet";
}

function Item({ item }: { item: QueueItem }) {
  const [open, setOpen] = useState(item.status === "pending");
  const about = item.vacancy_title ?? item.signal_summary ?? "News lead";
  return (
    <li className="flex flex-col gap-3 rounded-lg border p-4">
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex flex-col gap-0.5">
          <span className="flex items-center gap-2 font-medium">
            {item.subject}
            {item.kind === "follow_up" && <Badge variant="secondary">{messageLabel(item)}</Badge>}
          </span>
          <span className="text-sm text-muted-foreground">
            <Link href={`/opportunities/${item.opportunity_id}`} className="hover:underline">
              {item.company_name}: {about}
            </Link>
            {" · To "}
            {recipient(item)}
          </span>
        </div>
        <div className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
          {item.status === "pending" && item.submitted_at && (
            <span>
              {item.submitted_by_name ?? "Someone"} submitted {timeAgo(item.submitted_at)}
            </span>
          )}
          {item.status === "sent" && item.sent_at && <span>Sent {when(item.sent_at)}</span>}
          {item.status === "rejected" && item.decided_at && (
            <span>
              Rejected by {item.decided_by_name ?? "someone"} {timeAgo(item.decided_at)}
            </span>
          )}
          <Button variant="ghost" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Hide" : "Read"}
          </Button>
        </div>
      </div>
      {open && (
        <>
          <pre className="whitespace-pre-wrap rounded-md bg-muted/40 p-3 font-sans text-sm leading-relaxed">
            {item.body}
          </pre>
          {item.flags.length > 0 && (
            <ul className="text-sm text-amber-800 dark:text-amber-200">
              {item.flags.map((f) => (
                <li key={`${f.reason}-${f.text}`}>{flagLine(f)}</li>
              ))}
            </ul>
          )}
          {item.status === "rejected" && item.decision_comment && (
            <p className="text-sm">
              <Badge variant="outline">Reason</Badge> {item.decision_comment}
            </p>
          )}
          {item.status === "pending" && <ApprovalActions draftId={item.id} />}
          {item.status === "sent" && (
            <a
              href={MAILPIT_URL}
              target="_blank"
              rel="noreferrer"
              className="text-sm underline underline-offset-4"
            >
              Open the local inbox
            </a>
          )}
        </>
      )}
    </li>
  );
}

export function QueueList({ items }: { items: QueueItem[] }) {
  return (
    <ul className="flex flex-col gap-3">
      {items.map((item) => (
        <Item key={item.id} item={item} />
      ))}
    </ul>
  );
}
