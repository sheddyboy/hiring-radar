import { describe, expect, it } from "vitest";

import { parseSse } from "./sse";

const progress = 'id: 7\nevent: progress\ndata: {"message":"Searching","data":{"n":2}}\n\n';

describe("parseSse", () => {
  it("parses a complete event", () => {
    const { events, rest } = parseSse(progress);
    expect(events).toEqual([
      { id: 7, event: "progress", data: { message: "Searching", data: { n: 2 } } },
    ]);
    expect(rest).toBe("");
  });

  it("keeps a partial event for the next chunk", () => {
    const first = parseSse(progress.slice(0, 20));
    expect(first.events).toEqual([]);
    const second = parseSse(first.rest + progress.slice(20));
    expect(second.events).toHaveLength(1);
    expect(second.events[0].id).toBe(7);
  });

  it("parses several events in one chunk", () => {
    const done = 'id: 8\nevent: done\ndata: {"message":"Run finished"}\n\n';
    const { events } = parseSse(progress + done);
    expect(events.map((event) => event.event)).toEqual(["progress", "done"]);
  });

  it("skips keepalive comments", () => {
    const { events, rest } = parseSse(": keepalive\n\n" + progress);
    expect(events).toHaveLength(1);
    expect(rest).toBe("");
  });

  it("ignores a block with an id but no data", () => {
    expect(parseSse("id: 9\n\n").events).toEqual([]);
  });

  it("accepts CRLF line endings and joins multi-line data", () => {
    const { events } = parseSse("event: note\r\ndata: line one\r\ndata: line two\r\n\r\n");
    expect(events).toEqual([{ id: null, event: "note", data: "line one\nline two" }]);
  });
});
