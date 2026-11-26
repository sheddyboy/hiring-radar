import { describe, expect, it } from "vitest";

import { hiddenNote, siteOf, sourceLabel } from "@/features/vacancies/format";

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

describe("hiddenNote", () => {
  it("tells roles ruled out by filters from low scores", () => {
    expect(hiddenNote({ ruled_out: 106, below_threshold: 4, min_score: 50 })).toBe(
      "106 roles ruled out by the project's filters and 4 roles scored below 50 are hidden. Tick “Include low scores” to see them.",
    );
    expect(hiddenNote({ ruled_out: 0, below_threshold: 1, min_score: 50 })).toBe(
      "1 role scored below 50 is hidden. Tick “Include low scores” to see them.",
    );
    expect(hiddenNote({ ruled_out: 3, below_threshold: 0, min_score: 50 })).toBe(
      "3 roles ruled out by the project's filters are hidden. Tick “Include low scores” to see them.",
    );
    expect(hiddenNote({ ruled_out: 0, below_threshold: 0, min_score: 50 })).toBeNull();
  });
});
