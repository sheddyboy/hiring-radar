"use client";

import Link from "next/link";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  useCandidates,
  useChooseCandidate,
  useMatchCandidate,
  type CandidatePick,
} from "@/features/candidates/api";
import { OptionSelect } from "@/features/companies/option-select";
import type { OpportunityDetail } from "@/features/opportunities/api";
import { isApiError } from "@/lib/api";
import { useMe } from "@/lib/auth";

function Pick({ pick }: { pick: CandidatePick }) {
  return (
    <div className="flex flex-col gap-2">
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{pick.headline}</span>
        {pick.score !== null && <Badge variant="secondary">{pick.score} fit</Badge>}
        {pick.source === "consultant" && <Badge variant="outline">Chosen by a consultant</Badge>}
        {pick.status === "archived" && <Badge variant="outline">Archived</Badge>}
      </p>
      <p className="text-muted-foreground">{pick.current_title}</p>
      {pick.reasons.length > 0 && (
        <ul className="flex list-disc flex-col gap-1 pl-5">
          {pick.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ChooseAnother({ o }: { o: OpportunityDetail }) {
  const pool = useCandidates("active", true);
  const choose = useChooseCandidate(o.id);
  // With nothing picked yet, the select says so rather than showing blank.
  const none: Record<string, string> = o.candidate ? {} : { "": "Select a candidate" };
  const items: Record<string, string> = {
    ...none,
    ...Object.fromEntries((pool.data ?? []).map((c) => [c.id, c.headline])),
  };
  if (!pool.data || pool.data.length === 0) return null;
  return (
    <div className="flex items-center gap-2">
      <span className="text-muted-foreground">Choose another</span>
      <OptionSelect
        className="w-full max-w-md"
        items={items}
        value={o.candidate?.candidate_id ?? ""}
        onChange={(id) =>
          id !== "" &&
          id !== o.candidate?.candidate_id &&
          choose.mutate(id, {
            onSuccess: () => toast.success("Candidate chosen"),
            onError: (error) => toast.error(error.message),
          })
        }
      />
    </div>
  );
}

// The anonymised candidate this opportunity's outreach leads with. Only when
// people features are on; picking runs the candidate_match run.
export function CandidateCard({ o, matching }: { o: OpportunityDetail; matching: boolean }) {
  const me = useMe(true);
  const match = useMatchCandidate(o.id, o.project_id);
  if (!me.data?.people_features) return null;

  function start() {
    match.mutate(undefined, {
      onError: (error) =>
        toast.error(
          isApiError(error) && error.status === 409
            ? "A candidate match is already running in this project"
            : error.message,
        ),
    });
  }

  const busy = matching || match.isPending;
  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle>Candidate to lead with</CardTitle>
        <Button
          variant={o.candidate ? "outline" : "default"}
          size="sm"
          disabled={busy}
          onClick={start}
          title="Shortlists the pool by sector, seniority and title, then the AI picks one"
        >
          {busy ? "Matching…" : o.candidate ? "Pick again" : "Pick candidate"}
        </Button>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {o.candidate ? (
          <Pick pick={o.candidate} />
        ) : (
          <p className="text-muted-foreground">
            {busy
              ? "Shortlisting the pool and picking the strongest profile…"
              : "Pick the anonymised candidate whose profile would most interest the hiring manager."}
          </p>
        )}
        <ChooseAnother o={o} />
        <p className="text-xs text-muted-foreground">
          From the{" "}
          <Link href="/candidates" className="underline">
            candidate pool
          </Link>
          : fictional, anonymised profiles.
        </p>
      </CardContent>
    </Card>
  );
}
