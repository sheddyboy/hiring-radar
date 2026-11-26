"use client";

import { toast } from "sonner";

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
  AVAILABILITY_LABELS,
  useSetCandidateStatus,
  type Candidate,
} from "@/features/candidates/api";
import { CandidateDialog } from "@/features/candidates/candidate-dialog";
import { SENIORITY_LABELS } from "@/features/vacancies/api";

function Row({ c, canEdit }: { c: Candidate; canEdit: boolean }) {
  const setStatus = useSetCandidateStatus(c.id);
  const archived = c.status === "archived";
  function toggle() {
    setStatus.mutate(archived ? "restore" : "archive", {
      onSuccess: () => toast.success(archived ? "Candidate restored" : "Candidate archived"),
      onError: (error) => toast.error(error.message),
    });
  }
  return (
    <TableRow>
      <TableCell className="whitespace-normal">
        <div className="font-medium">{c.headline}</div>
        {c.achievements.length > 0 && (
          <div className="text-xs text-muted-foreground">{c.achievements[0]}</div>
        )}
      </TableCell>
      <TableCell>
        {c.current_title}
        <div className="text-xs text-muted-foreground">{SENIORITY_LABELS[c.seniority]}</div>
      </TableCell>
      <TableCell className="whitespace-normal">{c.sectors.join(", ") || "-"}</TableCell>
      <TableCell>
        <Badge variant={c.availability === "available" ? "secondary" : "outline"}>
          {AVAILABILITY_LABELS[c.availability]}
        </Badge>
      </TableCell>
      <TableCell className="text-right">
        {canEdit && (
          <div className="flex justify-end gap-2">
            {!archived && (
              <CandidateDialog candidate={c} trigger={<Button variant="ghost" size="sm" />}>
                Edit
              </CandidateDialog>
            )}
            <Button variant="ghost" size="sm" disabled={setStatus.isPending} onClick={toggle}>
              {archived ? "Restore" : "Archive"}
            </Button>
          </div>
        )}
      </TableCell>
    </TableRow>
  );
}

type Props = { candidates: Candidate[]; canEdit: (c: Candidate) => boolean };

export function CandidatesTable({ candidates, canEdit }: Props) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Profile</TableHead>
          <TableHead className="w-48">Title</TableHead>
          <TableHead className="w-48">Sectors</TableHead>
          <TableHead className="w-32">Availability</TableHead>
          <TableHead className="w-40" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {candidates.map((c) => (
          <Row key={c.id} c={c} canEdit={canEdit(c)} />
        ))}
      </TableBody>
    </Table>
  );
}
