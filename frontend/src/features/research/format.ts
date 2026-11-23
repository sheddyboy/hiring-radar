// "2026-03" or "2026-03-10" from Exa, shown as written: partial dates are
// common and a Date would invent a day.
export function noteDate(date: string | null | undefined): string | null {
  if (!date) return null;
  return /^\d{4}-\d{2}(-\d{2})?$/.test(date) ? date : null;
}

// Roles only: the API never returns a person's name.
const CHANGE_LINES: Record<string, (role: string) => string> = {
  joined: (role) => `New ${role} joined`,
  left: (role) => `${role} left`,
  promoted: (role) => `Promoted to ${role}`,
  announced: (role) => `${role} announced`,
};

// "New Chief Financial Officer joined"; unknown changes read "CTO: returned".
export function leadershipLine(change: { role: string; change: string }): string {
  const line = CHANGE_LINES[change.change.toLowerCase()];
  return line ? line(change.role) : `${change.role}: ${change.change}`;
}
