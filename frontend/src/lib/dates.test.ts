import { describe, expect, it } from "vitest";

import { formatClock, formatDate, formatDateTime } from "@/lib/dates";

describe("dates", () => {
  it("formats in UK style and UK time, whatever the browser", () => {
    // 09:20 UTC in November is 09:20 in London; in July it is 10:20.
    expect(formatDate("2026-11-25T09:20:00Z")).toBe("25 Nov 2026");
    expect(formatDateTime("2026-11-25T09:20:00Z")).toBe("25 Nov 2026, 09:20");
    expect(formatDateTime("2026-07-01T09:20:00Z")).toBe("1 Jul 2026, 10:20");
    expect(formatClock("2026-11-25T09:20:40Z")).toBe("09:20:40");
  });

  it("reads a plain date as that day, and leaves bad input as it was", () => {
    expect(formatDate("2026-01-31")).toBe("31 Jan 2026");
    expect(formatDate("not a date")).toBe("not a date");
  });
});
