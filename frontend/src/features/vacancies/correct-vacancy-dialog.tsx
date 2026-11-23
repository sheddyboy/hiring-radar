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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { OptionSelect } from "@/features/companies/option-select";
import {
  MANUAL_SOURCE,
  SENIORITY_LABELS,
  WORKPLACE_LABELS,
  useCorrectVacancy,
  useResetCorrections,
  type Seniority,
  type VacancyCorrection,
  type WorkplaceModel,
} from "@/features/vacancies/api";
import type { Schemas } from "@/lib/api";

type Vacancy = Schemas["VacancyOut"];
type Form = {
  title: string;
  location: string;
  workplace_model: WorkplaceModel | "none";
  employment_type: string;
  seniority: Seniority;
  closes_at: string;
  status: "possibly_live" | "closed";
};

const WORKPLACE_OPTIONS = { none: "Not set", ...WORKPLACE_LABELS };
const MANUAL_STATUS = { possibly_live: "Possibly live", closed: "Closed" };

// Dates are edited as yyyy-mm-dd and sent as midnight UTC.
function toDateInput(value: string | null): string {
  return value ? value.slice(0, 10) : "";
}

function formFrom(vacancy: Vacancy): Form {
  return {
    title: vacancy.title,
    location: vacancy.location ?? "",
    workplace_model: vacancy.workplace_model ?? "none",
    employment_type: vacancy.employment_type ?? "",
    seniority: (vacancy.seniority as Seniority | null) ?? "mid",
    closes_at: toDateInput(vacancy.closes_at),
    status: vacancy.status === "closed" ? "closed" : "possibly_live",
  };
}

// Only fields the consultant changed are sent, so untouched fields keep
// following the source.
function changes(vacancy: Vacancy, before: Form, after: Form): VacancyCorrection {
  const body: VacancyCorrection = {};
  if (after.title.trim() !== before.title) body.title = after.title.trim();
  if (after.location.trim() !== before.location) body.location = after.location.trim() || null;
  if (after.workplace_model !== before.workplace_model) {
    body.workplace_model = after.workplace_model === "none" ? null : after.workplace_model;
  }
  if (after.employment_type.trim() !== before.employment_type) {
    body.employment_type = after.employment_type.trim() || null;
  }
  if (after.seniority !== before.seniority) body.seniority = after.seniority;
  if (after.closes_at !== before.closes_at) {
    body.closes_at = after.closes_at ? `${after.closes_at}T00:00:00Z` : null;
  }
  if (vacancy.source === MANUAL_SOURCE && after.status !== before.status) {
    body.status = after.status;
  }
  return body;
}

export function CorrectVacancyDialog({ vacancy }: { vacancy: Vacancy }) {
  const correct = useCorrectVacancy();
  const reset = useResetCorrections();
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState(() => formFrom(vacancy));
  const [error, setError] = useState<string | null>(null);
  const manual = vacancy.source === MANUAL_SOURCE;
  const corrected = vacancy.corrected_fields ?? [];

  function change(next: boolean) {
    setOpen(next);
    if (next) setValues(formFrom(vacancy));
    setError(null);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const body = changes(vacancy, formFrom(vacancy), values);
    if (Object.keys(body).length === 0) return change(false);
    correct.mutate(
      { vacancyId: vacancy.id, ...body },
      {
        onSuccess: () => {
          toast.success("Role corrected");
          change(false);
        },
        onError: (err) => setError(err.message),
      },
    );
  }

  function undo() {
    reset.mutate(vacancy.id, {
      onSuccess: () => {
        toast.success("Back to the source's values");
        change(false);
      },
      onError: (err) => setError(err.message),
    });
  }

  const text = (key: "title" | "location" | "employment_type", label: string) => (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={`correct-${key}`}>{label}</Label>
      <Input
        id={`correct-${key}`}
        value={values[key]}
        required={key === "title"}
        onChange={(e) => setValues({ ...values, [key]: e.target.value })}
      />
    </div>
  );

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger render={<Button variant="outline" size="sm" />}>Correct</DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Correct this role</DialogTitle>
            <DialogDescription>
              {manual
                ? "This role was added by hand, so no refresh changes it."
                : "Corrections stay through every refresh. The source's own values are kept underneath, and Reset brings them back."}
            </DialogDescription>
          </DialogHeader>
          {text("title", "Title")}
          {text("location", "Location")}
          <div className="grid grid-cols-2 gap-3">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="correct-workplace">Workplace</Label>
              <OptionSelect
                id="correct-workplace"
                className="w-full"
                items={WORKPLACE_OPTIONS}
                value={values.workplace_model}
                onChange={(workplace_model) => setValues({ ...values, workplace_model })}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="correct-seniority">Seniority</Label>
              <OptionSelect
                id="correct-seniority"
                className="w-full"
                items={SENIORITY_LABELS}
                value={values.seniority}
                onChange={(seniority) => setValues({ ...values, seniority })}
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            {text("employment_type", "Employment type")}
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="correct-closes">Closing date</Label>
              <Input
                id="correct-closes"
                type="date"
                value={values.closes_at}
                onChange={(e) => setValues({ ...values, closes_at: e.target.value })}
              />
            </div>
          </div>
          {manual && (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="correct-status">Status</Label>
              <OptionSelect
                id="correct-status"
                items={MANUAL_STATUS}
                value={values.status}
                onChange={(status) => setValues({ ...values, status })}
              />
            </div>
          )}
          {error && <p className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            {corrected.length > 0 && (
              <Button type="button" variant="ghost" disabled={reset.isPending} onClick={undo}>
                {reset.isPending ? "Resetting…" : "Reset to source"}
              </Button>
            )}
            <Button type="submit" disabled={correct.isPending}>
              {correct.isPending ? "Saving…" : "Save corrections"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
