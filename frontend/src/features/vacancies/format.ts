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
