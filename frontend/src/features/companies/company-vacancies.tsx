"use client";

import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useCompanyVacancies, type Vacancy } from "@/features/companies/api";
import { SEARCH_SOURCE, VACANCY_STATUS_LABELS } from "@/features/vacancies/api";
import { formatDate } from "@/lib/dates";
import { ExternalLink, safeHref } from "@/lib/links";

const FILTERS = {
  all: "All roles",
  verified_live: "Live",
  possibly_live: "Possibly live",
  unverified: "Unverified",
  closed: "Closed",
};

function day(value: string | null): string {
  return value ? formatDate(value) : "-";
}

// The role's score for the project. "Hidden" marks a role the project's
// Vacancies tab leaves out unless low scores are included.
function ProjectScore({ vacancy }: { vacancy: Vacancy }) {
  if (vacancy.relevance_score == null) {
    return <span className="text-xs text-muted-foreground">Not scored</span>;
  }
  return (
    <div className="flex flex-col items-start gap-1" title={vacancy.score_reasons?.[0]?.reason}>
      <Badge variant={vacancy.shown_in_project ? "secondary" : "outline"}>
        {vacancy.relevance_score}
      </Badge>
      {!vacancy.shown_in_project && <span className="text-xs text-muted-foreground">Hidden</span>}
    </div>
  );
}

type Props = { companyId: string; projectId: string | null };

export function CompanyVacancies({ companyId, projectId }: Props) {
  const [filter, setFilter] = useState<keyof typeof FILTERS>("verified_live");
  const status = filter === "all" ? null : (filter as Vacancy["status"]);
  const vacancies = useCompanyVacancies(companyId, status, projectId);
  // Search roles repeating another role (slice 19) only show under "All roles".
  const titles = new Map(vacancies.data?.map((v) => [v.id, v.title]));
  const rows = vacancies.data?.filter((v) => filter === "all" || !v.duplicate_of);
  const count = rows?.length ?? 0;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <Select
          items={FILTERS}
          value={filter}
          onValueChange={(value) => value && setFilter(value as keyof typeof FILTERS)}
        >
          <SelectTrigger aria-label="Filter roles by status">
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
        {rows && (
          <span className="text-sm text-muted-foreground">
            {count} {count === 1 ? "role" : "roles"}
          </span>
        )}
      </div>
      {vacancies.isPending && <p className="text-muted-foreground">Loading roles…</p>}
      {vacancies.error && <p className="text-destructive">{vacancies.error.message}</p>}
      {rows?.length === 0 && (
        <p className="text-muted-foreground">
          {vacancies.data?.length === 0 && filter === "all"
            ? "No roles found by the vacancy refresh yet."
            : "No roles with this status."}
        </p>
      )}
      {count > 0 && (
        <div className="max-h-[32rem] overflow-y-auto">
          <Table className="table-fixed">
            <TableHeader>
              <TableRow>
                <TableHead>Role</TableHead>
                {projectId && <TableHead className="w-20">Score</TableHead>}
                <TableHead className="w-20">Status</TableHead>
                <TableHead className="w-24">First seen</TableHead>
                <TableHead className="w-24">Checked</TableHead>
                <TableHead className="w-24">Closes</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows!.map((vacancy) => {
                const href = safeHref(vacancy.url);
                const search = vacancy.source === SEARCH_SOURCE;
                return (
                  <TableRow key={vacancy.id}>
                    <TableCell className="whitespace-normal">
                      {href ? <ExternalLink href={href}>{vacancy.title}</ExternalLink> : vacancy.title}
                      {vacancy.location && (
                        <div className="text-xs text-muted-foreground">{vacancy.location}</div>
                      )}
                      {(search || vacancy.is_agency_ad) && (
                        <div className="mt-1 flex flex-wrap gap-1">
                          {search && <Badge variant="outline">Found by search</Badge>}
                          {vacancy.is_agency_ad && <Badge variant="outline">Agency advert</Badge>}
                        </div>
                      )}
                      {vacancy.duplicate_of && (
                        <div className="text-xs text-muted-foreground">
                          Repeat of {titles.get(vacancy.duplicate_of) ?? "another role"}
                        </div>
                      )}
                    </TableCell>
                    {projectId && (
                      <TableCell>
                        <ProjectScore vacancy={vacancy} />
                      </TableCell>
                    )}
                    <TableCell>
                      <Badge variant={vacancy.status === "closed" ? "outline" : "secondary"}>
                        {VACANCY_STATUS_LABELS[vacancy.status]}
                      </Badge>
                    </TableCell>
                    <TableCell>{day(vacancy.first_seen_at)}</TableCell>
                    {/* Search roles are never checked, only seen again. */}
                    <TableCell>
                      {day(search ? (vacancy.last_seen_at ?? null) : vacancy.last_verified_at)}
                    </TableCell>
                    <TableCell>{day(vacancy.closes_at)}</TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
