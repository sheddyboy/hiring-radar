import { when } from "@/features/history/format";
import type { OpportunityEvent } from "@/features/opportunities/api";
import { describeEvent } from "@/features/opportunities/format";

// Everything that happened on the opportunity, oldest first.
export function OpportunityTimeline({ events }: { events: OpportunityEvent[] }) {
  if (events.length === 0) return <p className="text-muted-foreground">No history yet.</p>;
  return (
    <ol className="flex flex-col gap-1 text-sm">
      {events.map((event) => (
        <li key={event.id} className="flex flex-wrap gap-x-2">
          <span className="text-muted-foreground tabular-nums">{when(event.created_at)}</span>
          <span>{describeEvent(event)}</span>
          <span className="text-muted-foreground">· {event.actor_name ?? "Hiring Radar"}</span>
        </li>
      ))}
    </ol>
  );
}
