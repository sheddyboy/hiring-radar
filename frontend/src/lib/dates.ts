// Dates and times as a UK firm reads them, whatever the viewer's browser
// locale: "25 Nov 2026", "25 Nov 2026, 09:20", in UK time (25 Nov review: US
// dates such as 11/25/2026 showed in several tables).

const ZONE = "Europe/London";

const DATE = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: ZONE,
});
const DATE_TIME = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: ZONE,
});
const CLOCK = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  timeZone: ZONE,
});

function valid(value: string | Date): Date | null {
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

// "25 Nov 2026". A plain "YYYY-MM-DD" is read as that calendar day.
export function formatDate(value: string | Date): string {
  const plain = typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value);
  const date = valid(plain ? `${value}T12:00:00Z` : value);
  return date ? DATE.format(date) : String(value);
}

// "25 Nov 2026, 09:20".
export function formatDateTime(value: string | Date): string {
  const date = valid(value);
  return date ? DATE_TIME.format(date) : String(value);
}

// "09:20:40", for a run's live log.
export function formatClock(value: string | Date): string {
  const date = valid(value);
  return date ? CLOCK.format(date) : String(value);
}
