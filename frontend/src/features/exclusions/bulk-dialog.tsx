"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  CATEGORY_LABELS,
  KIND_LABELS,
  useAddExclusions,
  type ExclusionCategory,
  type ExclusionKind,
} from "@/features/exclusions/api";
import { KindSelect } from "@/features/exclusions/kind-select";

const MAX_ITEMS = 1000;

export function BulkDialog() {
  const add = useAddExclusions();
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<ExclusionKind>("domain");
  const [category, setCategory] = useState<ExclusionCategory>("client");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const values = [...new Set(text.split("\n").map((line) => line.trim()).filter(Boolean))];

  function change(next: boolean) {
    setOpen(next);
    if (!next) {
      setText("");
      setError(null);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    add.mutate(
      values.map((value) => ({ kind, category, value })),
      {
        onSuccess: (result) => {
          toast.success(`Added ${result.added}, skipped ${result.skipped} already excluded`);
          change(false);
        },
        onError: (err) => setError(err.message),
      },
    );
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger render={<Button variant="outline" />}>Bulk add</DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Bulk add exclusions</DialogTitle>
            <DialogDescription>
              One value per line, e.g. a client list pasted from a spreadsheet. Values already
              excluded are skipped.
            </DialogDescription>
          </DialogHeader>
          <div className="flex gap-3">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="bulk-kind">Kind</Label>
              <KindSelect id="bulk-kind" items={KIND_LABELS} value={kind} onChange={setKind} />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="bulk-category">Category</Label>
              <KindSelect
                id="bulk-category"
                items={CATEGORY_LABELS}
                value={category}
                onChange={setCategory}
              />
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="bulk-values">Values</Label>
            <Textarea
              id="bulk-values"
              rows={8}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              {values.length} {values.length === 1 ? "value" : "values"}
              {values.length > MAX_ITEMS && `; at most ${MAX_ITEMS} at a time`}
            </p>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button
              type="submit"
              disabled={add.isPending || values.length === 0 || values.length > MAX_ITEMS}
            >
              {add.isPending ? "Adding…" : `Add ${values.length}`}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
