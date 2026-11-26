"use client";

import Link from "next/link";
import { useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  STAGE_LABELS,
  STAGES,
  useHiringManagerRun,
  useProjectOpportunities,
  type Opportunity,
} from "@/features/opportunities/api";
import { pursuedLabel } from "@/features/opportunities/format";
import { HiringManagerSummary } from "@/features/opportunities/hiring-manager";
import { StageBadge } from "@/features/opportunities/stage-badge";
import { formatDate } from "@/lib/dates";

function Row({ o, working }: { o: Opportunity; working: boolean }) {
  return (
    <TableRow>
      <TableCell className="font-medium">
        <Link
          href={`/companies/${o.company_id}?project=${o.project_id}`}
          className="hover:underline"
        >
          {o.company_name}
        </Link>
      </TableCell>
      <TableCell className="whitespace-normal">
        <Link href={`/opportunities/${o.id}`} className="hover:underline">
          {pursuedLabel(o)}
        </Link>
        {!o.vacancy_id && (
          <Badge variant="outline" className="ml-2">
            No vacancy yet
          </Badge>
        )}
      </TableCell>
      <TableCell>
        <HiringManagerSummary opportunity={o} working={working} />
      </TableCell>
      <TableCell>
        <StageBadge stage={o.stage} />
      </TableCell>
      <TableCell className="whitespace-nowrap text-muted-foreground tabular-nums">
        {formatDate(o.created_at)}
      </TableCell>
    </TableRow>
  );
}

// Roles and news this project is pursuing, newest first, each with its
// likely hiring manager. Rows open the opportunity page.
export function PipelineTab({ projectId }: { projectId: string }) {
  const opportunities = useProjectOpportunities(projectId);
  const working = useHiringManagerRun(projectId);
  const [stage, setStage] = useState<Opportunity["stage"] | "all">("all");
  const all = opportunities.data ?? [];
  const shown = stage === "all" ? all : all.filter((o) => o.stage === stage);
  const counts = new Map(STAGES.map((s) => [s, all.filter((o) => o.stage === s).length]));
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        Roles and news you chose to pursue. The likely hiring manager is a role, never a named
        person: who would own the hire at a company like this.
      </p>
      {opportunities.isPending && <p className="text-muted-foreground">Loading pipeline…</p>}
      {opportunities.error && <p className="text-destructive">{opportunities.error.message}</p>}
      {opportunities.data?.length === 0 && (
        <p className="text-muted-foreground">
          Nothing in the pipeline yet. Use Pursue on a role in Vacancies, or on news in Signals.
        </p>
      )}
      {all.length > 0 && (
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by stage">
          <Button
            size="sm"
            variant={stage === "all" ? "default" : "outline"}
            aria-pressed={stage === "all"}
            onClick={() => setStage("all")}
          >
            All {all.length}
          </Button>
          {STAGES.filter((s) => counts.get(s)).map((s) => (
            <Button
              key={s}
              size="sm"
              variant={stage === s ? "default" : "outline"}
              aria-pressed={stage === s}
              onClick={() => setStage(s)}
            >
              {STAGE_LABELS[s]} {counts.get(s)}
            </Button>
          ))}
        </div>
      )}
      {all.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Company</TableHead>
              <TableHead>Pursuing</TableHead>
              <TableHead>Likely hiring manager</TableHead>
              <TableHead>Stage</TableHead>
              <TableHead>Added</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((o) => (
              <Row key={o.id} o={o} working={working} />
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
