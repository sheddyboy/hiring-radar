"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { AliasesCard } from "@/features/companies/aliases-card";
import { useCompany, type CompanyDetail } from "@/features/companies/api";
import { AtsForm } from "@/features/companies/ats-form";
import { CompanyVacancies } from "@/features/companies/company-vacancies";
import { FillDetailsButton } from "@/features/companies/fill-details-button";
import { fundingField, fundingText, monthYear, newerFundingNews } from "@/features/companies/funding";
import { RefreshScheduleForm } from "@/features/companies/refresh-schedule-form";
import { HistoryList } from "@/features/history/history-list";
import { ResearchButton } from "@/features/research/research-button";
import { ResearchCard } from "@/features/research/research-card";
import { useCompanySignals } from "@/features/signals/api";
import { CheckNewsButton } from "@/features/signals/check-news-button";
import { SignalsList } from "@/features/signals/signals-list";
import { ExternalLink, safeHref } from "@/lib/links";
import { formatDate } from "@/lib/dates";

const COMPANIES_HOUSE_URL = "https://find-and-update.company-information.service.gov.uk/company/";

// Every fact is always shown. `missing` explains an empty fact once details
// have been filled; `enriched` marks facts the Fill details run looks up.
const FACTS: { key: keyof CompanyDetail; label: string; missing: string; enriched: boolean }[] = [
  { key: "sector", label: "Sector", missing: "Not recorded", enriched: false },
  { key: "hq_location", label: "HQ", missing: "Not recorded", enriched: false },
  {
    key: "operating_geographies",
    label: "Operates in",
    missing: "Not found in the company's pages or news about it",
    enriched: true,
  },
  {
    key: "size_band",
    label: "Size",
    missing: "Not found in Companies House accounts or a stated headcount",
    enriched: true,
  },
  {
    key: "funding_note",
    label: "Funding",
    missing: "Not found in the company's pages or news about it",
    enriched: true,
  },
  {
    key: "linkedin_url",
    label: "LinkedIn",
    missing: "Not linked from the company's website",
    enriched: true,
  },
  {
    key: "companies_house_number",
    label: "Companies House",
    missing: "No verified registration number on the company's website",
    enriched: true,
  },
];

function hasValue(value: unknown): boolean {
  return Array.isArray(value) ? value.length > 0 : Boolean(value);
}

function FactValue({ company, field }: { company: CompanyDetail; field: keyof CompanyDetail }) {
  const value = company[field];
  if (field === "linkedin_url") {
    const href = safeHref(company.linkedin_url);
    return href ? <ExternalLink href={href}>Company page</ExternalLink> : <>{String(value)}</>;
  }
  if (field === "companies_house_number" && company.companies_house_number) {
    const href = safeHref(COMPANIES_HOUSE_URL + encodeURIComponent(company.companies_house_number));
    return href ? <ExternalLink href={href}>{company.companies_house_number}</ExternalLink> : null;
  }
  return <>{Array.isArray(value) ? value.join(", ") : String(value)}</>;
}

// Shown in place of an empty fact, so a gap reads as "not found" or "not
// looked up yet" rather than a missing row.
function MissingFact({
  company,
  missing,
  enriched,
  fromProject,
}: {
  company: CompanyDetail;
  missing: string;
  enriched: boolean;
  fromProject: boolean;
}) {
  let text = missing;
  if (enriched && !company.enriched_at) {
    text = fromProject
      ? "Not looked up yet. Use Fill details."
      : "Not looked up yet. Open this company from a project to fill details.";
  }
  return <span className="text-muted-foreground italic">{text}</span>;
}

// The evidence link behind an enriched fact, when there is one.
function FactSource({ company, field }: { company: CompanyDetail; field: string }) {
  const href = safeHref(company.field_sources[field]);
  if (!href) return null;
  return (
    <span className="ml-2 text-xs">
      <ExternalLink href={href}>source</ExternalLink>
    </span>
  );
}

// The stored funding (note, else stage and month) with its source, and any
// newer funding round in the news beside it. The news never replaces the
// stored value: a consultant judges it (25 Nov review, finding 5).
function Funding({
  company,
  fromProject,
  missing,
}: {
  company: CompanyDetail;
  fromProject: boolean;
  missing: string;
}) {
  const signals = useCompanySignals(company.id);
  const text = fundingText(company);
  const field = fundingField(company);
  const news = newerFundingNews(signals.data ?? [], company.funding_date);
  const newsHref = safeHref(news?.source_url);
  return (
    <>
      {text && field ? (
        <>
          {text}
          <FactSource company={company} field={field} />
        </>
      ) : (
        <MissingFact company={company} missing={missing} enriched fromProject={fromProject} />
      )}
      {news && (
        <p className="text-xs text-muted-foreground">
          Newer in the news: {news.summary}{" "}
          {monthYear(news.published_at)}
          {newsHref && (
            <>
              {" · "}
              <ExternalLink href={newsHref}>source</ExternalLink>
            </>
          )}
        </p>
      )}
    </>
  );
}

