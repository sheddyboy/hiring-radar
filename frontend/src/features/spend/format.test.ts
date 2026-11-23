import { describe, expect, it } from "vitest";

import { capShare, capTone, dollars, parseCap, spendKindLabel } from "@/features/spend/format";

describe("dollars", () => {
  it("shows cents from a dollar and finer below", () => {
    expect(dollars(14.2)).toBe("$14.20");
    expect(dollars(0)).toBe("$0.00");
    expect(dollars(0.005)).toBe("$0.005");
  });
});

describe("capShare and capTone", () => {
  it("measures spend against the cap", () => {
    expect(capShare(7.5, 15)).toBe(50);
    expect(capTone(7.5, 15)).toBe("ok");
    expect(capTone(12, 15)).toBe("near");
    expect(capTone(16, 15)).toBe("over");
    expect(capShare(16, 15)).toBe(100);
  });

  it("treats a zero cap as used up", () => {
    expect(capShare(0, 0)).toBe(100);
    expect(capTone(0, 0)).toBe("over");
  });
});

describe("parseCap", () => {
  it("reads dollars, blank as the default", () => {
    expect(parseCap("")).toBeNull();
    expect(parseCap(" 5 ")).toBe(5);
    expect(parseCap("7.499")).toBe(7.5);
    expect(parseCap("0")).toBe(0);
  });

  it("rejects what the API would", () => {
    expect(parseCap("-1")).toBe("invalid");
    expect(parseCap("lots")).toBe("invalid");
    expect(parseCap("20000")).toBe("invalid");
  });
});

describe("spendKindLabel", () => {
  it("names known kinds and passes unknown ones through", () => {
    expect(spendKindLabel("webset_search")).toBe("Discovery");
    expect(spendKindLabel("new_kind")).toBe("new_kind");
  });
});
