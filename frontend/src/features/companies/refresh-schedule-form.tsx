"use client";

import { toast } from "sonner";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  COMPANY_REFRESH_LABELS,
  useSetRefreshSchedule,
  type CompanyDetail,
  type CompanyRefreshFrequency,
} from "@/features/companies/api";
import { lastChecked, refreshStatus } from "@/features/companies/refresh-format";
import { formatTime } from "@/features/runs/format";

// A priority account can be refreshed more often than its projects. Saved on
// change, like a status select.
export function RefreshScheduleForm({ company }: { company: CompanyDetail }) {
  const setSchedule = useSetRefreshSchedule(company.id);

  function change(value: CompanyRefreshFrequency) {
    if (value === company.refresh_frequency) return;
    setSchedule.mutate(value, {
      onSuccess: () => toast.success(`Refresh schedule: ${COMPANY_REFRESH_LABELS[value]}`),
      onError: (err) => toast.error(err.message),
    });
  }

  return (
    <div className="flex flex-col gap-3">
      <Select
        items={COMPANY_REFRESH_LABELS}
        value={company.refresh_frequency}
        onValueChange={(value) => value && change(value as CompanyRefreshFrequency)}
        disabled={setSchedule.isPending}
      >
        <SelectTrigger aria-label="Refresh schedule" className="w-48">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {Object.entries(COMPANY_REFRESH_LABELS).map(([value, label]) => (
            <SelectItem key={value} value={value}>
              {label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <p className="text-sm">
        {refreshStatus(company)}{" "}
        <span
          className="text-muted-foreground"
          title={company.last_refreshed_at ? formatTime(company.last_refreshed_at) : undefined}
        >
          {lastChecked(company.last_refreshed_at)}.
        </span>
      </p>
      <p className="text-xs text-muted-foreground">
        Its own schedule counts from the org&apos;s run time, refreshes only this company, and scores
        its new roles in every project monitoring it. Nothing is queued while schedules are off.
      </p>
    </div>
  );
}
