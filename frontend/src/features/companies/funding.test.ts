import { describe, expect, it } from "vitest";

import { fundingField, fundingText, monthYear, newerFundingNews } from "@/features/companies/funding";

describe("fundingText", () => {
  it("prefers the note, then the stage with its month, else nothing", () => {
    const stage = { funding_stage: "Series A", funding_date: "2025-07-21" };
    expect(fundingText({ ...stage, funding_note: "Series A, £13m" })).toBe("Series A, £13m");
    expect(fundingText(stage)).toBe("Series A, Jul 2025");
    expect(fundingText({ funding_stage: "Series A" })).toBe("Series A");
    expect(fundingText({})).toBeNull();
    expect(fundingField(stage)).toBe("funding_stage");
    expect(fundingField({ funding_note: "Seed" })).toBe("funding_note");
    expect(fundingField({})).toBeNull();
  });

  it("reads the month from the text", () => {
    expect(monthYear("2026-01-01")).toBe("Jan 2026");
    expect(monthYear("not a date")).toBeNull();
  });
});

describe("newerFundingNews", () => {
  const news = (kind: string, published_at: string) => ({ kind, published_at, summary: kind });

  it("picks the latest funding news after the stored date", () => {
    const signals = [
      news("funding", "2025-03-01T00:00:00Z"),
      news("funding", "2026-01-29T00:00:00Z"),
      news("funding", "2025-11-02T00:00:00Z"),
      news("product_launch", "2026-10-12T00:00:00Z"),
    ];
    expect(newerFundingNews(signals, "2025-07-21")?.published_at).toBe("2026-01-29T00:00:00Z");
    expect(newerFundingNews(signals, "2026-02-01")).toBeNull();
    // With no stored date, any funding news is newer.
    expect(newerFundingNews(signals, null)?.published_at).toBe("2026-01-29T00:00:00Z");
  });
});
