import { describe, expect, it } from "vitest";

import {
  checkEvery,
  checkSummary,
  dollars,
  pausedLabel,
  previewLines,
  scheduleLabel,
  timeAgo,
} from "@/features/activity/format";

const NOW = new Date("2026-11-09T12:00:00Z");

describe("timeAgo", () => {
  it("counts seconds, minutes, hours and days", () => {
    expect(timeAgo("2026-11-09T11:59:50Z", NOW)).toBe("10s ago");
    expect(timeAgo("2026-11-09T11:45:00Z", NOW)).toBe("15m ago");
    expect(timeAgo("2026-11-09T02:00:00Z", NOW)).toBe("10h ago");
    expect(timeAgo("2026-11-05T12:00:00Z", NOW)).toBe("4d ago");
  });

  it("never goes negative when clocks drift", () => {
    expect(timeAgo("2026-11-09T12:00:05Z", NOW)).toBe("0s ago");
  });
});

describe("scheduleLabel", () => {
  const base = {
    frequency: "daily",
    run_time: "07:00",
    frequency_inherited: true,
    run_time_inherited: true,
    last_run_at: null,
    next_due_at: null,
  };

  it("names each state", () => {
    expect(scheduleLabel({ ...base, state: "manual" })).toBe("Manual only");
    expect(scheduleLabel({ ...base, state: "follows_projects" })).toBe("Follows its projects");
    expect(scheduleLabel({ ...base, state: "no_companies" })).toBe(
      "Waits for a monitored company",
    );
    expect(scheduleLabel({ ...base, state: "due" })).toBe("Due on the next schedule check");
  });

  it("shows the next due time when scheduled", () => {
    const label = scheduleLabel({ ...base, state: "scheduled", next_due_at: NOW.toISOString() });
    expect(label.startsWith("Next ")).toBe(true);
  });

  it("says what a paused item would do", () => {
    expect(pausedLabel({ ...base, state: "due" })).toContain("Run schedule check now");
    const later = pausedLabel({ ...base, state: "scheduled", next_due_at: NOW.toISOString() });
    expect(later.startsWith("would run ")).toBe(true);
  });
});

describe("checkSummary", () => {
  const none = { queued: 0, skipped: 0 };

  it("says nothing was due", () => {
    expect(
      checkSummary({ discovery: none, refresh: none, signals: none, company_refresh: none }),
    ).toBe("Nothing was due");
  });

  it("names what it queued", () => {
    expect(
      checkSummary({
        discovery: { queued: 1, skipped: 0 },
        refresh: { queued: 2, skipped: 0 },
        signals: none,
        company_refresh: none,
      }),
    ).toBe("Queued 2 refreshes and 1 discovery");
    expect(
      checkSummary({
        discovery: { queued: 1, skipped: 0 },
        refresh: { queued: 2, skipped: 0 },
        signals: { queued: 1, skipped: 0 },
        company_refresh: { queued: 1, skipped: 0 },
      }),
    ).toBe("Queued 2 refreshes, 1 discovery, 1 news check and 1 company refresh");
  });

  it("mentions due runs already active", () => {
    expect(
      checkSummary({
        discovery: { queued: 0, skipped: 1 },
        refresh: none,
        signals: { queued: 0, skipped: 1 },
        company_refresh: { queued: 0, skipped: 1 },
      }),
    ).toBe("Nothing new to queue (3 due runs are already queued or running)");
  });
});

describe("checkEvery", () => {
  it("reads the interval or says it is off", () => {
    expect(checkEvery(300)).toBe("A running worker checks schedules every 5 minutes.");
    expect(checkEvery(0)).toContain("off");
    expect(checkEvery(300, false)).toContain("no scheduled runs");
  });
});

describe("previewLines", () => {
  const item = (project_name: string, kind: string, exa_estimate: number, already_active = false) => ({
    project_id: project_name,
    project_name,
    kind: kind as "discovery",
    companies: null,
    already_active,
    exa_estimate,
  });

  it("groups the runs to queue by kind, with projects and the Exa estimate", () => {
    const preview = {
      items: [
        item("Fintech", "discovery", 1.4),
        item("Healthtech", "discovery", 1.4),
        item("Fintech", "refresh", 0.09),
        item("Climate", "discovery", 1.4, true),
      ],
      runs_to_queue: 3,
      exa_estimate: 2.89,
      month_spent: 6.52,
      monthly_cap: 15,
    };
    expect(previewLines(preview)).toEqual([
      { label: "2 discoveries", projects: ["Fintech", "Healthtech"], dollars: 2.8 },
      { label: "1 vacancy refresh", projects: ["Fintech"], dollars: 0.09 },
    ]);
    expect(dollars(2.8)).toBe("$2.80");
  });

  it("is empty when nothing is due", () => {
    expect(
      previewLines({ items: [], runs_to_queue: 0, exa_estimate: 0, month_spent: 0, monthly_cap: 15 }),
    ).toEqual([]);
  });
});
