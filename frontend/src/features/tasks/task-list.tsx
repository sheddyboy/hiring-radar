"use client";

import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { when } from "@/features/history/format";
import { STATUS_LABELS, type MessageStatus } from "@/features/outreach/api";
import type { TaskListItem } from "@/features/tasks/api";
import { closedLabel, dueLabel, isDue, taskLabel } from "@/features/tasks/format";

function Row({ item }: { item: TaskListItem }) {
  const about = item.vacancy_title ?? item.signal_summary ?? "News lead";
  const closed = closedLabel(item);
  const due = item.status === "open" && isDue(item);
  return (
    <li className="flex flex-wrap items-center gap-3 rounded-lg border p-4">
      <div className="flex flex-col gap-0.5">
        <span className="flex items-center gap-2 font-medium">
          {taskLabel(item)}
          {item.message_status && (
            <Badge variant="outline">{STATUS_LABELS[item.message_status as MessageStatus]}</Badge>
          )}
        </span>
        <span className="text-sm text-muted-foreground">
          <Link href={`/opportunities/${item.opportunity_id}`} className="hover:underline">
            {item.company_name}: {about}
          </Link>
          {item.contact_title && ` · ${item.contact_title}`}
          {item.note && ` · ${item.note}`}
        </span>
      </div>
      <div className="ml-auto flex items-center gap-2 text-sm">
        {closed ? (
          <span
            className={
              item.status === "stopped"
                ? "text-amber-800 dark:text-amber-200"
                : "text-muted-foreground"
            }
          >
            {closed}
            {item.stopped_at && ` · ${when(item.stopped_at)}`}
          </span>
        ) : (
          <Badge variant={due ? "default" : "outline"}>{dueLabel(item)}</Badge>
        )}
        <Link
          href={`/opportunities/${item.opportunity_id}`}
          className="text-sm underline underline-offset-4"
        >
          {due ? "Open to draft" : "Open"}
        </Link>
      </div>
    </li>
  );
}

// Tasks across the workspace; acting happens on the opportunity page.
export function TaskList({ items }: { items: TaskListItem[] }) {
  return (
    <ul className="flex flex-col gap-3">
      {items.map((item) => (
        <Row key={item.id} item={item} />
      ))}
    </ul>
  );
}
