"use client";

import { Badge } from "@/components/ui/badge";
import { CONFIDENCE_LABELS, type Opportunity } from "@/features/opportunities/api";
import { awaitingRole } from "@/features/opportunities/format";

type Props = { opportunity: Opportunity; working: boolean };

// The likely hiring manager as a role with its confidence, or why it is blank.
export function HiringManagerSummary({ opportunity: o, working }: Props) {
  if (awaitingRole(o)) {
    return (
      <span className="text-sm text-muted-foreground">
        {working ? "Working out the likely hiring manager…" : "Not worked out yet"}
      </span>
    );
  }
  if (!o.hiring_manager_role) return <span className="text-muted-foreground">-</span>;
  return (
    <span className="flex flex-wrap items-center gap-2">
      <span className="font-medium">{o.hiring_manager_role}</span>
      {o.hiring_manager_source === "consultant" ? (
        <Badge variant="outline">Set by a consultant</Badge>
      ) : (
        o.hiring_manager_confidence && (
          <Badge variant={o.hiring_manager_confidence === "high" ? "secondary" : "outline"}>
            {CONFIDENCE_LABELS[o.hiring_manager_confidence]}
          </Badge>
        )
      )}
    </span>
  );
}
