"use client";

import { formatStat } from "@/features/runs/format";
import type { SseEvent } from "@/features/runs/sse";
import { useRunStream } from "@/features/runs/use-run-stream";
import { formatClock } from "@/lib/dates";

// The API sends each event's body as {message, data, created_at}.
type EventBody = { message?: string; data?: Record<string, unknown>; created_at?: string };

function body(event: SseEvent): EventBody {
  return typeof event.data === "object" && event.data !== null ? (event.data as EventBody) : {};
}

function Stats({ stats }: { stats: Record<string, unknown> }) {
  const entries = Object.entries(stats);
  if (entries.length === 0) return null;
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 rounded-md border p-3 text-sm">
      {entries.map(([key, value]) => (
        <div key={key} className="contents">
          <dt className="text-muted-foreground">{key.replaceAll("_", " ")}</dt>
          <dd className="break-all">{formatStat(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function RunLog({ runId, projectId }: { runId: string; projectId: string }) {
  const { events, ended, error } = useRunStream(runId, projectId);
  const last = events.at(-1);
  const finish = last && ["done", "failed", "cancelled"].includes(last.event ?? "") ? last : null;

  return (
    <div className="flex flex-col gap-3">
      <ol className="flex max-h-96 flex-col gap-1 overflow-y-auto rounded-md border p-3 font-mono text-xs">
        {events.length === 0 && !error && <li className="text-muted-foreground">Waiting for events…</li>}
        {events.map((event, index) => {
          const { message, created_at } = body(event);
          return (
            <li key={event.id ?? index} className={event.event === "failed" ? "text-destructive" : ""}>
              <span className="text-muted-foreground">
                {created_at ? formatClock(created_at) : ""}
              </span>{" "}
              {message ?? event.event}
            </li>
          );
        })}
        {!ended && !error && events.length > 0 && !finish && (
          <li className="animate-pulse text-muted-foreground">Running…</li>
        )}
      </ol>
      {error && <p className="text-sm text-destructive">{error}</p>}
      {finish?.event === "failed" && (
        <p className="text-sm text-destructive">{formatStat(body(finish).data?.error)}</p>
      )}
      {finish?.event === "cancelled" && (
        <p className="text-sm text-muted-foreground">Cancelled before a worker started it.</p>
      )}
      {finish?.event === "done" && <Stats stats={body(finish).data ?? {}} />}
    </div>
  );
}
