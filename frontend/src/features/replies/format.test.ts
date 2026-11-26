import { describe, expect, it } from "vitest";

import type { Reply } from "@/features/replies/api";
import { effectsLine, isFresh, needsCheck, suggestedCall } from "@/features/replies/format";

function reply(over: Partial<Reply>): Reply {
  return {
    id: "r1",
    opportunity_id: "o1",
    body: "Could we talk Tuesday?",
    received_on: "2026-11-25",
    reply_class: "meeting",
    confidence: "high",
    reason: "They propose a call.",
    next_step: "Confirm the time.",
    return_on: null,
    referral_role: null,
    source: "llm",
    stage_before: "contacted",
    stage_after: "meeting",
    stopped_tasks: 2,
    paused_until: null,
    classified_at: "2026-11-25T10:00:00Z",
    created_at: "2026-11-25T10:00:00Z",
    ...over,
  };
}

describe("effectsLine", () => {
  it("says what the class changed", () => {
    expect(effectsLine(reply({}))).toBe("Moved to Meeting · follow-ups stopped");
    expect(
      effectsLine(
        reply({
          reply_class: "out_of_office",
          stage_after: "contacted",
          stopped_tasks: 0,
          paused_until: "2026-12-01",
        }),
      ),
    ).toBe("Follow-ups wait until Tue 1 Dec");
    expect(effectsLine(reply({ reply_class: "unsubscribe", stage_after: "lost", stopped_tasks: 1 }))).toBe(
      "Moved to Lost · follow-up stopped · no more emails to this contact",
    );
    expect(effectsLine(reply({ reply_class: null }))).toBeNull();
  });
});

describe("needsCheck", () => {
  it("flags unclassified and unsure answers, never a consultant's", () => {
    expect(needsCheck({ reply_class: null, confidence: null, source: null })).toBe(true);
    expect(needsCheck({ reply_class: "meeting", confidence: "low", source: "llm" })).toBe(true);
    expect(needsCheck({ reply_class: "meeting", confidence: "high", source: "llm" })).toBe(false);
    expect(needsCheck({ reply_class: "meeting", confidence: null, source: "consultant" })).toBe(
      false,
    );
  });
});

describe("suggestedCall", () => {
  const wednesday = new Date(2026, 10, 25);
  it("fills in a call from the class", () => {
    expect(suggestedCall({ reply_class: "meeting", referral_role: null }, wednesday)?.due_on).toBe(
      "2026-11-26",
    );
    expect(suggestedCall({ reply_class: "referral", referral_role: "Chair of the Board" }, wednesday)).toEqual(
      { due_on: "2026-12-02", note: "Reach the Chair of the Board" },
    );
    expect(suggestedCall({ reply_class: "not_now", referral_role: null }, wednesday)?.due_on).toBe(
      "2027-02-25",
    );
    expect(suggestedCall({ reply_class: "out_of_office", referral_role: null }, wednesday)).toBeNull();
  });
});

describe("isFresh", () => {
  it("treats a reply pasted in the last 90 seconds as being read", () => {
    const now = new Date("2026-11-25T10:01:00Z");
    expect(isFresh({ reply_class: null, created_at: "2026-11-25T10:00:00Z" }, now)).toBe(true);
    expect(isFresh({ reply_class: null, created_at: "2026-11-25T09:58:00Z" }, now)).toBe(false);
    expect(isFresh({ reply_class: "meeting", created_at: "2026-11-25T10:00:00Z" }, now)).toBe(false);
  });
});
