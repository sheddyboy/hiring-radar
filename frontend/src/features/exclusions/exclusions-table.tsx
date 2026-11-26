"use client";

import { useState } from "react";
import { toast } from "sonner";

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
  CATEGORY_LABELS,
  KIND_LABELS,
  useRemoveExclusion,
  type Exclusion,
} from "@/features/exclusions/api";
import { formatDate } from "@/lib/dates";

// Two clicks to delete, without a browser confirm(): removing an exclusion can
// put an existing client back into discovery.
function DeleteButton({ exclusion }: { exclusion: Exclusion }) {
  const remove = useRemoveExclusion();
  const [armed, setArmed] = useState(false);
  if (!armed) {
    return (
      <Button variant="ghost" size="sm" onClick={() => setArmed(true)}>
        Delete
      </Button>
    );
  }
  return (
    <div className="flex justify-end gap-1">
      <Button
        variant="destructive"
        size="sm"
        disabled={remove.isPending}
        onClick={() =>
          remove.mutate(exclusion.id, {
            onSuccess: () => toast.success(`Removed ${exclusion.value}`),
            onError: (err) => {
              toast.error(err.message);
              setArmed(false);
            },
          })
        }
      >
        Confirm
      </Button>
      <Button variant="ghost" size="sm" onClick={() => setArmed(false)}>
        Cancel
      </Button>
    </div>
  );
}

export function ExclusionsTable({
  exclusions,
  canDelete,
}: {
  exclusions: Exclusion[];
  canDelete: boolean;
}) {
  return (
    <Table className="table-fixed">
      <TableHeader>
        <TableRow>
          <TableHead>Value</TableHead>
          <TableHead className="w-36">Kind</TableHead>
          <TableHead className="w-36">Category</TableHead>
          <TableHead>Reason</TableHead>
          <TableHead className="w-28">Added</TableHead>
          {canDelete && <TableHead className="w-44" />}
        </TableRow>
      </TableHeader>
      <TableBody>
        {exclusions.map((exclusion) => (
          <TableRow key={exclusion.id}>
            <TableCell className="whitespace-normal font-medium">{exclusion.value}</TableCell>
            <TableCell>{KIND_LABELS[exclusion.kind]}</TableCell>
            <TableCell>{CATEGORY_LABELS[exclusion.category]}</TableCell>
            <TableCell className="whitespace-normal text-muted-foreground">
              {exclusion.reason ?? "-"}
            </TableCell>
            <TableCell>{formatDate(exclusion.created_at)}</TableCell>
            {canDelete && (
              <TableCell className="text-right">
                <DeleteButton exclusion={exclusion} />
              </TableCell>
            )}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
