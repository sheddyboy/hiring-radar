"use client";

import { useState, type FormEvent } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useSaveExaBudget, type ExaBudget } from "@/features/spend/api";
import { dollars, parseCap } from "@/features/spend/format";

// The org's monthly Exa cap. Read-only unless canEdit (admins). Blank saves the default.
export function BudgetForm({ initial, canEdit }: { initial: ExaBudget; canEdit: boolean }) {
  const save = useSaveExaBudget();
  const [value, setValue] = useState(
    initial.is_default ? "" : String(initial.monthly_budget_dollars),
  );
  const parsed = parseCap(value);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (parsed === "invalid") return;
    save.mutate(parsed, {
      onSuccess: (saved) =>
        toast.success(`Exa monthly budget set to ${dollars(saved.monthly_budget_dollars)}`),
      onError: (error) => toast.error(error.message),
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <div className="flex max-w-xs flex-col gap-1.5">
        <Label htmlFor="exa_budget">Monthly cap (US dollars)</Label>
        <Input
          id="exa_budget"
          inputMode="decimal"
          placeholder={`${initial.default_dollars} (default)`}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          disabled={!canEdit}
          aria-invalid={parsed === "invalid"}
        />
        <p className="text-xs text-muted-foreground">
          {parsed === "invalid"
            ? "Enter an amount from 0 to 10,000, or leave it blank for the default."
            : `Leave blank for the default of ${dollars(initial.default_dollars)}. Counted per calendar month, UK time.`}
        </p>
      </div>
      {canEdit ? (
        <div>
          <Button type="submit" disabled={save.isPending || parsed === "invalid"}>
            {save.isPending ? "Saving…" : "Save budget"}
          </Button>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">Only an admin can change this.</p>
      )}
    </form>
  );
}
