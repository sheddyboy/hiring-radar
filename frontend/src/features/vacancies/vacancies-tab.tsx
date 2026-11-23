"use client";

import { useState } from "react";

import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { AddVacancyDialog } from "@/features/vacancies/add-vacancy-dialog";
import {
  REVIEW_LABELS,
  type SourceFilter,
  useProjectVacancies,
  useVacancySummary,
  type ReviewStatus,
  type StatusFilter,
  type VacancySummary,
} from "@/features/vacancies/api";
import { VacanciesTable } from "@/features/vacancies/vacancies-table";

const REVIEW_FILTERS = { all: "Any review status", ...REVIEW_LABELS };
const STATUS_FILTERS: Partial<Record<StatusFilter, string>> = {
  open: "Open roles",
  verified_live: "Verified live",
  possibly_live: "Possibly live",
  unverified: "Unverified",
  closed: "Closed roles",
};
const SOURCE_FILTERS: Record<SourceFilter, string> = {
  all: "All sources",
  confirmed: "Confirmed roles",
  search: "Found by search",
};

export function FilterSelect<T extends string>({
  label,
  items,
  value,
  onChange,
}: {
  label: string;
  items: Partial<Record<T, string>>;
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <Select items={items} value={value} onValueChange={(next) => next && onChange(next as T)}>
      <SelectTrigger aria-label={label}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {Object.entries(items).map(([key, text]) => (
          <SelectItem key={key} value={key}>
            {text as string}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function roles(n: number): string {
  return `${n} ${n === 1 ? "role" : "roles"}`;
}

// What the open-roles view leaves out, so a short or empty list explains itself.
function hiddenNotes(summary: VacancySummary, lowScores: boolean): string[] {
  const notes = [];
  if (!lowScores && summary.below_threshold > 0) {
    notes.push(
      `${roles(summary.below_threshold)} scored below ${summary.min_score} are hidden. Tick “Include low scores” to see them.`,
    );
  }
  if (summary.awaiting_score > 0) {
    notes.push(`${roles(summary.awaiting_score)} will be scored on the next vacancy refresh.`);
  }
  return notes;
}

function emptyMessage(summary: VacancySummary | undefined, lowScores: boolean): string {
  if (summary && !lowScores && summary.below_threshold > 0) {
    return "No roles above the relevance threshold.";
  }
  if (summary && summary.awaiting_score > 0) return "No roles scored yet.";
  return "No roles yet. Set companies to Monitoring or Priority, then run a vacancy refresh.";
}

export function VacanciesTab({ projectId }: { projectId: string }) {
  const [review, setReview] = useState<keyof typeof REVIEW_FILTERS>("all");
  const [status, setStatus] = useState<StatusFilter>("open");
  const [lowScores, setLowScores] = useState(false);
  const [source, setSource] = useState<SourceFilter>("all");
  const vacancies = useProjectVacancies(projectId, {
    lowScores,
    status,
    reviewStatus: review === "all" ? null : (review as ReviewStatus),
    source,
  });
  const count = vacancies.data?.length ?? 0;
  const summary = useVacancySummary(projectId).data;
  const defaultFilters = review === "all" && status === "open" && source === "all";
  // The summary counts open roles of any review status, so its notes only fit
  // the default view.
  const notes = summary && defaultFilters ? hiddenNotes(summary, lowScores) : [];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <FilterSelect label="Filter by review status" items={REVIEW_FILTERS} value={review} onChange={setReview} />
        <FilterSelect label="Filter by role status" items={STATUS_FILTERS} value={status} onChange={setStatus} />
        <FilterSelect label="Filter by source" items={SOURCE_FILTERS} value={source} onChange={setSource} />
        <div className="flex items-center gap-2">
          <Checkbox
            id="low-scores"
            checked={lowScores}
            onCheckedChange={(checked) => setLowScores(checked === true)}
          />
          <Label htmlFor="low-scores">Include low scores</Label>
        </div>
        {vacancies.data && (
          <span className="text-sm text-muted-foreground">
            {count} {count === 1 ? "role" : "roles"}
          </span>
        )}
        <div className="ml-auto">
          <AddVacancyDialog projectId={projectId} />
        </div>
      </div>
      {notes.length > 0 && <p className="text-sm text-muted-foreground">{notes.join(" ")}</p>}
      {vacancies.isPending && <p className="text-muted-foreground">Loading roles…</p>}
      {vacancies.error && <p className="text-destructive">{vacancies.error.message}</p>}
      {vacancies.data?.length === 0 && (
        <p className="text-muted-foreground">
          {defaultFilters ? emptyMessage(summary, lowScores) : "No roles match these filters."}
        </p>
      )}
      {vacancies.data && vacancies.data.length > 0 && (
        <VacanciesTable projectId={projectId} vacancies={vacancies.data} />
      )}
    </div>
  );
}
