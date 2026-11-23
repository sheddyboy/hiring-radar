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
import { AddCompanyDialog } from "@/features/companies/add-company-dialog";
import { ImportCompaniesDialog } from "@/features/companies/import-companies-dialog";
import { useProjectCompanies, type CompanyStatus } from "@/features/companies/api";
import { CompaniesTable } from "@/features/companies/companies-table";
import { COMPANY_STATUS_LABELS } from "@/features/companies/labels";
import { needsReview } from "@/features/companies/review-flags";

const FILTERS = { all: "All statuses", ...COMPANY_STATUS_LABELS };
export type CompanyFilter = keyof typeof FILTERS;

export function CompaniesTab({ projectId, initialFilter = "all" }: {
  projectId: string;
  initialFilter?: CompanyFilter;
}) {
  const [filter, setFilter] = useState<CompanyFilter>(initialFilter);
  const status = filter === "all" ? null : (filter as CompanyStatus);
  const companies = useProjectCompanies(projectId, status);
  const [reviewOnly, setReviewOnly] = useState(false);
  const shown = reviewOnly ? companies.data?.filter(needsReview) : companies.data;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2">
        <Select
          items={FILTERS}
          value={filter}
          onValueChange={(value) => value && setFilter(value as CompanyFilter)}
        >
          <SelectTrigger aria-label="Filter companies by status">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {Object.entries(FILTERS).map(([value, label]) => (
              <SelectItem key={value} value={value}>
                {label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <div className="flex items-center gap-2">
          <Checkbox
            id="needs-review"
            checked={reviewOnly}
            onCheckedChange={(checked) => setReviewOnly(checked === true)}
          />
          <Label htmlFor="needs-review">Needs review only</Label>
        </div>
        {shown && (
          <span className="text-sm text-muted-foreground">
            {shown.length} {shown.length === 1 ? "company" : "companies"}
          </span>
        )}
        <div className="ml-auto flex gap-2">
          <ImportCompaniesDialog projectId={projectId} />
          <AddCompanyDialog projectId={projectId} />
        </div>
      </div>
      {companies.isPending && <p className="text-muted-foreground">Loading companies…</p>}
      {companies.error && <p className="text-destructive">{companies.error.message}</p>}
      {shown?.length === 0 && (
        <p className="text-muted-foreground">
          {reviewOnly
            ? "No companies need review."
            : status
              ? "No companies with this status."
              : "No companies yet. Start a discovery run from the Runs tab."}
        </p>
      )}
      {shown && shown.length > 0 && <CompaniesTable projectId={projectId} companies={shown} />}
    </div>
  );
}
