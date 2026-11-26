"use client";

import Link from "next/link";
import { Fragment, useState } from "react";
import { toast } from "sonner";

import { ScoreBadge } from "@/components/score-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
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
import {
  DIMENSION_LABELS,
  REVIEW_LABELS,
  SEARCH_SOURCE,
  VACANCY_STATUS_LABELS,
  useUpdateVacancy,
  type ProjectVacancy,
  type ReviewStatus,
} from "@/features/vacancies/api";
import { PursueButton } from "@/features/opportunities/pursue-button";
import { SignalsList } from "@/features/signals/signals-list";
import { CorrectVacancyDialog } from "@/features/vacancies/correct-vacancy-dialog";
import { siteOf, sourceLabel } from "@/features/vacancies/format";
import { VacancyTimeline } from "@/features/vacancies/vacancy-timeline";
import { formatDate } from "@/lib/dates";
import { ExternalLink, safeHref } from "@/lib/links";

function OverallReasons({ vacancy }: { vacancy: ProjectVacancy }) {
  // The overall is the model's own judgement, not an average of the parts,
  // so its reasons sit under the number they explain.
  if (vacancy.score_reasons.length === 0) return null;
  return (
    <div className="flex flex-col gap-1">
      <h4 className="font-medium">Why {vacancy.relevance_score} overall</h4>
      <ul className="flex flex-col gap-1.5">
        {vacancy.score_reasons.map((item, index) => {
          const href = safeHref(item.evidence_url);
          return (
            <li key={index}>
              {item.reason}
              {href && (
                <>
                  {" "}
                  <span className="text-muted-foreground">
                    (<ExternalLink href={href}>source</ExternalLink>)
                  </span>
                </>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Dimensions({ vacancy }: { vacancy: ProjectVacancy }) {
  // Empty for manual roles and roles not yet rescored since the parts were added.
  const dimensions = vacancy.score_dimensions ?? [];
  if (dimensions.length === 0) return null;
  return (
    <div className="flex flex-col gap-1">
      <h4 className="font-medium">Score breakdown</h4>
      <ul className="flex flex-col gap-1.5">
        {dimensions.map((item) => (
          <li key={item.dimension} className="flex gap-2">
            <span className="w-44 shrink-0">
              {DIMENSION_LABELS[item.dimension]}{" "}
              <span className="tabular-nums text-muted-foreground">{item.score}</span>
            </span>
            <span className="text-muted-foreground">{item.reason}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Details({ vacancy }: { vacancy: ProjectVacancy }) {
  return (
    <div className="flex flex-col gap-3 text-sm">
      <div className="flex items-center gap-2">
        <span className="text-muted-foreground">
          {vacancy.source === SEARCH_SOURCE
            ? `Found by search on ${siteOf(vacancy.url) ?? "another site"}; not confirmed on the company's own site`
            : sourceLabel(vacancy.source)}
          {(vacancy.corrected_fields ?? []).length > 0 &&
            `; corrected: ${vacancy.corrected_fields!.map((f) => f.replaceAll("_", " ")).join(", ")}`}
        </span>
        <span className="ml-auto">
          <CorrectVacancyDialog vacancy={vacancy} />
        </span>
      </div>
      {vacancy.description_extract && (
        <p className="text-muted-foreground">{vacancy.description_extract}</p>
      )}
      <OverallReasons vacancy={vacancy} />
      <Dimensions vacancy={vacancy} />
      {(vacancy.signals ?? []).length > 0 && (
        <div className="flex flex-col gap-1">
          <h4 className="font-medium">Hiring signals</h4>
          <SignalsList signals={vacancy.signals!} />
        </div>
      )}
      <div className="flex flex-col gap-1">
        <h4 className="font-medium">History</h4>
        <VacancyTimeline vacancyId={vacancy.id} />
      </div>
    </div>
  );
}

function Row({ projectId, vacancy }: { projectId: string; vacancy: ProjectVacancy }) {
  const update = useUpdateVacancy(projectId);
  const [open, setOpen] = useState(false);
  const href = safeHref(vacancy.url);
  const save = (body: { review_status?: ReviewStatus; own_role?: boolean }) =>
    update.mutate({ vacancyId: vacancy.id, ...body }, { onError: (e) => toast.error(e.message) });

  return (
    <Fragment>
      <TableRow>
        <TableCell className="whitespace-normal">
          {/* A minimum width here, since tables ignore it on the header. */}
          <div className="min-w-52 font-medium">
            {href ? <ExternalLink href={href}>{vacancy.title}</ExternalLink> : vacancy.title}
          </div>
          {(vacancy.status !== "verified_live" ||
            vacancy.is_agency_ad ||
            (vacancy.corrected_fields ?? []).length > 0) && (
            <div className="my-1 flex flex-wrap gap-1">
              {vacancy.status !== "verified_live" && (
                <Badge variant="outline">{VACANCY_STATUS_LABELS[vacancy.status]}</Badge>
              )}
              {vacancy.source === SEARCH_SOURCE && <Badge variant="outline">Search</Badge>}
              {vacancy.is_agency_ad && <Badge variant="outline">Agency advert</Badge>}
              {(vacancy.corrected_fields ?? []).length > 0 && (
                <Badge variant="secondary">Corrected</Badge>
              )}
            </div>
          )}
          <Link
            href={`/companies/${vacancy.company_id}`}
            className="text-xs text-muted-foreground underline-offset-4 hover:underline"
          >
            {vacancy.company_name}
          </Link>
        </TableCell>
        <TableCell className="whitespace-normal">
          {vacancy.location ?? "-"}
          {vacancy.workplace_model && (
            <div className="text-xs text-muted-foreground">{vacancy.workplace_model}</div>
          )}
        </TableCell>
        <TableCell>{vacancy.seniority ?? "-"}</TableCell>
        <TableCell>
          <ScoreBadge score={vacancy.relevance_score} />
        </TableCell>
        <TableCell>{formatDate(vacancy.first_seen_at)}</TableCell>
        <TableCell>
          {vacancy.closes_at ? formatDate(vacancy.closes_at) : "-"}
        </TableCell>
        <TableCell>
          <Select
            items={REVIEW_LABELS}
            value={vacancy.review_status}
            disabled={update.isPending}
            onValueChange={(value) =>
              value && value !== vacancy.review_status && save({ review_status: value as ReviewStatus })
            }
          >
            <SelectTrigger size="sm" aria-label={`Review status of ${vacancy.title}`}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {Object.entries(REVIEW_LABELS).map(([value, label]) => (
                <SelectItem key={value} value={value}>
                  {label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </TableCell>
        <TableCell>
          <Checkbox
            checked={vacancy.own_role}
            disabled={update.isPending}
            aria-label={`Our role: ${vacancy.title}`}
            onCheckedChange={(checked) => save({ own_role: checked === true })}
          />
        </TableCell>
        <TableCell>
          <div className="flex items-center justify-end gap-2">
            <PursueButton projectId={projectId} vacancyId={vacancy.id} />
            <Button variant="ghost" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? "Hide" : "Details"}
            </Button>
          </div>
        </TableCell>
      </TableRow>
      {open && (
        <TableRow>
          <TableCell colSpan={9} className="whitespace-normal bg-muted/30">
            <Details vacancy={vacancy} />
          </TableCell>
        </TableRow>
      )}
    </Fragment>
  );
}

export function VacanciesTable({
  projectId,
  vacancies,
}: {
  projectId: string;
  vacancies: ProjectVacancy[];
}) {
  return (
    // Fixed widths, so expanding a row's details never moves the controls.
    // They total about 850px, leaving the role column (min-w-52, 208px) its
    // room inside the page's ~1100px content width; past that, titles spill
    // into Location (25 Nov review, finding 4).
    <Table className="table-fixed">
      <TableHeader>
        <TableRow>
          <TableHead>Role</TableHead>
          <TableHead className="w-32">Location</TableHead>
          <TableHead className="w-24">Seniority</TableHead>
          <TableHead className="w-20">Relevance</TableHead>
          <TableHead className="w-24">First seen</TableHead>
          <TableHead className="w-24">Closes</TableHead>
          <TableHead className="w-32">Review</TableHead>
          <TableHead className="w-20">Our role</TableHead>
          <TableHead className="w-36" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {vacancies.map((vacancy) => (
          <Row key={vacancy.id} projectId={projectId} vacancy={vacancy} />
        ))}
      </TableBody>
    </Table>
  );
}
