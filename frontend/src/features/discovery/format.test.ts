import { describe, expect, it } from "vitest";

import { checkLabel, previewRunPayload, strictnessNote } from "@/features/discovery/format";

describe("checkLabel", () => {
  it("names each tag and passes unknown ones through", () => {
    expect(checkLabel("hq")).toBe("Headquarters");
    expect(checkLabel("funding")).toBe("Funding");
    expect(checkLabel("new_tag")).toBe("new_tag");
  });
});

describe("strictnessNote", () => {
  it("warns when there are no criteria or many", () => {
    expect(strictnessNote(0)).toMatch(/query alone/);
    expect(strictnessNote(2)).toBeNull();
    expect(strictnessNote(5)).toMatch(/All 5 criteria must pass/);
  });
});

describe("previewRunPayload", () => {
  it("carries the target and the preview id", () => {
    expect(previewRunPayload(10, "abc")).toEqual({ target: 10, preview_id: "abc" });
  });
});
