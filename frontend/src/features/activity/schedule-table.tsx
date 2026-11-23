import Link from "next/link";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { CompanySchedule, ProjectSchedule, ScheduleItem } from "@/features/activity/api";
import { pausedLabel, scheduleLabel, timeAgo } from "@/features/activity/format";
import { formatTime } from "@/features/runs/format";
import { COMPANY_REFRESH_LABELS, type CompanyRefreshFrequency } from "@/features/companies/api";
import { REFRESH_LABELS } from "@/features/settings/format";

function Cell({ item, paused }: { item: ScheduleItem; paused: boolean }) {
  // Paused (SCHEDULES_ENABLED=false): show what the check would do, greyed.
  const showPaused = paused && (item.state === "due" || item.state === "scheduled");
  return (
    <TableCell>
      <div className="flex flex-col">
        {showPaused ? (
          <span>
            Paused <span className="text-muted-foreground">· {pausedLabel(item)}</span>
          </span>
        ) : (
          <span>{scheduleLabel(item)}</span>
        )}
        <span className="text-xs text-muted-foreground">
          {REFRESH_LABELS[item.frequency] ?? item.frequency}
          {item.frequency !== "manual" &&
            `${item.frequency.startsWith("every_") ? " from" : " at"} ${item.run_time}`}
          {item.frequency_inherited && item.run_time_inherited
            ? " (org default)"
            : (item.frequency_inherited || item.run_time_inherited) && " (partly org default)"}
          {item.last_run_at && (
            <span title={formatTime(item.last_run_at)}> · last run {timeAgo(item.last_run_at)}</span>
          )}
        </span>
      </div>
    </TableCell>
  );
}

type Props = { schedule: ProjectSchedule[]; paused?: boolean };

export function ScheduleTable({ schedule, paused = false }: Props) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Project</TableHead>
          <TableHead>Discovery</TableHead>
          <TableHead>Vacancy refresh</TableHead>
          <TableHead>News signals</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {schedule.map((row) => (
          <TableRow key={row.project_id}>
            <TableCell className="font-medium">
              <Link href={`/projects/${row.project_id}?tab=runs`} className="hover:underline">
                {row.project_name}
              </Link>
            </TableCell>
            <Cell item={row.discovery} paused={paused} />
            <Cell item={row.refresh} paused={paused} />
            <Cell item={row.signals} paused={paused} />
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

type CompanyProps = { schedule: CompanySchedule[]; paused?: boolean };

// Companies refreshed on their own schedule, on the org's run time.
export function CompanyScheduleTable({ schedule, paused = false }: CompanyProps) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Company</TableHead>
          <TableHead>Vacancy refresh</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {schedule.map((row) => {
          const showPaused = paused && (row.state === "due" || row.state === "scheduled");
          const label =
            COMPANY_REFRESH_LABELS[row.frequency as CompanyRefreshFrequency] ?? row.frequency;
          return (
            <TableRow key={row.company_id}>
              <TableCell className="font-medium">
                <Link href={`/companies/${row.company_id}`} className="hover:underline">
                  {row.company_name}
                </Link>
              </TableCell>
              <TableCell>
                <div className="flex flex-col">
                  {showPaused ? (
                    <span>
                      Paused <span className="text-muted-foreground">· {pausedLabel(row)}</span>
                    </span>
                  ) : (
                    <span>{scheduleLabel(row)}</span>
                  )}
                  <span className="text-xs text-muted-foreground">
                    {label} from {row.run_time} (org run time)
                    {row.last_run_at && (
                      <span title={formatTime(row.last_run_at)}>
                        {" "}
                        · last checked {timeAgo(row.last_run_at)}
                      </span>
                    )}
                  </span>
                </div>
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
