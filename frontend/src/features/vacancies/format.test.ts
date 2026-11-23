import { describe, expect, it } from "vitest";

import { siteOf, sourceLabel } from "@/features/vacancies/format";

describe("sourceLabel", () => {
  it("names ATS sources the way the ATS form does", () => {
    expect(sourceLabel("teamtailor")).toBe("From Teamtailor");
    expect(sourceLabel("greenhouse")).toBe("From Greenhouse");
  });

  it("describes the careers page and hand-added roles", () => {
    expect(sourceLabel("careers_page")).toBe("From the careers page");
    expect(sourceLabel("manual")).toBe("Added by hand");
  });

  it("falls back to the raw source for one it doesn't know", () => {
    expect(sourceLabel("recruitee")).toBe("From recruitee");
  });
});

describe("search roles", () => {
  it("says where a search role was found", () => {
    expect(sourceLabel("search")).toBe("Found by search");
    expect(siteOf("https://www.builtin.com/job/chief-staff/12092233")).toBe("builtin.com");
    expect(siteOf("not a url")).toBeNull();
  });
});
