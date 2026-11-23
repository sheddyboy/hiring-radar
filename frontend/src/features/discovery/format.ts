// What each criterion tag means: the company fact its verdict is compared with
// when discovery looks for conflicts.
export const CHECK_LABELS: Record<string, string> = {
  hq: "Headquarters",
  sector: "Sector",
  funding: "Funding",
  size: "Size",
  ownership: "Ownership",
  other: "Other",
};

export function checkLabel(checks: string): string {
  return CHECK_LABELS[checks] ?? checks;
}

// A plain-words warning for criteria that may filter out too much, since
// every criterion must pass for Exa to keep a company. Exa's preview can't
// show this: it matches the query only.
export function strictnessNote(count: number): string | null {
  if (count === 0) return "No criteria: Exa will judge companies on the query alone.";
  if (count >= 4)
    return `All ${count} criteria must pass for a company to be kept. If a run finds few companies, loosen or drop one.`;
  return null;
}

// The payload of a discovery run started from a preview: the server sends Exa
// that preview's saved plan while the project's targeting is unchanged.
export function previewRunPayload(target: number, previewId: string) {
  return { target, preview_id: previewId };
}
