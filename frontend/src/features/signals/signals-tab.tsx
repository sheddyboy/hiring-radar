"use client";

import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  SIGNAL_KIND_LABELS,
  useProjectSignals,
  type ProjectSignal,
  type SignalKind,
  type SignalPeriod,
} from "@/features/signals/api";
import { PursueButton } from "@/features/opportunities/pursue-button";
import { FilterSelect } from "@/features/vacancies/vacancies-tab";
import { ExternalLink, safeHref } from "@/lib/links";
import { formatDate } from "@/lib/dates";

const PERIODS: Record<string, string> = {
  "30": "Last 30 days",
  "90": "Last 90 days",
  "365": "Last 12 months",
};
const KINDS: Record<string, string> = { all: "All kinds", ...SIGNAL_KIND_LABELS };

function Roles({ count }: { count: number }) {
  // No relevant open role yet: a lead before the vacancy is posted.
  if (count === 0) return <Badge variant="secondary">No relevant roles</Badge>;
  return (
    <span className="text-sm text-muted-foreground tabular-nums">
      {count} relevant {count === 1 ? "role" : "roles"}
    </span>
  );
}

function SignalRow({ projectId, signal }: { projectId: string; signal: ProjectSignal }) {
  const href = safeHref(signal.source_url);
  return (
    <TableRow>
      <TableCell className="whitespace-nowrap text-muted-foreground tabular-nums">
        {formatDate(signal.published_at)}
      </TableCell>
      <TableCell>
        <Badge variant="outline">{SIGNAL_KIND_LABELS[signal.kind]}</Badge>
      </TableCell>
      <TableCell className="font-medium">
        <Link
          href={`/companies/${signal.company_id}?project=${projectId}`}
          className="hover:underline"
        >
          {signal.company_name}
        </Link>
      </TableCell>
      <TableCell className="whitespace-normal">
        {signal.summary}
        {href && (
          <span className="ml-2 text-xs">
            <ExternalLink href={href}>source</ExternalLink>
          </span>
        )}
      </TableCell>
      <TableCell className="whitespace-nowrap">
        <Roles count={signal.relevant_roles} />
      </TableCell>
      <TableCell className="text-right">
        <PursueButton projectId={projectId} signalId={signal.id} />
      </TableCell>
    </TableRow>
  );
}

// News at the project's companies, newest first. "No relevant roles only"
// leaves the companies with news but nothing open to pitch for yet.
export function SignalsTab({ projectId }: { projectId: string }) {
  const [days, setDays] = useState<string>("90");
  const [kind, setKind] = useState<string>("all");
  const [withoutRoles, setWithoutRoles] = useState(false);
  const signals = useProjectSignals(projectId, {
    days: Number(days) as SignalPeriod,
    kind: kind === "all" ? null : (kind as SignalKind),
    withoutRoles,
  });
  const filtered = kind !== "all" || withoutRoles;
  const count = signals.data?.length ?? 0;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <FilterSelect label="Period" items={PERIODS} value={days} onChange={setDays} />
        <FilterSelect label="Filter by kind" items={KINDS} value={kind} onChange={setKind} />
        <div className="flex items-center gap-2">
          <Checkbox
            id="without-roles"
            checked={withoutRoles}
            onCheckedChange={(checked) => setWithoutRoles(checked === true)}
          />
          <Label htmlFor="without-roles">No relevant roles only</Label>
        </div>
        {signals.data && (
          <span className="text-sm text-muted-foreground">
            {count} {count === 1 ? "signal" : "signals"}
          </span>
        )}
      </div>
      <p className="text-sm text-muted-foreground">
        Funding, expansion and leadership news at this project&apos;s companies. Relevant roles are
        open roles this project scored 50 or more; a company with none is a lead before the vacancy
        is posted.
      </p>
      {signals.isPending && <p className="text-muted-foreground">Loading signals…</p>}
      {signals.error && <p className="text-destructive">{signals.error.message}</p>}
      {signals.data?.length === 0 && (
        <p className="text-muted-foreground">
          {filtered
            ? "No signals match these filters."
            : "No news signals in this period. Check news on the Runs tab looks for funding, expansion and leadership news at monitored companies."}
        </p>
      )}
      {signals.data && signals.data.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Date</TableHead>
              <TableHead>Kind</TableHead>
              <TableHead>Company</TableHead>
              <TableHead>News</TableHead>
              <TableHead>Roles</TableHead>
              <TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {signals.data.map((signal) => (
              <SignalRow key={signal.id} projectId={projectId} signal={signal} />
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
