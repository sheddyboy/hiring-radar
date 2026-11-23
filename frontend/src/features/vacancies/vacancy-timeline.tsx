"use client";

import { describeChanges, when } from "@/features/history/format";
import { useVacancyEvents, type VacancyEvent } from "@/features/vacancies/api";

type Changes = Record<string, { old: unknown; new: unknown }>;

// Refresh events carry {changes: {field: {old, new}}}; consultant edits carry
// {before, after}. Both read as "title from A to B".
function fromRefresh(changes: Changes | undefined): string {
  if (!changes) return "";
  const before = Object.fromEntries(Object.entries(changes).map(([k, v]) => [k, v.old]));
  const after = Object.fromEntries(Object.entries(changes).map(([k, v]) => [k, v.new]));
  return describeChanges(before, after);
}

function describe(event: VacancyEvent): string {
  const data = event.data as Record<string, unknown>;
  switch (event.kind) {
    case "first_seen":
      if (data.source === "manual") return "Added by hand";
      return data.by === "search" ? "First found by search" : "First seen in the source";
    case "verified":
      return "Confirmed live by the source";
    case "changed": {
      // Dedupe (slice 19) records which role a search role repeats.
      if ("duplicate_of_id" in data) {
        const title = (data.changes as Changes).duplicate_of?.new;
        return title ? `Marked as a repeat of "${String(title)}"` : "No longer a repeat of another role";
      }
      return `Changed in the source: ${fromRefresh(data.changes as Changes)}`;
    }
    case "closed":
      return "No longer listed; marked closed";
    case "reopened": {
      const changes = fromRefresh(data.changes as Changes);
      return `Listed again${changes ? `: ${changes}` : ""}`;
    }
    case "edited": {
      const changes = describeChanges(
        data.before as Record<string, unknown>,
        data.after as Record<string, unknown>,
      );
      return `Edited: ${changes || "no visible change"}`;
    }
    default:
      return event.kind.replaceAll("_", " ");
  }
}

export function VacancyTimeline({ vacancyId }: { vacancyId: string }) {
  const events = useVacancyEvents(vacancyId);
  if (events.isPending) return <p className="text-muted-foreground">Loading history…</p>;
  if (events.error) return <p className="text-destructive">{events.error.message}</p>;
  if (events.data.length === 0) return <p className="text-muted-foreground">No history yet.</p>;
  return (
    <ol className="flex flex-col gap-1">
      {events.data.map((event) => (
        <li key={event.id} className="flex flex-wrap gap-x-2">
          <span className="text-muted-foreground tabular-nums">{when(event.created_at)}</span>
          <span className="font-medium">{event.actor_name ?? "System"}</span>
          <span>{describe(event)}</span>
        </li>
      ))}
    </ol>
  );
}
