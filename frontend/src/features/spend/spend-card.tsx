"use client";

import Link from "next/link";

import { Card, CardContent } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { timeAgo } from "@/features/activity/format";
import { useSpendSummary, type SpendSummary } from "@/features/spend/api";
import { capShare, capTone, dollars, spendKindLabel } from "@/features/spend/format";
import { ExternalLink } from "@/lib/links";
import { cn } from "@/lib/utils";

const TONE_BAR = { ok: "bg-emerald-500", near: "bg-amber-500", over: "bg-destructive" };

function Meter({ summary }: { summary: SpendSummary }) {
  const spent = summary.spent_dollars;
  const cap = summary.monthly_budget_dollars;
  const tone = capTone(spent, cap);
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p>
          <span className="text-2xl font-semibold tabular-nums">{dollars(spent)}</span>{" "}
          <span className="text-muted-foreground">of {dollars(cap)} this month</span>
        </p>
        {summary.estimated_dollars > 0 && (
          <p className="text-xs text-muted-foreground">
            {dollars(summary.estimated_dollars)} of it is our estimate, not Exa&apos;s figure
          </p>
        )}
      </div>
      <div
        className="h-2 w-full overflow-hidden rounded-full bg-muted"
        role="meter"
        aria-label="Exa spend this month against the cap"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={capShare(spent, cap)}
      >
        <div
          className={cn("h-full rounded-full", TONE_BAR[tone])}
          style={{ width: `${capShare(spent, cap)}%` }}
        />
      </div>
      {tone === "over" && (
        <p className="text-sm text-destructive">
          The cap is reached: discovery, company details and news runs stop before calling Exa
          until next month or until an admin raises the cap in Settings.
        </p>
      )}
    </div>
  );
}

function Breakdown({ title, rows }: { title: string; rows: { label: string; dollars: number; calls: number }[] }) {
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1">
      <h3 className="text-xs font-medium text-muted-foreground">{title}</h3>
      {rows.length === 0 ? (
        <p className="text-muted-foreground">Nothing yet.</p>
      ) : (
        <ul className="flex flex-col gap-0.5">
          {rows.map((row) => (
            <li key={row.label} className="flex justify-between gap-3">
              <span className="truncate">{row.label}</span>
              <span className="shrink-0 tabular-nums text-muted-foreground">
                {dollars(row.dollars)} · {row.calls} {row.calls === 1 ? "call" : "calls"}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RecentCalls({ calls }: { calls: SpendSummary["recent"] }) {
  if (calls.length === 0) return null;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Call</TableHead>
          <TableHead>Project</TableHead>
          <TableHead className="text-right">Cost</TableHead>
          <TableHead>When</TableHead>
          <TableHead />
        </TableRow>
      </TableHeader>
      <TableBody>
        {calls.map((call) => (
          <TableRow key={call.id}>
            <TableCell>
              {spendKindLabel(call.kind)}
              <span className="text-muted-foreground"> · {call.status}</span>
            </TableCell>
            <TableCell>
              {call.project_id && call.run_id ? (
                <Link
                  className="underline-offset-4 hover:underline"
                  href={`/projects/${call.project_id}?tab=runs&run=${call.run_id}`}
                >
                  {call.project_name ?? "Project"}
                </Link>
              ) : (
                (call.project_name ?? "-")
              )}
            </TableCell>
            <TableCell className="text-right tabular-nums">
              {dollars(call.cost_dollars)}
              {call.cost_source === "estimate" && (
                <span className="text-muted-foreground" title="Our estimate: Exa reported no cost">
                  {" "}
                  est.
                </span>
              )}
            </TableCell>
            <TableCell className="text-muted-foreground">{timeAgo(call.created_at)}</TableCell>
            <TableCell>
              {call.dashboard_url && <ExternalLink href={call.dashboard_url}>Exa</ExternalLink>}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

// This month's Exa spend for the org: the cap, where it went and the last calls.
export function SpendCard() {
  const summary = useSpendSummary();
  if (summary.isPending) return <p className="text-sm text-muted-foreground">Loading spend…</p>;
  if (summary.error) return <p className="text-sm text-destructive">{summary.error.message}</p>;
  const data = summary.data;

  return (
    <Card>
      <CardContent className="flex flex-col gap-4 text-sm">
        <Meter summary={data} />
        <div className="flex flex-col gap-4 sm:flex-row">
          <Breakdown
            title="By kind"
            rows={data.by_kind.map((line) => ({ ...line, label: spendKindLabel(line.kind) }))}
          />
          <Breakdown
            title="By project"
            rows={data.by_project.map((line) => ({
              ...line,
              label: line.project_name ?? "No project",
            }))}
          />
        </div>
        <RecentCalls calls={data.recent} />
        <p className="text-xs text-muted-foreground">
          Figures are Exa&apos;s cost estimates, or ours where Exa reports none, and Exa&apos;s
          billing lags by a few hours. The Exa dashboard is the record.
        </p>
      </CardContent>
    </Card>
  );
}
