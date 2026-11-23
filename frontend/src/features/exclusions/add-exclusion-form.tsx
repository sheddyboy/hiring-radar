"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  CATEGORY_LABELS,
  KIND_LABELS,
  useAddExclusion,
  type ExclusionCategory,
  type ExclusionKind,
} from "@/features/exclusions/api";
import { KindSelect } from "@/features/exclusions/kind-select";

export function AddExclusionForm() {
  const add = useAddExclusion();
  const [kind, setKind] = useState<ExclusionKind>("domain");
  const [category, setCategory] = useState<ExclusionCategory>("client");
  const [value, setValue] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    add.mutate(
      { kind, category, value: value.trim(), reason: reason.trim() || null },
      {
        onSuccess: (row) => {
          toast.success(`Excluded ${row.value}`);
          setValue("");
          setReason("");
        },
        onError: (err) => setError(err.message),
      },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <div className="flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="exclusion-kind">Kind</Label>
          <KindSelect id="exclusion-kind" items={KIND_LABELS} value={kind} onChange={setKind} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="exclusion-value">{kind === "domain" ? "Domain or URL" : "Company name"}</Label>
          <Input
            id="exclusion-value"
            className="w-64"
            value={value}
            onChange={(e) => {
              setValue(e.target.value);
              setError(null);
            }}
            required
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="exclusion-category">Category</Label>
          <KindSelect
            id="exclusion-category"
            items={CATEGORY_LABELS}
            value={category}
            onChange={setCategory}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="exclusion-reason">Reason (optional)</Label>
          <Input
            id="exclusion-reason"
            className="w-64"
            placeholder="e.g. retained search until March"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </div>
        <Button type="submit" disabled={add.isPending}>
          Add
        </Button>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </form>
  );
}