function Signals({ companyId, fromProject }: { companyId: string; fromProject: boolean }) {
  const signals = useCompanySignals(companyId);
  if (signals.isPending) return <p className="text-sm text-muted-foreground">Loading news…</p>;
  if (signals.error) return <p className="text-sm text-destructive">{signals.error.message}</p>;
  const empty = fromProject
    ? "No news signals yet. Check news looks for funding, expansion and leadership news."
    : "No news signals yet. Open this company from a project to check its news.";
  return <SignalsList signals={signals.data} empty={empty} />;
}

function Evidence({ company }: { company: CompanyDetail }) {
  if (company.evidence.length === 0) {
    return <p className="text-sm text-muted-foreground">No evidence stored.</p>;
  }
  return (
    <ul className="flex flex-col gap-3">
      {company.evidence.map((item) => {
        const href = safeHref(item.source_url);
        return (
          <li key={item.id} className="flex flex-col gap-1 text-sm">
            <div className="flex items-center gap-2">
              <Badge variant="outline">{item.source_type.replaceAll("_", " ")}</Badge>
              <span className="text-xs text-muted-foreground">
                {formatDate(item.retrieved_at)}
              </span>
              {href && (
                <span className="text-xs">
                  <ExternalLink href={href}>source</ExternalLink>
                </span>
              )}
            </div>
            <p className="text-muted-foreground">{item.extract}</p>
          </li>
        );
      })}
    </ul>
  );
}

export default function CompanyPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const projectId = useSearchParams().get("project");
  const company = useCompany(id);

  if (company.isPending) return <p className="text-muted-foreground">Loading company…</p>;
  if (company.error) return <p className="text-destructive">{company.error.message}</p>;
  const c = company.data;
  const site = safeHref(c.website) ?? safeHref(`https://${c.domain}`);
  const careers = safeHref(c.careers_url);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex flex-col gap-1">
          <h1 className="text-2xl font-semibold">{c.name}</h1>
          <p className="flex gap-3 text-sm text-muted-foreground">
            {site ? <ExternalLink href={site}>{c.domain}</ExternalLink> : c.domain}
            {careers && <ExternalLink href={careers}>Careers page</ExternalLink>}
          </p>
        </div>
        <div className="ml-auto flex gap-2">
          {projectId && <FillDetailsButton projectId={projectId} companyId={c.id} />}
          {projectId && <CheckNewsButton projectId={projectId} companyId={c.id} />}
          {projectId && <ResearchButton projectId={projectId} companyId={c.id} />}
          <Button variant="outline" onClick={() => router.back()}>
            Back
          </Button>
        </div>
      </div>

      <Card>
        <CardContent className="flex flex-col gap-3">
          {c.summary && <p>{c.summary}</p>}
          <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-[auto_1fr]">
            {FACTS.map(({ key, label, missing, enriched }) => (
              <div key={key} className="contents">
                <dt className="text-muted-foreground">{label}</dt>
                <dd>
                  {key === "funding_note" ? (
                    <Funding company={c} fromProject={Boolean(projectId)} missing={missing} />
                  ) : hasValue(c[key]) ? (
                    <>
                      <FactValue company={c} field={key} />
                      <FactSource company={c} field={key} />
                    </>
                  ) : (
                    <MissingFact
                      company={c}
                      missing={missing}
                      enriched={enriched}
                      fromProject={Boolean(projectId)}
                    />
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>News and signals</CardTitle>
        </CardHeader>
        <CardContent>
          <Signals companyId={c.id} fromProject={Boolean(projectId)} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Research</CardTitle>
        </CardHeader>
        <CardContent>
          <ResearchCard companyId={c.id} fromProject={Boolean(projectId)} />
        </CardContent>
      </Card>

      <AliasesCard company={c} />

      <Card>
        <CardHeader>
          <CardTitle>ATS board</CardTitle>
        </CardHeader>
        <CardContent>
          <AtsForm key={`${c.ats_provider}-${c.ats_board}`} company={c} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Refresh schedule</CardTitle>
        </CardHeader>
        <CardContent>
          <RefreshScheduleForm company={c} />
        </CardContent>
      </Card>

      {/* Full width: the roles table has up to six columns. */}
      <Card>
        <CardHeader>
          <CardTitle>Vacancies</CardTitle>
        </CardHeader>
        <CardContent>
          <CompanyVacancies companyId={c.id} projectId={projectId} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Evidence</CardTitle>
        </CardHeader>
        <CardContent>
          <Evidence company={c} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>History</CardTitle>
        </CardHeader>
        <CardContent>
          <HistoryList scope="companies" id={c.id} />
        </CardContent>
      </Card>
    </div>
  );
}
