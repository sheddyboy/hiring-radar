"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { CandidateCard } from "@/features/candidates/candidate-card";
import { useCandidateMatchRun } from "@/features/candidates/api";
import { OptionSelect } from "@/features/companies/option-select";
import { ContactCard } from "@/features/contacts/contact-card";
import {
  STAGE_LABELS,
  useHiringManagerRun,
  useOpportunity,
  useUpdateOpportunity,
  type OpportunityDetail,
  type Stage,
} from "@/features/opportunities/api";
import { title } from "@/features/opportunities/format";
import { HiringManagerCard } from "@/features/opportunities/hiring-manager-card";
import { OpportunityTimeline } from "@/features/opportunities/opportunity-timeline";
import { useDraftRun } from "@/features/outreach/api";
import { DraftCard } from "@/features/outreach/draft-card";
import { useProject } from "@/features/projects/api";
import { useClassifyRun } from "@/features/replies/api";
import { isFresh } from "@/features/replies/format";
import { RepliesCard } from "@/features/replies/replies-card";
import { useFollowUpRun } from "@/features/tasks/api";
import { FollowUpsCard } from "@/features/tasks/follow-ups-card";
import { SIGNAL_KIND_LABELS, type SignalKind } from "@/features/signals/api";
import { VACANCY_STATUS_LABELS } from "@/features/vacancies/api";
import { fundingText } from "@/features/companies/funding";
import { ExternalLink, safeHref } from "@/lib/links";
import { formatDate } from "@/lib/dates";

function Facts({ o }: { o: OpportunityDetail }) {
  const facts = [
    ["Sector", o.company_sector],
    ["Size", o.company_size_band],
    [
      "Funding",
      fundingText({
        funding_note: o.company_funding_note,
        funding_stage: o.company_funding_stage,
        funding_date: o.company_funding_date,
      }),
    ],
  ].filter(([, value]) => value);
  return (
    <dl className="grid grid-cols-[8rem_1fr] gap-x-4 gap-y-1 text-sm">
      {facts.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted-foreground">{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Source({ o }: { o: OpportunityDetail }) {
  if (o.vacancy_id) {
    const href = safeHref(o.vacancy_url);
    const status = o.vacancy_status
      ? (VACANCY_STATUS_LABELS[o.vacancy_status as keyof typeof VACANCY_STATUS_LABELS] ??
        o.vacancy_status)
      : null;
    return (
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <span>Role: {o.vacancy_title}</span>
        {status && <Badge variant="outline">{status}</Badge>}
        {href && <ExternalLink href={href}>advert</ExternalLink>}
      </p>
    );
  }
  return (
    <p className="flex flex-wrap items-center gap-2 text-sm">
      <Badge variant="outline">
        {o.signal_kind ? SIGNAL_KIND_LABELS[o.signal_kind as SignalKind] : "News"}
      </Badge>
      <span>{o.signal_summary}</span>
      {o.signal_published_at && (
        <span className="text-muted-foreground tabular-nums">
          {formatDate(o.signal_published_at)}
        </span>
      )}
      <Badge variant="secondary">No vacancy yet</Badge>
    </p>
  );
}

// Rendered once the opportunity has loaded, so its project's runs are known
// and the page can poll while the hiring manager is being worked out.
function OpportunityView({ id, o }: { id: string; o: OpportunityDetail }) {
  const working = useHiringManagerRun(o.project_id);
  const matching = useCandidateMatchRun(o.project_id);
  const drafting = useDraftRun(o.project_id);
  const following = useFollowUpRun(o.project_id);
  const reading = useClassifyRun(o.project_id);
  // A just-pasted reply keeps the page polling until it is classified.
  const unread = o.replies.some((r) => isFresh(r));
  useOpportunity(id, working || matching || drafting || following || reading || unread);
  const project = useProject(o.project_id);
  const update = useUpdateOpportunity(o.id, o.project_id);

  function setStage(stage: Stage) {
    update.mutate({ stage }, { onError: (error) => toast.error(error.message) });
  }

  return (
    <div className="flex max-w-4xl flex-col gap-6">
      <div className="flex flex-wrap items-start gap-3">
        <div className="flex flex-col gap-1">
          <p className="text-sm text-muted-foreground">
            <Link href={`/projects/${o.project_id}?tab=pipeline`} className="hover:underline">
              {project.data?.name ?? "Project"}
            </Link>
            {" · Pipeline"}
          </p>
          <h1 className="text-2xl font-semibold">{title(o)}</h1>
          <p className="text-sm">
            <Link
              href={`/companies/${o.company_id}?project=${o.project_id}`}
              className="text-muted-foreground hover:underline"
            >
              {o.company_name} ({o.company_domain})
            </Link>
          </p>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <span className="text-sm text-muted-foreground">Stage</span>
          <OptionSelect
            className="w-28"
            items={STAGE_LABELS}
            value={o.stage}
            onChange={(stage) => stage !== o.stage && setStage(stage)}
          />
        </div>
      </div>
      <Source o={o} />
      <HiringManagerCard o={o} working={working} />
      <ContactCard o={o} />
      <CandidateCard o={o} matching={matching} />
      <DraftCard o={o} drafting={drafting} />
      <RepliesCard o={o} reading={reading} />
      <FollowUpsCard o={o} writing={following} />
      <Card>
        <CardHeader>
          <CardTitle>Company</CardTitle>
        </CardHeader>
        <CardContent>
          <Facts o={o} />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Timeline</CardTitle>
        </CardHeader>
        <CardContent>
          <OpportunityTimeline events={o.events} />
        </CardContent>
      </Card>
    </div>
  );
}

export default function OpportunityPage() {
  const { id } = useParams<{ id: string }>();
  const opportunity = useOpportunity(id);
  if (opportunity.isPending) return <p className="text-muted-foreground">Loading opportunity…</p>;
  if (opportunity.error) return <p className="text-destructive">{opportunity.error.message}</p>;
  return <OpportunityView id={id} o={opportunity.data} />;
}
