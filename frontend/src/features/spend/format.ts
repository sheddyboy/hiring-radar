// What each exa_calls kind is, in words a consultant knows.
export const SPEND_KIND_LABELS: Record<string, string> = {
  webset: "Discovery (new webset)",
  webset_search: "Discovery",
  import: "Exclusion lists",
  enrich_webset: "Company details",
  search: "News and search roles",
  preview: "Search preview",
  agent: "Research",
};

export function spendKindLabel(kind: string): string {
  return SPEND_KIND_LABELS[kind] ?? kind;
}

export function dollars(value: number): string {
  // Cents from a dollar up; finer below, where single searches sit.
  return value >= 1 || value === 0 ? `$${value.toFixed(2)}` : `$${value.toFixed(3)}`;
}

// Share of the cap used, 0 to 100, for the meter. A zero cap is fully used.
export function capShare(spent: number, cap: number): number {
  if (cap <= 0) return 100;
  return Math.min(100, Math.round((spent / cap) * 100));
}

export function capTone(spent: number, cap: number): "ok" | "near" | "over" {
  const share = capShare(spent, cap);
  if (share >= 100) return "over";
  return share >= 80 ? "near" : "ok";
}

// Parses the Settings field: blank means the default, else 0 to 10,000 dollars.
export function parseCap(value: string): number | null | "invalid" {
  const text = value.trim();
  if (text === "") return null;
  const number = Number(text);
  if (!Number.isFinite(number) || number < 0 || number > 10000) return "invalid";
  return Math.round(number * 100) / 100;
}
