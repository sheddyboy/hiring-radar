import { FLAG_LABELS, type DraftFlag } from "@/features/outreach/api";

export function flagLine(flag: DraftFlag): string {
  return `${FLAG_LABELS[flag.reason]}: ${flag.text}`;
}

// Why the Draft email button is off, or null when it can be pressed.
export function draftBlocker(o: {
  candidate?: unknown;
  contact_blocked?: string | null;
}): string | null {
  if (o.contact_blocked) return o.contact_blocked;
  if (!o.candidate) return "Pick a candidate to lead with first";
  return null;
}

// Why a draft cannot be submitted yet, or null when it can.
export function submitBlocker(
  d: { flags: unknown[] },
  contactBlocked?: string | null,
): string | null {
  if (contactBlocked) return contactBlocked;
  if (d.flags.length > 0) return "Fix or remove the flagged items first";
  return null;
}
