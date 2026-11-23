"use client";

import { useHistory } from "@/features/history/api";
import { describeEntry, when } from "@/features/history/format";

export function HistoryList({ scope, id }: { scope: "projects" | "companies"; id: string }) {
  const history = useHistory(scope, id);
  if (history.isPending) return <p className="text-muted-foreground">Loading history…</p>;
  if (history.error) return <p className="text-destructive">{history.error.message}</p>;
  if (history.data.length === 0) {
    return <p className="text-sm text-muted-foreground">No changes recorded yet.</p>;
  }
  return (
    <ol className="flex flex-col gap-2 text-sm">
      {history.data.map((entry) => (
        <li key={entry.id} className="flex flex-wrap gap-x-2">
          <span className="text-muted-foreground tabular-nums">{when(entry.created_at)}</span>
          <span className="font-medium">{entry.actor_name ?? "System"}</span>
          <span>{describeEntry(entry)}</span>
        </li>
      ))}
    </ol>
  );
}
