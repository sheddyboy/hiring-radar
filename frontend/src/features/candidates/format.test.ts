import { describe, expect, it } from "vitest";

import { splitLines, splitList } from "@/features/candidates/format";

describe("form lists", () => {
  it("split on commas or lines and drop blanks", () => {
    expect(splitList(" Fintech, Payments ,, ")).toEqual(["Fintech", "Payments"]);
    expect(splitLines("Led a Series C\n\n  Built the team \n")).toEqual([
      "Led a Series C",
      "Built the team",
    ]);
  });
});
