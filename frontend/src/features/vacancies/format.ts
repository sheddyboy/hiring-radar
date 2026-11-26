import { ATS_LABELS, type AtsProvider } from "@/features/companies/api";
import { MANUAL_SOURCE, SEARCH_SOURCE } from "@/features/vacancies/api";

// Where a role came from, in words: "From Teamtailor", "From the careers page".
export function sourceLabel(source: string): string {
  if (source === MANUAL_SOURCE) return "Added by hand";
  if (source === SEARCH_SOURCE) return "Found by search";
  if (source === "careers_page") return "From the careers page";
  return `From ${ATS_LABELS[source as AtsProvider] ?? source}`;
}

// The site a search role was found on, for "Found by search on builtin.com".
export function siteOf(url: string): string | null {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
}

function roles(n: number): string {
  return `${n} ${n === 1 ? "role" : "roles"}`;
}

// What the default list hides, in words. Roles the project's filters ruled out
// were never scored, so they are not "scored below" the threshold (25 Nov
// review: 109 hidden roles were all called low scores).
export function hiddenNote(
  summary: { ruled_out: number; below_threshold: number; min_score: number },
): string | null {
  const parts = [];
  if (summary.ruled_out > 0) {
    parts.push(`${roles(summary.ruled_out)} ruled out by the project's filters`);
  }
  if (summary.below_threshold > 0) {
    parts.push(`${roles(summary.below_threshold)} scored below ${summary.min_score}`);
  }
  if (parts.length === 0) return null;
  const verb = summary.ruled_out + summary.below_threshold === 1 ? "is" : "are";
  return `${parts.join(" and ")} ${verb} hidden. Tick “Include low scores” to see them.`;
}
