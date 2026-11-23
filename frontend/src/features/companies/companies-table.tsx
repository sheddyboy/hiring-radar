"use client";

import Link from "next/link";
import { Fragment, useState } from "react";
import { toast } from "sonner";

import { ScoreBadge } from "@/components/score-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
  useSetCompanyStatus,
  type CompanyStatus,
  type ProjectCompany,
} from "@/features/companies/api";
import { COMPANY_STATUS_LABELS } from "@/features/companies/labels";
import { flagLabel, flagValues, needsReview } from "@/features/companies/review-flags";
import { ExternalLink, safeHref } from "@/lib/links";

function ReviewFlags({ company }: { company: ProjectCompany }) {
  if (company.review_flags.length === 0) return null;
  return (
    <div className="mb-3 flex flex-col gap-2">
      <p className="text-sm font-medium">Check before trusting these facts</p>
      <ul className="flex flex-col gap-2 text-sm">
        {company.review_flags.map((flag, index) => (
          <li key={index}>
            <span className="font-medium">{flagLabel(flag.code)}:</span> {flag.detail}
            {flagValues(flag).length > 0 && (
              <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 text-muted-foreground">
                {flagValues(flag).map(({ label, value }) => (
                  <Fragment key={label}>
                    <dt>{label}</dt>
                    <dd className="break-words">{value}</dd>
                  </Fragment>
                ))}
              </dl>
            )}
            {flag.source_urls.length > 0 && (
              <span className="text-muted-foreground">
                {" "}
                Sources:{" "}
                {flag.source_urls.map((url, i) => {
                  const href = safeHref(url);
                  return href ? (
                    <Fragment key={url}>
                      {i > 0 && ", "}
                      <ExternalLink href={href}>{i + 1}</ExternalLink>
                    </Fragment>
                  ) : null;
                })}
              </span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Reasons({ company }: { company: ProjectCompany }) {
  if (company.fit_reasons.length === 0) {
    return <p className="text-sm text-muted-foreground">No reasons recorded.</p>;
  }
  return (
    <ul className="flex flex-col gap-1.5 text-sm">
      {company.fit_reasons.map((item, index) => {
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
  );
}

function StatusSelect({ projectId, company }: { projectId: string; company: ProjectCompany }) {
  const setStatus = useSetCompanyStatus(projectId);
  return (
    <Select
      items={COMPANY_STATUS_LABELS}
      value={company.status}
      disabled={setStatus.isPending}
      onValueChange={(value) =>
        value &&
        value !== company.status &&
        setStatus.mutate(
          { companyId: company.id, status: value as CompanyStatus },
          { onError: (error) => toast.error(error.message) },
        )
      }
    >
      <SelectTrigger size="sm" aria-label={`Status of ${company.name}`}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {Object.entries(COMPANY_STATUS_LABELS).map(([value, label]) => (
          <SelectItem key={value} value={value}>
            {label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function CompaniesTable({
  projectId,
  companies,
}: {
  projectId: string;
  companies: ProjectCompany[];
}) {
  const [open, setOpen] = useState<string | null>(null);

  return (
    // Fixed widths, so expanding a row's reasons never moves the controls.
    <Table className="table-fixed">
      <TableHeader>
        <TableRow>
          <TableHead>Company</TableHead>
          <TableHead>Sector</TableHead>
          <TableHead className="w-40">HQ</TableHead>
          <TableHead className="w-16">Fit</TableHead>
          <TableHead className="w-24">Added by</TableHead>
          <TableHead className="w-40">Status</TableHead>
          <TableHead className="w-28" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {companies.map((company) => {
          const site = safeHref(company.website) ?? safeHref(`https://${company.domain}`);
          const expanded = open === company.id;
          return (
            <Fragment key={company.id}>
              <TableRow>
                <TableCell className="whitespace-normal">
                  <Link
                    href={`/companies/${company.id}?project=${projectId}`}
                    className="font-medium underline-offset-4 hover:underline"
                  >
                    {company.name}
                  </Link>
                  {needsReview(company) && (
                    <Badge variant="destructive" className="ml-2">
                      Needs review
                    </Badge>
                  )}
                  <div className="text-xs text-muted-foreground">
                    {site ? <ExternalLink href={site}>{company.domain}</ExternalLink> : company.domain}
                  </div>
                </TableCell>
                <TableCell className="whitespace-normal">{company.sector ?? "-"}</TableCell>
                <TableCell className="whitespace-normal">{company.hq_location ?? "-"}</TableCell>
                <TableCell>
                  <ScoreBadge score={company.fit_score} />
                </TableCell>
                <TableCell>{company.added_by === "ai" ? "AI" : "User"}</TableCell>
                <TableCell>
                  <StatusSelect projectId={projectId} company={company} />
                </TableCell>
                <TableCell className="text-right">
                  <Button
                    variant="ghost"
                    size="sm"
                    aria-expanded={expanded}
                    onClick={() => setOpen(expanded ? null : company.id)}
                  >
                    {expanded ? "Hide" : `Reasons (${company.fit_reasons.length})`}
                  </Button>
                </TableCell>
              </TableRow>
              {expanded && (
                <TableRow>
                  <TableCell colSpan={7} className="whitespace-normal bg-muted/30">
                    {company.summary && <p className="mb-2 text-sm">{company.summary}</p>}
                    <ReviewFlags company={company} />
                    <Reasons company={company} />
                  </TableCell>
                </TableRow>
              )}
            </Fragment>
          );
        })}
      </TableBody>
    </Table>
  );
}
