import { describe, expect, it } from "vitest";

import { draftBlocker, flagLine, submitBlocker } from "@/features/outreach/format";

describe("flagLine", () => {
  it("names the reason, then the text", () => {
    expect(flagLine({ text: "£45m", reason: "not_in_facts" })).toBe("Not in what we hold: £45m");
    expect(flagLine({ text: "07700 900123", reason: "contact_details" })).toBe(
      "Contact details: 07700 900123",
    );
  });
});

describe("draftBlocker", () => {
  it("says why drafting is off", () => {
    expect(draftBlocker({ candidate: null, contact_blocked: null })).toBe(
      "Pick a candidate to lead with first",
    );
    expect(draftBlocker({ candidate: {}, contact_blocked: "This company is restricted" })).toBe(
      "This company is restricted",
    );
    expect(draftBlocker({ candidate: {}, contact_blocked: null })).toBeNull();
  });
});

describe("submitBlocker", () => {
  it("blocks flagged drafts and blocked companies", () => {
    expect(submitBlocker({ flags: [] })).toBeNull();
    expect(submitBlocker({ flags: [{}] })).toBe("Fix or remove the flagged items first");
    expect(submitBlocker({ flags: [] }, "This company is restricted")).toBe(
      "This company is restricted",
    );
  });
});
