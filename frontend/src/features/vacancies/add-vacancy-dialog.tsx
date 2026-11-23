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
import { useProjectCompanies } from "@/features/companies/api";
import { OptionSelect } from "@/features/companies/option-select";
import {
  WORKPLACE_LABELS,
  useAddVacancy,
  type WorkplaceModel,
} from "@/features/vacancies/api";

const NO_COMPANY = "none";
const WORKPLACE_OPTIONS = { none: "Not set", ...WORKPLACE_LABELS };
const EMPTY = {
  company_id: NO_COMPANY,
  title: "",
  url: "",
  location: "",
  workplace_model: "none" as WorkplaceModel | "none",
  closes_at: "",
  relevance_score: "100",
  note: "",
};

export function AddVacancyDialog({ projectId }: { projectId: string }) {
  const add = useAddVacancy(projectId);
  const companies = useProjectCompanies(projectId, null);
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const companyItems = {
    [NO_COMPANY]: "Choose a company",
    ...Object.fromEntries((companies.data ?? []).map((c) => [c.id, c.name])),
  };

  function change(next: boolean) {
    setOpen(next);
    if (!next) {
      setValues(EMPTY);
      setError(null);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (values.company_id === NO_COMPANY) return setError("Choose the company the role is at.");
    setError(null);
    add.mutate(
      {
        company_id: values.company_id,
        title: values.title.trim(),
        url: values.url.trim(),
        location: values.location.trim() || null,
        workplace_model: values.workplace_model === "none" ? null : values.workplace_model,
        closes_at: values.closes_at ? `${values.closes_at}T00:00:00Z` : null,
        relevance_score: Number(values.relevance_score),
        note: values.note.trim() || null,
      },
      {
        onSuccess: (vacancy) => {
          toast.success(`Added ${vacancy.title}`);
          change(false);
        },
        // A duplicate link (409) and bad input (422) come back as readable details.
        onError: (err) => setError(err.message),
      },
    );
  }

  const text = (key: "title" | "url" | "location" | "note", label: string, required = false) => (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={`vacancy-${key}`}>{label}</Label>
      <Input
        id={`vacancy-${key}`}
        type={key === "url" ? "url" : "text"}
        value={values[key]}
        required={required}
        onChange={(e) => setValues({ ...values, [key]: e.target.value })}
      />
    </div>
  );

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger render={<Button variant="outline" />}>Add role</DialogTrigger>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>Add a role by hand</DialogTitle>
            <DialogDescription>
              For a role you found yourself. It shows as Possibly live, since only an ATS feed or
              careers page can confirm a role is live, and no refresh closes it.
            </DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="vacancy-company">Company</Label>
            <OptionSelect
              id="vacancy-company"
              className="w-full"
              items={companyItems}
              value={values.company_id}
              onChange={(company_id) => setValues({ ...values, company_id })}
            />
          </div>
          {text("title", "Title", true)}
          {text("url", "Link to the advert", true)}
          {text("location", "Location (optional)")}
          <div className="grid grid-cols-3 gap-3">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="vacancy-workplace">Workplace</Label>
              <OptionSelect
                id="vacancy-workplace"
                className="w-full"
                items={WORKPLACE_OPTIONS}
                value={values.workplace_model}
                onChange={(workplace_model) => setValues({ ...values, workplace_model })}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="vacancy-closes">Closing date</Label>
              <Input
                id="vacancy-closes"
                type="date"
                value={values.closes_at}
                onChange={(e) => setValues({ ...values, closes_at: e.target.value })}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="vacancy-score">Relevance</Label>
              <Input
                id="vacancy-score"
                type="number"
                min={0}
                max={100}
                required
                value={values.relevance_score}
                onChange={(e) => setValues({ ...values, relevance_score: e.target.value })}
              />
            </div>
          </div>
          {text("note", "Why it matters (optional)")}
          {error && <p className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button type="submit" disabled={add.isPending}>
              {add.isPending ? "Adding…" : "Add role"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
