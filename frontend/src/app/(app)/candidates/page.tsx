"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { useCandidates } from "@/features/candidates/api";
import { CandidateDialog } from "@/features/candidates/candidate-dialog";
import { CandidatesTable } from "@/features/candidates/candidates-table";
import { OptionSelect } from "@/features/companies/option-select";
import { useMe } from "@/lib/auth";

const VIEWS = { active: "Active", archived: "Archived" };

// The anonymised candidate pool outreach leads with. Only for a demo org with
// people features on; anyone else is told it is not available.
export default function CandidatesPage() {
  const me = useMe(true);
  const allowed = me.data?.people_features ?? false;
  const [view, setView] = useState<"active" | "archived">("active");
  const candidates = useCandidates(view, allowed);

  if (me.isPending) return <p className="text-muted-foreground">Loading…</p>;
  if (!allowed) {
    return (
      <p className="text-muted-foreground">
        The candidate pool is only available in the demo workspace.
      </p>
    );
  }
  const canEdit = (c: { created_by: string | null }) =>
    me.data?.role === "admin" || c.created_by === me.data?.user_id;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">Candidates</h1>
        <div className="ml-auto flex items-center gap-2">
          <OptionSelect className="w-36" items={VIEWS} value={view} onChange={setView} />
          <CandidateDialog trigger={<Button />}>Add candidate</CandidateDialog>
        </div>
      </div>
      <p className="text-sm text-muted-foreground">
        Anonymised profiles your outreach leads with: a career, never a name or contact details.
        Each opportunity picks the most relevant one. Demo workspace only; every profile here is
        fictional.
      </p>
      {candidates.isPending && <p className="text-muted-foreground">Loading candidates…</p>}
      {candidates.error && <p className="text-destructive">{candidates.error.message}</p>}
      {candidates.data?.length === 0 && (
        <p className="text-muted-foreground">
          {view === "active" ? "No candidates yet. Add one to start." : "No archived candidates."}
        </p>
      )}
      {candidates.data && candidates.data.length > 0 && (
        <CandidatesTable candidates={candidates.data} canEdit={canEdit} />
      )}
    </div>
  );
}
