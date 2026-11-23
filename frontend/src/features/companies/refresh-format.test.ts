import { describe, expect, it } from "vitest";

import { lastChecked, refreshStatus } from "@/features/companies/refresh-format";

describe("refreshStatus", () => {
  it("says when a company follows its projects or is not monitored", () => {
    expect(refreshStatus({ refresh_state: "follows_projects", next_refresh_at: null })).toBe(
      "Refreshed with its projects, on their schedules.",
    );
    expect(refreshStatus({ refresh_state: "not_monitored", next_refresh_at: null })).toContain(
      "no active project monitors it",
    );
  });

  it("says when it is due or next scheduled", () => {
    expect(refreshStatus({ refresh_state: "due", next_refresh_at: null })).toBe(
      "Due on the next schedule check.",
    );
    expect(
      refreshStatus({ refresh_state: "scheduled", next_refresh_at: "2026-11-09T13:00:00Z" }),
    ).toMatch(/^Next refresh /);
  });
});

describe("lastChecked", () => {
  it("says how long ago, or that it never was", () => {
    const now = new Date("2026-11-09T12:00:00Z");
    expect(lastChecked("2026-11-09T10:00:00Z", now)).toBe("Last checked 2h ago");
    expect(lastChecked(null, now)).toBe("Not checked yet");
  });
});
