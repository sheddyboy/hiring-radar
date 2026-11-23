import { apiUrl, authHeaders, errorFrom } from "@/lib/api";

export type SseEvent = {
  id: number | null;
  event: string;
  data: unknown;
};

function parseBlock(block: string): SseEvent | null {
  let id: number | null = null;
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line === "" || line.startsWith(":")) continue; // comments are keepalives
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
    if (field === "id") id = Number.isFinite(Number(value)) && value !== "" ? Number(value) : null;
    else if (field === "event") event = value;
    else if (field === "data") data.push(value);
  }
  if (data.length === 0) return null;
  const text = data.join("\n");
  try {
    return { id, event, data: JSON.parse(text) };
  } catch {
    return { id, event, data: text };
  }
}

// Splits a text buffer into complete events. Whatever follows the last blank
// line is an event still arriving, returned as `rest` for the next chunk.
export function parseSse(buffer: string): { events: SseEvent[]; rest: string } {
  const normalised = buffer.replace(/\r\n?/g, "\n");
  const blocks = normalised.split("\n\n");
  const rest = blocks.pop() ?? "";
  const events = blocks.map(parseBlock).filter((event): event is SseEvent => event !== null);
  return { events, rest };
}

type StreamOptions = {
  lastEventId: number | null;
  onEvent: (event: SseEvent) => void;
  signal: AbortSignal;
};

// Reads a run's events with fetch, so the token goes in a header: EventSource
// can't send one, and tokens never go in URLs. Resolves when the server closes
// the stream, which it does once the run has finished.
export async function streamRunEvents(runId: string, options: StreamOptions): Promise<void> {
  const headers = await authHeaders({ Accept: "text/event-stream" });
  if (options.lastEventId !== null) headers.set("Last-Event-ID", String(options.lastEventId));
  const resp = await fetch(apiUrl(`/runs/${runId}/events`), { headers, signal: options.signal });
  if (!resp.ok) throw await errorFrom(resp);
  if (!resp.body) throw new Error("No event stream in the response");

  const reader = resp.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) return;
    const parsed = parseSse(buffer + value);
    buffer = parsed.rest;
    parsed.events.forEach(options.onEvent);
  }
}
