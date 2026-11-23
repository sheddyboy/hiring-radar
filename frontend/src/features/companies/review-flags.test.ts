import { describe, expect, it } from "vitest";

import type { ProjectCompany } from "@/features/companies/api";
import { flagLabel, flagValues, needsReview } from "@/features/companies/review-flags";

const flag = {
  code: "funding_stage_conflict",
  detail: "Exa's funding check passed, but its funding stage is Private equity backed",
  values: { exa_check: "Series B in 2025", funding_stage: "Private equity backed", exa_item_id: "witem_1" },
  source_urls: ["https://example.com/news"],
};

function company(status: ProjectCompany["status"], flags = [flag]): ProjectCompany {
  return { status, review_flags: flags } as unknown as ProjectCompany;
}

describe("needsReview", () => {
  it("asks for review while a flagged company is untriaged", () => {
    expect(needsReview(company("new"))).toBe(true);
    expect(needsReview(company("researching"))).toBe(true);
  });

  it("stops once the company is triaged or has no flags", () => {
    expect(needsReview(company("monitoring"))).toBe(false);
    expect(needsReview(company("excluded"))).toBe(false);
    expect(needsReview(company("new", []))).toBe(false);
  });
});

describe("flagLabel", () => {
  it("names known flags and unclear checks", () => {
    expect(flagLabel("funding_stage_conflict")).toBe("Funding stage disputed");
    expect(flagLabel("unclear_hq")).toBe("Exa could not tell");
    expect(flagLabel("something_new")).toBe("something new");
  });
});

describe("flagValues", () => {
  it("labels both sides and hides internal ids", () => {
    expect(flagValues(flag)).toEqual([
      { label: "Exa's check", value: "Series B in 2025" },
      { label: "Funding stage", value: "Private equity backed" },
    ]);
  });

  it("joins lists", () => {
    const sizes = { ...flag, values: { company_sizes: ["50-500", "500+"] } };
    expect(flagValues(sizes)).toEqual([{ label: "Project sizes", value: "50-500, 500+" }]);
  });
});
