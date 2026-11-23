import { describe, expect, it } from "vitest";

import { leadershipLine, noteDate } from "@/features/research/format";

describe("noteDate", () => {
  it("keeps whole and partial ISO dates and drops the rest", () => {
    expect(noteDate("2026-03-10")).toBe("2026-03-10");
    expect(noteDate("2026-03")).toBe("2026-03");
    expect(noteDate("last spring")).toBeNull();
    expect(noteDate(null)).toBeNull();
  });
});

describe("leadershipLine", () => {
  it("reads as a sentence by role and passes unknown changes through", () => {
    expect(leadershipLine({ role: "CFO", change: "joined" })).toBe("New CFO joined");
    expect(leadershipLine({ role: "VP Sales", change: "Left" })).toBe("VP Sales left");
    expect(leadershipLine({ role: "COO", change: "promoted" })).toBe("Promoted to COO");
    expect(leadershipLine({ role: "CTO", change: "returned" })).toBe("CTO: returned");
  });
});
