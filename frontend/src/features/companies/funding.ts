// One way to show a company's funding, on the company and opportunity pages
// (25 Nov review, finding 5). Discovery stores a stage and date with no note,
// enrichment a note; showing the note alone left discovered companies as
// "Not found" while the opportunity page showed their stage.

export type FundingFields = {
  funding_note?: string | null;
  funding_stage?: string | null;
  funding_date?: string | null;
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// "2025-07-21" -> "Jul 2025", read from the text so no timezone shifts it.
export function monthYear(isoDate: string): string | null {
  const match = /^(\d{4})-(\d{2})/.exec(isoDate);
  if (!match) return null;
  const month = MONTHS[Number(match[2]) - 1];
  return month ? `${month} ${match[1]}` : null;
}

// The note when there is one, else the stage with its month, else null.
export function fundingText(c: FundingFields): string | null {
  if (c.funding_note) return c.funding_note;
  if (!c.funding_stage) return null;
  const month = c.funding_date ? monthYear(c.funding_date) : null;
  return month ? `${c.funding_stage}, ${month}` : c.funding_stage;
}

// Which stored field fundingText used, for its source link.
export function fundingField(c: FundingFields): "funding_note" | "funding_stage" | null {
  if (c.funding_note) return "funding_note";
  return c.funding_stage ? "funding_stage" : null;
}

// The latest funding news newer than the stored funding date (any, when no
// date is stored), or null. The stored value is never replaced by it; it is
// shown beside it for a consultant to judge.
export function newerFundingNews<T extends { kind: string; published_at: string }>(
  signals: T[],
  fundingDate: string | null | undefined,
): T | null {
  const after = fundingDate ? fundingDate.slice(0, 10) : "";
  const newer = signals
    .filter((s) => s.kind === "funding" && s.published_at.slice(0, 10) > after)
    .sort((a, b) => b.published_at.localeCompare(a.published_at));
  return newer[0] ?? null;
}
