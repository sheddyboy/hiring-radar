import { describe, expect, it } from "vitest";

import { closedLabel, draftFollowUpBlocker, dueLabel, isDue, taskLabel } from "@/features/tasks/format";

const NOW = new Date(2026, 10, 25, 9); // Wednesday 25 Nov 2026, local

describe("taskLabel", () => {
  it("names follow-ups by step and calls as calls", () => {
    expect(taskLabel({ kind: "email", step: 1 })).toBe("Follow-up 1");
    expect(taskLabel({ kind: "call", step: null })).toBe("Call");
  });
});

describe("dueLabel", () => {
  it("counts calendar days from today", () => {
    expect(dueLabel({ due_on: "2026-11-25" }, NOW)).toBe("Due today");
    expect(dueLabel({ due_on: "2026-11-24" }, NOW)).toBe("Overdue by 1 day");
    expect(dueLabel({ due_on: "2026-11-30" }, NOW)).toBe("Due in 5 days");
    expect(dueLabel({ due_on: "2026-12-09" }, NOW)).toBe("Due 9 Dec");
    expect(isDue({ due_on: "2026-11-24" }, NOW)).toBe(true);
    expect(isDue({ due_on: "2026-11-26" }, NOW)).toBe(false);
  });
});

describe("closedLabel", () => {
  it("says why a task stopped", () => {
    expect(closedLabel({ status: "stopped", stop_detail: "They replied" })).toBe(
      "Stopped: They replied",
    );
    expect(closedLabel({ status: "open", stop_detail: null })).toBeNull();
  });
});

describe("draftFollowUpBlocker", () => {
  const one = { kind: "email" as const, step: 1, status: "open" as const, due_on: "2026-11-24" };
  const two = { kind: "email" as const, step: 2, status: "open" as const, due_on: "2026-11-25" };
  it("waits for the due date and the earlier step", () => {
    expect(draftFollowUpBlocker(one, [one, two], NOW)).toBeNull();
    expect(draftFollowUpBlocker(two, [one, two], NOW)).toBe(
      "Send or skip the earlier follow-up first",
    );
    expect(draftFollowUpBlocker(two, [{ ...one, status: "done" }, two], NOW)).toBeNull();
    expect(draftFollowUpBlocker({ ...one, due_on: "2026-11-27" }, [], NOW)).toBe("Due in 2 days");
  });
});
