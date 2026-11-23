import { describe, expect, it } from "vitest";

import type { OrgSchedule } from "@/features/settings/api";
import { describeSchedule, effectiveSchedule, scheduleText } from "@/features/settings/format";

const ORG: OrgSchedule = {
  discovery_frequency: "daily",
  refresh_frequency: "every_4_hours",
  run_time: "07:00",
  weekly_day: 0,
  updated_by: null,
  updated_at: null,
  schedules_enabled: true,
};

const ON_DEFAULTS = { search_frequency: "default", refresh_frequency: "default", run_time: "default" };

describe("describeSchedule", () => {
  it("reads each frequency", () => {
    expect(describeSchedule("daily", "07:00", 0)).toBe("Daily at 07:00");
    expect(describeSchedule("weekly", "09:30", 2)).toBe("Weekly on Wednesday at 09:30");
    expect(describeSchedule("every_4_hours", "07:00", 0)).toBe("Every 4 hours from 07:00");
    expect(describeSchedule("every_12_hours", "06:00", 0)).toBe("Every 12 hours from 06:00");
    expect(describeSchedule("manual", "07:00", 0)).toBe("Manual only");
  });
});

describe("effectiveSchedule", () => {
  it("uses the org's settings for default values", () => {
    expect(effectiveSchedule(ON_DEFAULTS, ORG)).toEqual({
      discovery: "Daily at 07:00",
      refresh: "Every 4 hours from 07:00",
    });
  });

  it("uses the project's own values where set", () => {
    const own = { search_frequency: "weekly", refresh_frequency: "manual", run_time: "06:15" };
    expect(effectiveSchedule(own, ORG)).toEqual({
      discovery: "Weekly on Monday at 06:15",
      refresh: "Manual only",
    });
  });
});

describe("scheduleText", () => {
  it("joins both kinds and waits for the org settings", () => {
    expect(scheduleText(ON_DEFAULTS, ORG)).toBe(
      "Discovery: daily at 07:00 · Vacancy refresh: every 4 hours from 07:00",
    );
    expect(scheduleText(ON_DEFAULTS, undefined)).toBe("Schedule loading…");
  });
});
