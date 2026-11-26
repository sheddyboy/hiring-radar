"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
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
  canChange,
  useDeleteTemplate,
  useUpdateTemplate,
  type Template,
} from "@/features/templates/api";
import { formatDate } from "@/lib/dates";

function summary(template: Template): string {
  const { sectors = [], locations = [] } = template.criteria;
  return [...sectors.slice(0, 3), ...locations.slice(0, 2)].join(", ");
}

function RenameDialog({ template }: { template: Template }) {
  const update = useUpdateTemplate();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(template.name);
  const [error, setError] = useState<string | null>(null);

  function change(next: boolean) {
    setOpen(next);
    if (next) {
      setName(template.name);
      setError(null);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    update.mutate(
      { id: template.id, body: { name: name.trim() } },
      {
        onSuccess: () => {
          toast.success("Template renamed");
          change(false);
        },
        onError: (e) => setError(e.message),
      },
    );
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger render={<Button variant="ghost" size="sm" />}>Rename</DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Rename template</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`rename-${template.id}`}>Name</Label>
            <Input
              id={`rename-${template.id}`}
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
            />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="submit" disabled={update.isPending || !name.trim()}>
              {update.isPending ? "Saving…" : "Rename"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

// Two clicks to delete, without a browser confirm(), as on the exclusions page.
function DeleteButton({ template }: { template: Template }) {
  const remove = useDeleteTemplate();
  const [armed, setArmed] = useState(false);
  if (!armed) {
    return (
      <Button variant="ghost" size="sm" onClick={() => setArmed(true)}>
        Delete
      </Button>
    );
  }
  return (
    <>
      <Button
        variant="destructive"
        size="sm"
        disabled={remove.isPending}
        onClick={() =>
          remove.mutate(template.id, {
            onSuccess: () => toast.success(`Deleted ${template.name}`),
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
    </>
  );
}

export function TemplatesTable({
  templates,
  me,
}: {
  templates: Template[];
  me: { user_id: string; role: string } | undefined;
}) {
  return (
    <Table className="table-fixed">
      <TableHeader>
        <TableRow>
          <TableHead className="w-56">Name</TableHead>
          <TableHead>Criteria</TableHead>
          <TableHead className="w-40">Created by</TableHead>
          <TableHead className="w-28">Updated</TableHead>
          <TableHead className="w-48" />
        </TableRow>
      </TableHeader>
      <TableBody>
        {templates.map((template) => (
          <TableRow key={template.id}>
            <TableCell className="whitespace-normal font-medium">{template.name}</TableCell>
            <TableCell className="whitespace-normal text-muted-foreground">
              <span className="line-clamp-2">{template.criteria.description}</span>
              {summary(template) && <span className="text-xs">{summary(template)}</span>}
            </TableCell>
            <TableCell>{template.created_by_name}</TableCell>
            <TableCell>{formatDate(template.updated_at)}</TableCell>
            <TableCell>
              {canChange(template, me) && (
                <div className="flex justify-end gap-1">
                  <RenameDialog template={template} />
                  <DeleteButton template={template} />
                </div>
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
