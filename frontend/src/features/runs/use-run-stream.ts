"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { streamRunEvents, type SseEvent } from "@/features/runs/sse";
import { isApiError } from "@/lib/api";

const MAX_RETRIES = 3;

export type RunStream = {
  events: SseEvent[];
  ended: boolean;
  error: string | null;
};

function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => clearTimeout(timer), { once: true });
  });
}

// Streams one run's events. Mount it with key={runId} so another run starts
// from empty state. A finished run replays every event, then the stream ends.
export function useRunStream(runId: string, projectId: string): RunStream {
  const client = useQueryClient();
  const [events, setEvents] = useState<SseEvent[]>([]);
  const [ended, setEnded] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let lastId: number | null = null;

    async function follow() {
      for (let attempt = 0; attempt <= MAX_RETRIES; attempt++) {
        try {
          await streamRunEvents(runId, {
            lastEventId: lastId,
            signal: controller.signal,
            onEvent: (event) => {
              if (event.id !== null) lastId = event.id;
              setEvents((prev) => [...prev, event]);
            },
          });
          // The server only closes the stream once the run has finished.
          break;
        } catch (err) {
          if (controller.signal.aborted) return;
          if ((isApiError(err) && err.status < 500) || attempt === MAX_RETRIES) {
            setError(err instanceof Error ? err.message : "Lost the event stream");
            return;
          }
          // Dropped connection: resume after the last event seen.
          await wait(1000 * (attempt + 1), controller.signal);
        }
      }
      if (controller.signal.aborted) return;
      setEnded(true);
      client.invalidateQueries({ queryKey: ["runs", projectId] });
      client.invalidateQueries({ queryKey: ["companies", projectId] });
      client.invalidateQueries({ queryKey: ["vacancies", projectId] });
    }

    follow();
    return () => controller.abort();
  }, [runId, projectId, client]);

  return { events, ended, error };
}
