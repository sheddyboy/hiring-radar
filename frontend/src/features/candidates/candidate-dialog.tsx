"use client";

import { useState, type FormEvent, type ReactElement, type ReactNode } from "react";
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
import { Textarea } from "@/components/ui/textarea";
import {
  AVAILABILITY_LABELS,
  useCreateCandidate,
  useUpdateCandidate,
  type Availability,
  type Candidate,
} from "@/features/candidates/api";
import { splitLines, splitList } from "@/features/candidates/format";
import { OptionSelect } from "@/features/companies/option-select";
import { SENIORITY_LABELS, type Seniority } from "@/features/vacancies/api";

type Form = {
  headline: string;
  current_title: string;
  seniority: Seniority;
  sectors: string;
  locations: string;
  summary: string;
  achievements: string;
  availability: Availability;
};

const EMPTY: Form = {
  headline: "",
  current_title: "",
  seniority: "executive",
  sectors: "",
  locations: "",
  summary: "",
  achievements: "",
  availability: "open_to_offers",
};

function formFrom(c: Candidate | undefined): Form {
  if (!c) return EMPTY;
  return {
    headline: c.headline,
    current_title: c.current_title,
    seniority: c.seniority,
    sectors: c.sectors.join(", "),
    locations: c.locations.join(", "),
    summary: c.summary,
    achievements: c.achievements.join("\n"),
    availability: c.availability,
  };
}

function bodyFrom(form: Form) {
  return {
    headline: form.headline.trim(),
    current_title: form.current_title.trim(),
    seniority: form.seniority,
    sectors: splitList(form.sectors),
    locations: splitList(form.locations),
    summary: form.summary.trim(),
    achievements: splitLines(form.achievements),
    availability: form.availability,
  };
}

type Props = { candidate?: Candidate; trigger: ReactElement; children: ReactNode };

// Add or edit an anonymised profile. Both use the same form; edit sends
// every field, which the API checks the same way as a new profile.
export function CandidateDialog({ candidate, trigger, children }: Props) {
  const create = useCreateCandidate();
  const update = useUpdateCandidate(candidate?.id ?? "");
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<Form>(formFrom(candidate));
  const busy = create.isPending || update.isPending;

  function change(next: boolean) {
    if (next) setForm(formFrom(candidate));
    setOpen(next);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const done = {
      onSuccess: () => {
        toast.success(candidate ? "Candidate saved" : "Candidate added");
        setOpen(false);
      },
      onError: (error: Error) => toast.error(error.message),
    };
    if (candidate) update.mutate(bodyFrom(form), done);
    else create.mutate(bodyFrom(form), done);
  }

  function field(key: keyof Form, label: string, hint?: string) {
    return (
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`candidate-${key}`}>{label}</Label>
        <Input
          id={`candidate-${key}`}
          value={form[key]}
          placeholder={hint}
          onChange={(e) => setForm({ ...form, [key]: e.target.value })}
        />
      </div>
    );
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger render={trigger}>{children}</DialogTrigger>
      <DialogContent className="sm:max-w-xl">
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{candidate ? "Edit candidate" : "Add a candidate"}</DialogTitle>
            <DialogDescription>
              Anonymised: no names, employer names or contact details. Describe the career, not the
              person.
            </DialogDescription>
          </DialogHeader>
          {field("headline", "Headline", "CFO who took a payments scale-up from Series B to C")}
          <div className="grid grid-cols-2 gap-3">
            {field("current_title", "Current title")}
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="candidate-seniority">Seniority</Label>
              <OptionSelect
                id="candidate-seniority"
                className="w-full"
                items={SENIORITY_LABELS}
                value={form.seniority}
                onChange={(seniority) => setForm({ ...form, seniority })}
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            {field("sectors", "Sectors", "Fintech, Payments")}
            {field("locations", "Locations", "London, Manchester")}
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="candidate-summary">Summary</Label>
            <Textarea
              id="candidate-summary"
              rows={3}
              value={form.summary}
              onChange={(e) => setForm({ ...form, summary: e.target.value })}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="candidate-achievements">Achievements, one per line (up to 5)</Label>
            <Textarea
              id="candidate-achievements"
              rows={4}
              value={form.achievements}
              onChange={(e) => setForm({ ...form, achievements: e.target.value })}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="candidate-availability">Availability</Label>
            <OptionSelect
              id="candidate-availability"
              className="w-48"
              items={AVAILABILITY_LABELS}
              value={form.availability}
              onChange={(availability) => setForm({ ...form, availability })}
            />
          </div>
          <DialogFooter>
            <Button
              type="submit"
              disabled={busy || !form.headline.trim() || !form.current_title.trim()}
            >
              {busy ? "Saving…" : candidate ? "Save" : "Add candidate"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
